"""Drive a live prompt while independent Blush processes update its home."""
import fcntl
import json
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

binary = str(Path(sys.argv[1]).resolve(strict=True))
enable, disable = b"\x1b[?2004h", b"\x1b[?2004l"
mark = "❯ ".encode()


def request(who, *args):
    return json.loads(subprocess.check_output(
        [binary, "--json", *args], cwd=home, env=dict(env, BLUSH_AS=who),
        stdin=subprocess.DEVNULL, timeout=5,
    ))


def claim_terminal():
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class Prompt:
    def __init__(self):
        self.output = b""
        self.offset = 0
        self.fd, slave = os.openpty()
        self.modes = termios.tcgetattr(slave)
        termios.tcsetwinsize(slave, (24, 120))
        try:
            self.child = subprocess.Popen(
                [binary, "--native"], cwd=home, env=env, stdin=slave, stdout=slave, stderr=slave,
                start_new_session=True, preexec_fn=claim_terminal,
            )
        finally:
            os.close(slave)

    def send(self, data):
        assert os.write(self.fd, data) == len(data)

    def until(self, needle):
        deadline = time.monotonic() + 5
        while self.output.find(needle, self.offset) < 0:
            left = deadline - time.monotonic()
            assert left > 0 and select.select([self.fd], [], [], left)[0], (needle, self.output[-500:])
            self.output += os.read(self.fd, 8192)
        start = self.offset
        self.offset = self.output.index(needle, start) + len(needle)
        return self.output[start:self.offset]

    def prompt(self):
        result = self.until(enable)
        self.until(mark)
        assert os.tcgetpgrp(self.fd) == self.child.pid
        return result

    def submit(self, keys):
        self.send(keys + b"\r")
        self.until(disable)
        return self.prompt()

    def close(self):
        os.close(self.fd)
        if self.child.poll() is None:
            self.child.kill()
            self.child.wait(timeout=5)


# One prompt watches the empty directory. A second has observed the same
# empty home but cannot arm until after the first writer has committed.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    readers = [Prompt()]
    try:
        readers[0].prompt()
        assert not (Path(home) / "mail-v1" / "CURRENT").exists()
        with (Path(home) / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            late = Prompt()
            readers.append(late)
            late.prompt()
            late.child.send_signal(signal.SIGSTOP)
            assert os.WIFSTOPPED(os.waitpid(late.child.pid, os.WUNTRACED)[1])
        request("sender", "send", "reader", "first-mail", "null")
        late.child.send_signal(signal.SIGCONT)
        for term in readers:
            term.until(b"first-mail")
            term.until(mark)
        # A second commit checks that both readers follow subsequent WAL
        # appends and acts as a barrier for duplicate first notifications.
        request("sender", "send", "reader", "next-mail", "null")
        for term in readers:
            term.until(b"next-mail")
            term.until(mark)
            assert term.output.count(b"first-mail") == 1, term.output
            assert b"missed" not in term.output and b"unavailable" not in term.output, term.output
        assert request("reader", "home")["pending"] == ["first-mail", "next-mail"]
    finally:
        for term in readers:
            term.close()


with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    request("sender", "send", "reader", "old-mail", "null")
    term = Prompt()
    try:
        term.prompt()
        # The visible event is a barrier for the earlier, unrelated mail.
        # Split a scalar at the insertion point and finish it after the redraw.
        snow = "雪".encode()
        term.send(b"echo ac\x1b[D" + snow[:1])
        term.until(mark + b"echo ac\b")
        request("visitor", "send", "other", "wrong-inbox", "null")
        request("sender", "send", "reader", "review-1", '"mail-secret"')
        notice = term.until(b"review-1") + term.until(mark + b"echo ac\b")
        assert b"@sender" in notice and disable not in notice, notice
        assert request("reader", "home")["pending"] == ["old-mail", "review-1"]
        assert b"a" + snow + b"c\r\n" in term.submit(snow[1:])

        # Reject only the paste. Even a valid paste followed by Return in
        # the same write must remain editable until a separate Enter.
        term.send(b"echo az\x1b[D")
        term.until(mark + b"echo az\b")
        term.send(b"\x1b[200~oops\nexit\x1b[201~")
        rejection = term.until(b"discarded") + term.until(mark + b"echo az\b")
        assert disable not in rejection, rejection
        term.send(b"\x1b[200~bc\x1b[201~\r")
        term.until(mark + b"echo abcz\b")
        # Only the reader's detached completion should reach this prompt.
        other = request("other", "start", "--", "true")
        assert request("other", "wait", str(other["id"]))["phase"] == "Done"
        job = request("reader", "start", "--", "printf", "job-secret")
        completion = term.until(f"%{job['id']}".encode()) + term.until(mark + b"echo abcz\b")
        assert b"done" in completion and disable not in completion, completion
        assert b"abcdz\r\n" in term.submit(b"d")

        # A terminal can split a single batch immediately after the paste
        # terminator. An already queued Return must not submit the draft.
        long_draft = b"echo " + b"x" * (4083 - len(b"echo "))
        term.send(b"\x1b[200~" + long_draft + b"\x1b[201~\r")
        term.until(b"x" * 20)
        time.sleep(.05)
        term.send(b"\x03")
        assert disable not in term.until(b"^C")
        term.until(disable)
        term.prompt()

        # No key should be necessary to rewrap or restore the draft.
        draft = b"echo abcdefghijklmnopqrstuvwxyz"
        term.send(draft)
        term.until(mark + draft)
        termios.tcsetwinsize(term.fd, (24, 12))
        term.until(mark + draft)
        termios.tcsetwinsize(term.fd, (24, 120))
        term.until(mark + draft)
        term.send(b"\x03")
        term.until(b"^C")
        term.until(disable)
        term.prompt()
        term.send(b"\x04")
        term.until(disable)
        term.until(b"\r\n")
        assert term.child.wait(timeout=5) == 0
        assert termios.tcgetattr(term.fd) == term.modes
        assert term.output.count(b"review-1") == 1, term.output
        assert re.findall(rb"%(\d+) +done\b", term.output) == [str(job["id"]).encode()], term.output
        for hidden in (b"old-mail", b"wrong-inbox", b"@visitor", b"mail-secret", b"job-secret"):
            assert hidden not in term.output, term.output
    finally:
        term.close()

# A contended initial cursor must not block the prompt or silently skip
# changes. Losing the directory watch must be visible even on a dumb TTY.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", TERM="dumb")
    request("sender", "send", "reader", "before", "null")
    with (Path(home) / ".mail-v1.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        term = Prompt()
        try:
            term.until(mark)
            term.send(b"echo ac\x1b[D")
            term.until(mark + b"echo ac\b")
            fcntl.flock(lock, fcntl.LOCK_UN)
            term.until(b"changes may have been missed")
            term.until(mark + b"echo ac\b")
            (Path(home) / "mail-v1").rename(Path(home) / "moved")
            term.until(b"notifications unavailable")
            term.until(mark + b"echo ac\b")
            term.send(b"b\x03")
            term.until(b"^C")
            term.until(mark)
            term.send(b"\x04")
            term.until(b"\r\n")
            assert term.child.wait(timeout=5) == 0
            assert b"\x1b" not in term.output
        finally:
            term.close()

print("Live mail and job notices, draft preservation, paste and resize passed.")
