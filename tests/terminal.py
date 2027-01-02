"""Drive an actual controlling terminal, including control keys and disconnect."""
from contextlib import ExitStack
import fcntl
import json
import os
import pty
import re
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

from waiting import armed

binary = str(Path(sys.argv[1]).resolve())
enable = b"\x1b[?2004h"
disable = b"\x1b[?2004l"
mark = "❯ ".encode()


def unstyled(output):
    return re.sub(rb"\x1b\[[0-9;]*m", b"", output)


class Terminal:
    def __init__(self, env, *options, cwd=None, suspend_key=None):
        self.pending = b""
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir(cwd or env["BLUSH_HOME"])
            if suspend_key is not None:
                modes = termios.tcgetattr(0)
                modes[6][termios.VSUSP] = suspend_key
                termios.tcsetattr(0, termios.TCSANOW, modes)
            os.execve(binary, [binary, *options, "--native"], env)
        self.prompt()

    def until(self, needle):
        deadline = time.monotonic() + 5
        while needle not in self.pending:
            ready, _, _ = select.select([self.fd], [], [], max(0, deadline - time.monotonic()))
            assert ready, (needle, self.pending[-500:])
            data = os.read(self.fd, 8192)
            assert data, self.pending[-500:]
            self.pending += data
        result, self.pending = self.pending.split(needle, 1)
        return result

    def prompt(self):
        output = self.until(enable)
        self.until(mark)
        return output

    def command(self, line):
        os.write(self.fd, line + b"\r")
        self.until(disable)
        return self.prompt()

    def interrupt_wait(self, home, *, busy=False):
        # Darwin can block in tcsetattr until the PTY master drains the
        # final CRLF, which is a separate write after the escape sequence.
        self.until(disable + b"\r\n")
        # The paste marker precedes terminal restoration. Ctrl-C in raw
        # mode is a byte, not a signal. Normally the second watch proves
        # the wait is armed. A held store lock prevents registration.
        deadline = time.monotonic() + 4
        while not (termios.tcgetattr(self.fd)[3] & termios.ISIG if busy
                   else armed(self.pid, Path(home), readers=2)):
            assert time.monotonic() < deadline, ("wait not ready", self.pending[-500:])
            time.sleep(.002)
        os.write(self.fd, b"\x03")
        self.prompt()

    def close(self, clean):
        try:
            if clean:
                os.write(self.fd, b"\x04")
                self.until(disable)
                self.until(b"\r\n")
            else:
                os.close(self.fd)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
                if pid:
                    assert not clean or os.waitstatus_to_exitcode(status) == 0, status
                    return
                time.sleep(.01)
            raise AssertionError("interactive shell hung")
        finally:
            if clean:
                os.close(self.fd)
            try:
                if not os.waitpid(self.pid, os.WNOHANG)[0]:
                    os.kill(self.pid, signal.SIGKILL)
                    os.waitpid(self.pid, 0)
            except ChildProcessError:
                pass


def interrupt_reservation(tty, home, env):
    def changes(*args):
        return json.loads(subprocess.check_output([binary, "--json", "home", *args], env=env, timeout=5))

    cursor = changes("--cursor")["cursor"]
    with ExitStack() as slots:
        for n in range(4):
            slot = slots.enter_context((home / f".slot-{n}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.write(tty.fd, b"touch unexpected\r")
        tty.until(disable + b"\r\n")
        deadline = time.monotonic() + 4
        # The running prompt owns its own watch. Wait for the queue's second one.
        while not armed(tty.pid, home, readers=2):
            assert time.monotonic() < deadline
            time.sleep(.002)
        with (home / ".mail-v1.lock").open("rb") as store:
            fcntl.flock(store, fcntl.LOCK_EX)
            fcntl.flock(slot, fcntl.LOCK_UN)
            while True:
                time.sleep(.004)
                assert time.monotonic() < deadline
                try:
                    fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    break
                fcntl.flock(slot, fcntl.LOCK_UN)
            # The shell has the slot but cannot have committed Running.
            os.write(tty.fd, b"\x03")
            time.sleep(.04)
        tty.prompt()
    assert not (home / "unexpected").exists()
    events = changes("--since", str(cursor))["events"]
    assert [e["kind"] for e in events] == ["queued", "cancelled"], events


# Bare CLI verbs still search PATH. Advice belongs only to the prompt.
with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
    env = dict(HOME=cwd, PATH=cwd, BLUSH_HOME=home, BLUSH_AS="ted", TERM="xterm", NO_COLOR="1")
    tty = Terminal(env, cwd=cwd)
    try:
        missing = tty.command(b"parse private-argument")
        saved = b"blush: stage 1: parse: command or interpreter not found (errno 2)"
        assert saved in missing and b"b parse" in missing and b"help parse" in missing
        assert b"private-argument" not in missing
        job = re.search(rb"%(\d+)", missing)[1].decode()
        assert subprocess.check_output([binary, "output", job, "err"], env=env, timeout=5) == saved + b"\n"
        request = b"run -- /bin/sh -c ': > replayed'"
        assert b"b run" in tty.command(request)
        for cmd in (b"'run'", b"./run", b"run | parse", b"run > file", b"run || parse", b"unknown"):
            result = tty.command(cmd)
            assert b"command or interpreter not found" in result and b"If you meant Blush" not in result
        tool = Path(cwd) / "run"
        tool.write_text("#!/bin/sh\nprintf x >> launched\nexit 127\n")
        denied = tty.command(request)
        assert b"permission denied" in denied and b"b run" not in denied
        tool.chmod(0o700)
        assert b"b run" not in tty.command(request)
        assert (Path(cwd) / "launched").read_bytes() == b"x"
        assert not (Path(cwd) / "replayed").exists()
        assert b"b run --" in tty.command(b"help run")
    finally:
        tty.close(clean=True)


# Resize within one session, then paste the example copied from narrow help.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="ted", TERM="xterm-256color")
    env.pop("NO_COLOR", None)
    tty = Terminal(env)
    try:
        termios.tcsetwinsize(tty.fd, (24, 54))
        inbox = tty.command(b"help inbox")
        assert b"List up to 16 pending messages" in inbox
        assert tty.command(b"inbox --help") == tty.command(b"inbox --he\t") == inbox
        assert tty.command(b"exit --help") == tty.command(b"help exit")
        guide = tty.command(b"help jobs")
        assert tty.command(b"jobs --help") == guide
        narrow = unstyled(guide)
        termios.tcsetwinsize(tty.fd, (24, 104))
        wide = unstyled(tty.command(b"help jobs"))
        assert len(narrow.splitlines()) > len(wide.splitlines()), narrow
        assert narrow.split() == wide.split(), (narrow, wide)
        for line in narrow.splitlines():
            assert len(line.decode()) <= 54 or b" | " in line, line
        labels = re.findall(rb"^ *(\w+)\b", narrow, re.M)
        assert {b"Usage", b"Input", b"Output", b"Effects", b"Bash"} <= set(labels), narrow

        example, = [line for line in guide.splitlines() if unstyled(line).strip().startswith(b"jobs |")]
        pipeline = unstyled(example).strip()
        assert pipeline == b"jobs | records each | records where code 1 | records get id", example
        assert b"\x1b[38;5;110mjobs\x1b[0m" in example, example
        assert example.count(b"\x1b[1;38;5;203m|\x1b[0m") == 3, example
        assert example.count(b"\x1b[38;5;110mrecords\x1b[0m") == 3, example
        termios.tcsetwinsize(tty.fd, (24, 54))
        tty.command(b"true")
        tty.command(b"false")
        failed = re.search(rb"%(\d+) +exit 1\b", unstyled(tty.command(b"jobs")))[1]
        os.write(tty.fd, b"\x1b[200~" + pipeline + b"\x1b[201~")
        tty.until(b"get id")
        assert tty.command(b"").strip() == failed

        where = tty.command(b"help records where")
        assert tty.command(b"records --help wh\t") == where
        quoted, = [line for line in where.splitlines() if unstyled(line).strip().startswith(b"records where status ")]
        assert b"""\x1b[38;5;179m'"??"'\x1b[0m""" in quoted, quoted
        assert b'\x1b[38;5;179m"$BLUSH"\x1b[0m' in tty.command(b"help tools")
        assert json.loads(tty.command(b"b --json help jobs"))["name"] == "jobs"
    finally:
        tty.close(clean=True)


# Follow the native help on first use, with a real request in the inbox.
with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as cwd:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="ted", TERM="xterm", NO_COLOR="1")
    sender = dict(env, BLUSH_AS="lin")
    subprocess.check_output([binary, "send", "ted", "review", '{"job":41}'], env=sender, timeout=5)
    hello = br"printf 'hello\n'"
    ready = br"printf 'ready\n'"
    for options in [("--private",), ("--timeout-ms", "10000")]:
        tty = Terminal(env, *options, cwd=cwd)
        try:
            guide = tty.command(b"help")
            assert options[0].encode() in guide and b"b --help" not in guide
            assert hello in guide and b"hello\r\n" in tty.command(hello)
        finally:
            tty.close(clean=True)

    tty = Terminal(env, cwd=cwd)
    try:
        termios.tcsetwinsize(tty.fd, (24, 54))
        assert tty.command(b"help jobs") == narrow
        termios.tcsetwinsize(tty.fd, (24, 80))
        guide = tty.command(b"help")
        assert len(guide.splitlines()) <= 20 and b"help mail" in guide and b"b --help" in guide
        full_row, = [line for line in guide.splitlines() if line.strip().startswith(b"home --resume")]
        assert b"review" in tty.command(full_row)
        assert b"Options before the command" in tty.command(b"b --help")
        for verb in (b"start", b"run"):
            assert b"b " + verb + b" --" in tty.command(b"help " + verb)
        for cmd in (hello, b"b run -- " + hello):
            assert cmd in guide and b"hello\r\n" in tty.command(cmd)
        for cmd in (ready + b" &", b"b start -- " + ready):
            assert cmd in guide and b"%41.out" in guide and b"%41.err" in guide
            job = re.search(rb"%[0-9]+", tty.command(cmd))[0]
            assert job in tty.command(b"jobs")
            assert b"printf" in tty.command(b"wait " + job)
            assert b"ready\r\n" in tty.command(job + b".out")
            assert b"is empty" in tty.command(job + b".err")
        task = br"task check -- printf 'done\n'"
        assert task in guide and b"printf" in tty.command(task)
        assert b"done 0" in tty.command(b"task check wait")
        resume = tty.command(b"home --res\t")
        assert b"home --resume" in guide and b"review" in resume and b"check" in resume
        assert b"printf" in resume and b"home --since" in resume
        tty.command(b"let --id %demo check")
        # A rejected pipe must leave the existing binding usable and the
        # argument of its unstarted second stage out of the diagnostic.
        rejected = tty.command(b"wait %demo | touch private-marker")
        issue, = [json.loads(line) for line in rejected.splitlines() if line.startswith(b'{"error"')]
        assert issue["error"] == "standalone_builtin" and issue["command"] == "wait"
        assert issue["byte"] == 0 and ".out" in issue["hint"] and b"private-marker" not in rejected
        assert not (Path(cwd) / "private-marker").exists()
        assert b"printf" in tty.command(b"wait %demo")
        assert b"done\r\n" in tty.command(b"%demo.out")
        assert b"0..4" in tty.command(b"search done %demo.o\t")
        assert b"done\r\n" in tty.command(b"output %demo.o\t0 4")

        # The same numeric wait status can mean different things.
        tty.command(b"task chose -- sh -c 'exit 124'")
        tty.command(b"b --timeout-ms 100 task deadline -- sleep 5")
        assert b"exit 124" in tty.command(b"task chose wait")
        assert b"timeout 124" in tty.command(b"task deadline wait")
        resumed = tty.command(b"home --resume")
        assert b"exit 124  task chose" in resumed and b"timeout 124  task deadline" in resumed, resumed

        mail = tty.command(b"help ma\t")
        assert b"read review" in mail and b"review" in tty.command(b"inbox")
        assert json.loads(tty.command(b"read review"))["pending"]
        reply = b"""reply review + '{"ok":true}'"""
        assert reply in mail and b"team " + reply in mail
        assert b"Saved" in tty.command(reply)
        assert b"Already saved" in tty.command(reply)
        assert b"inbox empty" in tty.command(b"inbox")
        answer, = json.loads(subprocess.check_output([binary, "inbox"], env=sender, timeout=5))["messages"]
        assert answer["reply_to"] == "review" and answer["body"] == {"ok": True}
        for token, retry in ((b"+review", b"Saved"), (b"build-41", b"Already saved")):
            send = b"send lin " + token + b""" '{"job":41}'"""
            assert send in mail and b"Saved" in tty.command(send)
            assert retry in tty.command(send)
    finally:
        tty.close(clean=True)


with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="ted", TERM="xterm-256color")
    env.pop("NO_COLOR", None)
    tty = Terminal(env)
    try:
        interrupt_reservation(tty, Path(home), env)
        os.write(tty.fd, b"echo 'ready' | cat")
        styled = tty.until(b"cat")
        assert b"38;5;203" in styled and b"38;5;110" in styled
        os.write(tty.fd, b"\r")
        tty.until(disable)
        assert b"ready\r\n" in tty.prompt()
        assert b"ready\r\n" in tty.command(b"\x1b[A")
        tty.command(b"let greeting 'hello | literal'")
        tty.command(b"let missing ''")
        assert b"empty_directory" in tty.command(b"cd $missing && touch wrong-package")
        assert not (Path(home) / "wrong-package").exists()
        assert b"hello | literal\r\n" in tty.command(b"echo $gree\t")
        assert b"hello | literal\r\n" in tty.command(b'echo "$greeting" | cat')
        assert b"partial\r\n" in tty.command(b"printf partial")
        latest = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))[0]
        assert b"partial\r\n" in tty.command(f"output {latest['id']}".encode())
        ref = f"%{latest['id']}".encode()
        assert b"printf" in tty.command(ref)
        assert b"partial\r\n" in tty.command(ref + b".out")
        assert ref + b".err is empty (printf)" in tty.command(ref + b".err | tail -n 20")
        tty.command(b"./missing-blush-fixture &")
        missing = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))[0]
        failed = f"%{missing['id']}".encode()
        tty.command(b"wait " + failed)
        assert b"launch failed 127  " + failed + b".err" in tty.command(b"jobs")
        assert b"./missing-blush-fixture: command or interpreter not found" in tty.command(failed + b".err | tail -n 20")
        os.write(tty.fd, "true & %check 雪".encode())
        tty.until("雪".encode())
        assert b"misplaced_background" in tty.command(b"")
        tty.command(b"printf 'remembered' & %check")
        assert b"printf" in tty.command(b"wait %che\t")
        assert b"duplicate_job_name" in tty.command(b"touch repeated & %check")
        assert not (Path(home) / "repeated").exists()
        assert b"remembered\r\n" in tty.command(b"%check.o\t")
        assert b"remembered\r\n" in tty.command(b"%check.out | cat")
        tty.command(b"let attempt trial")
        tty.command(b"printf once >> effects & %one --i\t$atte\t.tests")
        assert b"printf" in tty.command(b"wait %one")
        assert b"request_conflict" in tty.command(b"printf wrong >> effects & %again --id trial.tests")
        assert b"duplicate" in tty.command(b"printf once >> effects & %again --id trial.tests")
        assert b"printf" in tty.command(b"wait %again")
        assert b"request_not_found" in tty.command(b"let --id %saved no.such.key")
        assert b"unknown_job_name" in tty.command(b"inspect %saved")
        assert b"printf" in tty.command(b"let --i\t%saved $attempt.tests")
        assert b"duplicate_job_name" in tty.command(b"let --id %saved missing")
        assert b"printf" in tty.command(b"wait %saved")
        assert (Path(home) / "effects").read_bytes() == b"once"
        assert b"effects" in tty.command(b"invoc\t%sav\t")
        # Recover control bytes and direction marks without emitting them
        # literally. Terminal styling must still leave decodable JSON.
        unusual = "a\x1b[2J\x7f\x9b\u202e\\u202e\u2028雪"
        subprocess.run([binary, "--json", "--id", "odd", "run", "--", "true", unusual],
                       env=env, input=b"", capture_output=True, timeout=5, check=True)
        shown = tty.command(b"invocation --i\todd")
        plain = unstyled(shown).decode()
        assert all(c not in plain for c in "\x1b\x7f\x9b\u202e\u2028"), plain
        assert json.loads(plain)["stages"] == [["true", unusual]]
        assert b"no_failure_stage" in tty.command(b"stderr %saved fail\t")
        started = tty.command(b"sh -c 'echo unrelated >&2' | sh -c 'echo target >&2; exit 3' & %broken --id demo.fail")
        broken = re.search(rb"%[0-9]+", started)[0]
        tty.command(b"wait %broken")
        for line in [b"stderr %bro\tfai\t", b"stderr --i\tdemo.fail failure", b"stderr task:demo.\tfai\t"]:
            seen = tty.command(line)
            assert broken + " stage 2 stderr  ·  complete  ·  7 bytes\r\ntarget\r\n".encode() in seen, seen
            assert b"unrelated" not in seen
        assert b"trace" in tty.command(b"send-stderr peer trace %bro\tfai\t")
        assert b"abc\r\n" in tty.command(b"echo ac\x1b[Db")
        assert b"hi\r\n" in tty.command("echo hi🩸\x7f".encode())
        # Tab and Enter may arrive in one OS read. Completion must use the
        # session directory and must not interpret shell punctuation in names.
        (Path(home) / "two words").mkdir()
        (Path(home) / "two words" / "safe|name").write_text("one file\n")
        tty.command(b"cd tw\t")
        assert b"one file\r\n" in tty.command(b"cat saf\t")
        tty.command(b"cd ..")
        assert b"one file\r\n" in tty.command(b"false || cd tw\t && cat 'safe|name'")
        tty.command(b"cd ..")
        assert b"printf" in tty.command(b"job\t")
        assert b"printf" in tty.command(b"jobs --hi\t")
        assert b"No earlier jobs." in tty.command(b"jobs --history %1")
        assert b"Read a byte window" in tty.command(b"help outp\t")
        assert b"name: blush-triage" in tty.command(b"skills blush-t\t")
        assert b"invalid_json" in tty.command(br"""send lin bad '{"\ud800":1}'""")
        assert b"invalid_json" in tty.command(br"""reply request bad '["\udfff"]'""")
        os.write(tty.fd, b"touch ignored\x03")
        tty.until(disable)
        tty.prompt()
        # The shell must regain the terminal after interrupting the foreground group.
        # Signal a process known to be sleeping. A shell printing before
        # spawning sleep can receive SIGINT in the middle of that launch.
        os.write(tty.fd, b"python3 -c 'import signal,time; signal.signal(signal.SIGINT,signal.SIG_DFL); "
                         b"print(\"awake\",flush=True); time.sleep(8)' || touch stale\r")
        tty.until(disable)
        tty.until(b"awake\r\n")
        assert os.tcgetpgrp(tty.fd) != tty.pid
        os.write(tty.fd, b"\x03")
        tty.prompt()
        assert b"back\r\n" in tty.command(b"echo back")
        assert not (Path(home) / "stale").exists()
        cursor = json.loads(subprocess.check_output([binary, "--json", "home", "--cursor"], env=env, timeout=5))
        os.write(tty.fd, f"home --wait {cursor['cursor']} 10000 && touch stale || touch stale\r".encode())
        tty.interrupt_wait(home)
        assert not (Path(home) / "stale").exists()
        # The last stage handles Ctrl-C as exit 1. SIGINT in the first stage
        # must still prevent an unexpected recovery command.
        os.write(tty.fd, b"sleep 8 | sh -c 'trap \"exit 1\" INT; echo armed; cat' || touch stale\r")
        tty.until(disable)
        tty.until(b"armed\r\n")
        os.write(tty.fd, b"\x03")
        tty.prompt()
        assert not (Path(home) / "stale").exists()
        jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))
        assert jobs[0]["code"] == 130 and jobs[0]["reason"] == "interrupted"
        # A zero offset alone cannot prove that a stopped runner drained the pipes.
        job = f"%{jobs[0]['id']}"
        stopped = tty.command(f"stderr {job} failure".encode())
        assert f"{job} stage 1 stderr  ·  incomplete (interrupted)  ·  0 bytes\r\n".encode() in stopped, stopped
        os.write(tty.fd, b"\x1b[200~touch bad\nexit\x1b[201~")
        tty.until(b"discarded")
        tty.until(mark)
        tty.command(b"sleep 8 & %nap")
        assert b"unterminated_single_quote" in tty.command(b"cancel '%na\t")
        # The background acknowledgement can precede reservation. A short
        # selection during that write can correctly report store_busy.
        # Exercise the timeout with the sleeping worker already running.
        deadline = time.monotonic() + 5
        while True:
            active = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))[0]
            if active["phase"] == "Running":
                break
            assert active["phase"] == "Queued" and time.monotonic() < deadline, active
            time.sleep(.005)
        timeout = tty.command(b"let --any %next 50 %nap")
        assert b"wait_timeout" in timeout, timeout
        assert b"unknown_job_name" in tty.command(b"inspect %next")
        assert b"printf" in tty.command(b"let --a\t%next 2000 %nap %check")
        assert b"remembered\r\n" in tty.command(b"%next.out")
        assert b"duplicate_job_name" in tty.command(b"let --any %next 0 %nap")
        os.write(tty.fd, f"output --wait 10000 {active['id']} err 0 && touch stale\r".encode())
        tty.interrupt_wait(home)
        assert not (Path(home) / "stale").exists()
        with (Path(home) / ".mail-v1.lock").open("rb") as lock:
            for wait, busy in (("wait %nap", False), (f"wait --any 10000 %{active['id']}", False), ("wait %nap", True)):
                # Ctrl-C must restore the prompt even while another shell
                # holds the store lock. Keep it locked through the redraw.
                if busy:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                os.write(tty.fd, f"{wait} && touch stale || touch stale\r".encode())
                tty.interrupt_wait(home, busy=busy)
                assert not (Path(home) / "stale").exists()
        jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))
        assert jobs[0]["phase"] == "Running"
        os.write(tty.fd, b"let --any %later 10000 %nap %check --except %next\r")
        tty.interrupt_wait(home)
        assert b"unknown_job_name" in tty.command(b"inspect %later")
        assert b"Earlier jobs" in tty.command(b"jobs --history")
        tty.command(b"cancel %nap")
        tty.command(b"sh -c 'sleep .2; echo survived' &")
    finally:
        tty.close(clean=False)

    def request(*args):
        return subprocess.check_output([binary, "--json", *args], env=env, timeout=5)

    jobs = json.loads(request("jobs"))
    assert all(job["program"] != "touch" for job in jobs)
    job = str(jobs[0]["id"])
    assert json.loads(request("wait", job))["phase"] == "Done"
    assert subprocess.check_output([binary, "output", job], env=env, timeout=5) == b"survived\n"
    tty = Terminal(dict(env, NO_COLOR="1"))
    try:
        os.write(tty.fd, b"echo plain\r")
        assert b"\x1b[" not in tty.until(disable)
        assert b"plain\r\n" in tty.prompt()
    finally:
        tty.close(clean=True)

# The terminal consumes its configured suspend character, but a captured
# foreground pipeline must not be killed by the resulting SIGTSTP. A
# program reading stdin must not see the key as an extra data byte.
with tempfile.TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="ted", TERM="xterm", NO_COLOR="1")
    for n, suspend in enumerate((b"\x1a", b"\x1d")):
        tty = Terminal(env, suspend_key=suspend)
        clean = False
        try:
            source = (b"python3 -c 'import sys; print(\"begin\",file=sys.stderr,flush=True); "
                      b"value=input(); print(\"finish-\"+value,flush=True); sys.exit(23)' | cat")
            os.write(tty.fd, source + b"\r")
            tty.until(disable)
            tty.until(b"begin\r\n")
            group = os.tcgetpgrp(tty.fd)
            assert group != tty.pid
            assert termios.tcgetattr(tty.fd)[6][termios.VSUSP] == suspend
            os.write(tty.fd, suspend)
            # Allow the tty to deliver its signal before sending the real
            # input. A wrongly stopped group should fail, not be resumed.
            time.sleep(.08)
            assert os.tcgetpgrp(tty.fd) == group
            os.write(tty.fd, b"live\r")
            assert b"finish-live\r\n" in tty.prompt()
            jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))
            assert len(jobs) == n + 1, jobs
            assert jobs[0]["code"] == 23 and jobs[0]["reason"] == "finished", jobs
            job = str(jobs[0]["id"])
            for stream, expected in (("out", b"finish-live\n"), ("err", b"begin\n")):
                assert subprocess.check_output([binary, "output", job, stream], env=env, timeout=5) == expected
            assert os.tcgetpgrp(tty.fd) == tty.pid
            tty.command(b"cd .")
            clean = True
        finally:
            tty.close(clean=clean)

    # A deliberate process stop cannot leave the worker wedged. Normal
    # interruption and cleanup still apply, even after a previous Ctrl-Z.
    tty = Terminal(env)
    try:
        output = tty.command(b"sh -c 'kill -STOP $$; echo unexpected'")
        assert b"interrupted" in output and b"unexpected\r\n" not in output
        jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))
        assert jobs[0]["code"] == 130 and jobs[0]["reason"] == "interrupted", jobs
        assert b"ready\r\n" in tty.command(b"echo ready")
    finally:
        tty.close(clean=True)

print("Prompt editing, foreground interruption and terminal disconnect passed.")
