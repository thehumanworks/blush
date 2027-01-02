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
begin, end = b"\x1b[200~", b"\x1b[201~"


def request(who, *args):
    return json.loads(subprocess.check_output(
        [binary, "--json", *args], cwd=home, env=dict(env, BLUSH_AS=who),
        stdin=subprocess.DEVNULL, timeout=5,
    ))


def claim_terminal():
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


class Prompt:
    def __init__(self, args=None):
        self.output = b""
        self.offset = 0
        self.fd, slave = os.openpty()
        self.modes = termios.tcgetattr(slave)
        termios.tcsetwinsize(slave, (24, 120))
        try:
            self.child = subprocess.Popen(
                args or [binary, "--native"], cwd=home, env=env, stdin=slave, stdout=slave, stderr=slave,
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

    def paused(self):
        notice = self.until(b"Input paused.") + self.until(b"Ctrl-C to resume")
        assert disable not in notice and b"b script FILE" in notice, notice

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
        for body in (b"oops\nexit", b"bc\r\n", b"bc\xff"):
            term.send(begin + body + end + b"\r")
            rejection = term.until(b"discarded") + term.until(mark + b"echo az\b")
            assert disable not in rejection, rejection
        term.send(begin + b"bc" + end + b"\r")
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
        term.send(begin + long_draft + end + b"\r")
        term.until(b"x" * 20)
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

# A copied line stays editable. Confirm immediately after the draft appears.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    term = Prompt()
    try:
        term.prompt()
        draft = "echo 雪 ".encode()
        for ending in (b"\r", b"\n", b"\r\n"):
            term.send(begin + draft + ending + end + b"\t\r")
            assert disable not in term.until(mark + draft)
            term.send(b"edited" + ending)
            term.until(disable)
            assert "雪 edited\r\n".encode() in term.prompt()

        # A notice proves the editor had a chance to process the partial
        # End key before its final byte and a coalesced Return arrive.
        term.send(begin + b"echo guard" + end + b"\x1b[")
        request("sender", "send", "reader", "split-key", "null")
        term.until(b"split-key")
        term.send(b"F\r")
        assert disable not in term.until(mark + b"echo guard")
        assert b"guarded\r\n" in term.submit(b"ed")

        # No paste tail may reach a direct terminal program. A fresh CRLF
        # hands over the terminal and input after handoff reaches the child.
        reader = b"interact sh -c 'echo armed; read line; echo saw-$line'"
        term.send(begin + reader + b"\n" + end + b"\rqueued\r")
        term.until(mark + reader)
        term.send(b"\r\n")
        term.until(disable)
        term.until(b"armed\r\n")
        assert os.tcgetpgrp(term.fd) != term.child.pid
        term.send(b"live\r")
        assert b"saw-live\r\n" in term.prompt()

        # Interrupt a pending builtin, then an open frame. Its remaining
        # bytes, including a command and Return, are still paste payload.
        term.send(b"let pending changed")
        term.until(mark + b"let pending changed")
        term.child.send_signal(signal.SIGINT)
        term.until(b"^C")
        term.prompt()
        assert b"undefined_variable" in term.submit(b"echo $pending")
        term.send(b"echo before" + begin + b"unfinished")
        term.until(mark + b"echo before")
        term.child.send_signal(signal.SIGINT)
        request("sender", "send", "reader", "still-open", "null")
        assert disable not in term.until(b"still-open")
        term.send(b"touch leaked\r" + end + b"\r")
        term.until(b"^C")
        term.prompt()

        # A Ctrl-C in the rejecting read cannot clear the pause. Send a
        # later line after the refusal, then split a frame across a notice.
        term.send(b"touch first\rtouch last\r\x03")
        term.paused()
        start = term.offset
        termios.tcsetwinsize(term.fd, (4, 20))
        term.paused()
        term.send(b"touch delayed\r" + begin[:3])
        request("sender", "send", "reader", "split-frame", "null")
        term.until(b"split-frame")
        term.send(begin[3:] + b"\x03\x04" + end + b"touch tail\r")
        term.child.send_signal(signal.SIGINT)
        request("sender", "send", "reader", "still-paused", "null")
        term.until(b"still-paused")
        term.paused()
        paused = term.output[start:term.offset]
        assert mark not in paused and disable not in paused, paused
        term.send(b"\x03touch queued\r")
        term.prompt()
        assert b"ready\r\n" in term.submit(b"echo ready")
        for name in ("first", "last", "delayed", "tail", "queued", "leaked"):
            assert not (Path(home) / name).exists(), name
    finally:
        term.close()

# Rejected text never becomes a history entry, but a blank sentinel
# prevents the common Up/Enter repair gesture from replaying older effects.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    term = Prompt()
    try:
        term.prompt()
        effects = Path(home) / "effects"
        command = b"sh -c 'echo plus >> effects'"

        def untouched():
            assert effects.read_bytes() == b"plus\n"
            term.send(b"\x1b[A")
            term.until(mark)
            term.send(b"\r")
            term.until(disable)
            term.prompt()
            assert effects.read_bytes() == b"plus\n"

        term.submit(command)
        term.submit(b"printf '%s' *.txt")
        untouched()
        # A bracketed multiline rejection keeps an older draft on-screen,
        # but does not let Up replay the last accepted command.
        term.send(b"echo draft")
        term.until(mark + b"echo draft")
        term.send(begin + b"touch discarded\nexit" + end + b"\r")
        term.until(b"Paste discarded.")
        term.until(mark + b"echo draft")
        untouched()
        # Ctrl-C coalesced with the rejected paste is also safe.
        term.send(begin + b"touch cancelled\nexit" + end + b"\x03")
        term.until(b"^C")
        term.prompt()
        untouched()
        # Raw input must be explicitly reset; then the history boundary
        # still applies even across a fresh prompt.
        term.send(b"touch first\rtouch second\r")
        term.paused()
        term.send(b"\x03")
        term.prompt()
        untouched()
        # An intentional second Up may recall a previous accepted line.
        term.send(b"\x1b[A")
        term.until(mark)
        term.send(b"\x1b[A")
        term.until(mark + command)
        term.send(b"\r")
        term.until(disable)
        term.prompt()
        assert effects.read_bytes() == b"plus\nplus\n"
        assert b"ready\r\n" in term.submit(b"echo ready")
        for name in ("discarded", "cancelled", "first", "second"):
            assert not (Path(home) / name).exists(), name
        jobs = request("reader", "jobs")
        assert len(jobs) == 3, jobs
    finally:
        term.close()

# A no-color prompt predicts the actual automatic capture route before
# Enter, while the durable receipts and in-memory history distinguish them.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    term = Prompt()
    try:
        term.prompt()

        def route(line, badge):
            term.send(line)
            display = term.until(mark + line)
            assert b"native\xc2\xb7" + badge in display, (line, display)
            term.send(b"\r")
            term.until(disable)
            return term.prompt()

        for prefix in (b"", b"b ", b"blush "):
            assert b"one" in route(prefix + b"bash -c 'printf one'", b"bash")
        for prefix in (b"b ", b"blush "):
            assert b"two" in route(prefix + b"-c 'printf two'", b"bash")
        assert b"three" in route(b"b --private run -- printf three", b"private")
        assert b"four" in route(b"interact printf four", b"tty")
        assert request("reader", "jobs") == []
        assert b"five" in route(b"'bash' -c 'printf five'", b"rec")
        assert b"six" in route(b"b --native -c 'printf six'", b"rec")
        assert b"seven" in route(b"blush run -- bash -c 'printf seven'", b"rec")
        assert b"-c" in route(b"echo -c", b"rec")
        rejected = route(b"bash -c 'printf secret' | cat", b"?")
        assert b"without an automatic Blush job" in rejected
        assert b"'bash' -c 'printf hello' | cat" in rejected
        assert b"secret" not in rejected
        jobs = request("reader", "jobs")
        assert len(jobs) == 4, jobs
        for job, expected in zip(jobs, (b"-c\n", b"seven", b"six", b"five")):
            assert subprocess.check_output([binary, "output", str(job["id"])], env=env, timeout=5) == expected
    finally:
        term.close()

# A private prompt has no live notices. On Ctrl-D the enclosing shell
# must read only the line sent after it reports that it is ready.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="reader", NO_COLOR="1", TERM="xterm")
    parent = '"$1" --private --native && echo outer-ready && read line && echo saw-$line'
    term = Prompt(["sh", "-c", parent, "outer", binary])
    try:
        term.prompt()
        term.send(b"\xfftouch unsafe\r")
        term.paused()
        term.send(b"touch late\r\x03")
        term.prompt()
        assert b"resumed\r\n" in term.submit(b"echo resumed")
        assert not (Path(home) / "unsafe").exists() and not (Path(home) / "late").exists()
        term.send(b"echo a\recho b\r")
        term.paused()
        # Queue the tail before Blush can exit. Allow a short write so
        # a smaller PTY cannot block on a stopped foreground group.
        os.killpg(term.child.pid, signal.SIGSTOP)
        try:
            assert os.WIFSTOPPED(os.waitpid(term.child.pid, os.WUNTRACED)[1])
            os.set_blocking(term.fd, False)
            assert os.write(term.fd, b"\x04" + b"queued\n" * 600) > 1
        finally:
            os.set_blocking(term.fd, True)
            os.killpg(term.child.pid, signal.SIGCONT)
        term.until(b"outer-ready\r\n")
        assert termios.tcgetattr(term.fd) == term.modes
        term.send(b"fresh\r")
        term.until(b"saw-fresh\r\n")
        assert term.child.wait(timeout=5) == 0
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
