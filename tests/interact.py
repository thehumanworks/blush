"""Exercise direct terminal ownership with a real session, process group and PTY."""
import json
from contextlib import closing
import os
import select
import signal
import subprocess
import sys
import tempfile
import termios
import time
import tty
from pathlib import Path


def fixture():
    # Change the terminal like a full-screen program, deliberately leaving the
    # modified modes in place on exit. SIGINT and SIGTSTP come from the PTY.
    assert os.getcwd() == os.environ["PWD"] == os.environ["WORK"]
    assert all(os.isatty(fd) and os.tcgetpgrp(fd) == os.getpid() for fd in range(3))
    assert signal.getsignal(signal.SIGINT) != signal.SIG_IGN
    assert signal.getsignal(signal.SIGTSTP) == signal.SIG_DFL
    flags = termios.ECHO | termios.ICANON | termios.ISIG
    assert termios.tcgetattr(0)[3] & flags == flags
    if sys.argv[2:]:
        assert sys.argv[2:] == ["", "a | b", "$(exit 1)", "🩸"]

    def resumed(*_):
        assert os.tcgetpgrp(0) == os.getpid()
        assert termios.tcgetattr(0) == modes
        assert not os.get_blocking(0)
        os.write(1, b"resumed\n")

    def resized(*_):
        size = os.get_terminal_size()
        os.write(1, f"{size.columns}x{size.lines}\n".encode())

    def hangup(*_):
        Path("hung-up").touch()
        os._exit(0)

    assert os.get_blocking(0)
    os.set_blocking(0, False)
    tty.setcbreak(0)
    modes = termios.tcgetattr(0)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    signal.signal(signal.SIGCONT, resumed)
    signal.signal(signal.SIGWINCH, resized)
    signal.signal(signal.SIGHUP, hangup)
    os.write(1, b"\x1b[?1049hstdout\n")
    os.write(2, b"stderr ready\n")
    # Darwin can report readiness on SIGCONT before a key is available
    # on the restored nonblocking PTY. Wait within the original budget.
    end = time.monotonic() + 8
    while True:
        remaining = end - time.monotonic()
        assert remaining > 0 and select.select([0], [], [], remaining)[0]
        try:
            assert os.read(0, 1) == b"q"
            break
        except BlockingIOError:
            continue
    sys.exit(37)


if sys.argv[1] == "--fixture":
    fixture()


class Terminal:
    def __init__(self, *args):
        self.pending = b""
        self.fd, slave = os.openpty()
        self.modes = termios.tcgetattr(slave)
        self.pid = os.fork()
        if not self.pid:
            os.close(self.fd)
            os.login_tty(slave)
            signal.signal(signal.SIGTSTP, signal.SIG_IGN)  # The child must reset this.
            os.chdir(root if args == ("--native",) else work)
            os.execve(binary, [binary, *args], env)
        os.close(slave)

    def until(self, needle):
        end = time.monotonic() + 5
        while needle not in self.pending:
            assert select.select([self.fd], [], [], max(0, end - time.monotonic()))[0], self.pending[-500:]
            chunk = os.read(self.fd, 8192)
            assert chunk, self.pending[-500:]
            self.pending += chunk
        result, self.pending = self.pending.split(needle, 1)
        return result

    def send(self, text):
        os.write(self.fd, text)

    def command(self, text):
        self.send(text + b"\r")
        return self.until(b"\x1b[?2004l")

    def prompt(self):
        result = self.until(b"\x1b[?2004h")
        self.badge = self.until("❯ ".encode())
        assert os.tcgetpgrp(self.fd) == self.pid
        return result

    def ready(self):
        assert b"\x1b[?1049hstdout\r\n" in self.until(b"stderr ready\r\n")
        assert os.tcgetpgrp(self.fd) != self.pid

    def finish_prompt(self):
        # Darwin can wait for the PTY reader to drain the last prompt
        # writes before the shell exits. Read them before waiting for it.
        self.send(b"\x04")
        self.until(b"\x1b[?2004l")
        self.until(b"\r\n")
        return self.finish()

    def finish(self):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.pid = None
                assert termios.tcgetattr(self.fd) == self.modes
                return os.waitstatus_to_exitcode(status)
            time.sleep(.01)
        raise AssertionError("shell hung")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        os.close(self.fd)
        if self.pid:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)


binary = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    work = root / "work"
    work.mkdir()
    (work / "probe.py").symlink_to(Path(__file__).resolve())
    home = root / "home"
    env = dict(os.environ, WORK=str(work), BLUSH_HOME=str(home), BLUSH_AS="ted", TERM="xterm")
    args = ["interact", "--", "python3", "probe.py", "--fixture"]
    bad = subprocess.run([binary, *args], env=env, capture_output=True, timeout=5)
    assert bad.returncode and b"terminal_required" in bad.stderr, bad

    # All descriptors can be TTYs even when none is our controlling terminal.
    master, slave = os.openpty()
    try:
        bad = subprocess.run([binary, *args], env=env, stdin=slave, stdout=slave,
                             stderr=slave, start_new_session=True, timeout=5)
        assert bad.returncode and select.select([master], [], [], 1)[0]
        assert b"terminal_required" in os.read(master, 4096)
    finally:
        os.close(master)
        os.close(slave)

    with Terminal(*args, "", "a | b", "$(exit 1)", "🩸") as term:
        term.ready()
        termios.tcsetwinsize(term.fd, (41, 113))
        term.until(b"113x41\r\n")
        term.send(b"q")
        assert term.finish() == 37
    with Terminal(*args) as term:
        term.ready()
        term.send(b"\x03")
        assert term.finish() == 130
    assert not home.exists()

    with Terminal("--native") as term:
        term.prompt()
        vanishing = root / "vanishing"
        vanishing.mkdir()
        term.command(b"cd vanishing")
        term.prompt()
        vanishing.rename(root / "moved")
        term.command(b"interact pwd")
        issue = term.prompt()
        assert b"working directory unavailable" in issue and b"absolute" in issue, issue
        assert b"not found" not in issue
        vanishing.mkdir()
        term.command(b"interact touch unexpected")
        issue = term.prompt()
        assert b"working directory replaced" in issue and b"absolute" in issue, issue
        assert not (vanishing / "unexpected").exists() and not (root / "moved/unexpected").exists()
        term.command(b"cd /")
        term.prompt()
        term.command(b"interact pwd")
        assert b"/\r\n" in term.prompt()
        assert term.finish_prompt() == 0

    probe = b"interact python3 probe.py --fixture"
    with Terminal("--native") as term:
        term.prompt()
        term.command(b"cd work")
        term.prompt()
        term.command(b"interact ./missing-blush-program")
        assert b"not found" in term.prompt()
        term.command(probe + b" || touch unexpected")
        term.ready()
        term.send(b"\x1a")
        assert b"suspended" in term.prompt()
        assert not (work / "unexpected").exists()
        term.command(b"interact true")
        assert b"interactive_job_stopped" in term.prompt()
        term.command(b"fg")
        term.until(b"resumed\r\n")
        term.send(b"\x03")
        term.prompt()
        term.command(b"fg")
        assert b"no_stopped_job" in term.prompt()

        # A job killed while stopped must not leave a stale group for fg.
        term.command(probe)
        term.ready()
        pid = os.tcgetpgrp(term.fd)
        term.send(b"\x1a")
        assert b"suspended" in term.prompt()
        if sys.platform == "darwin":
            with closing(select.kqueue()) as queue:
                event = select.kevent(pid, filter=select.KQ_FILTER_PROC,
                                      flags=select.KQ_EV_ADD, fflags=select.KQ_NOTE_EXIT)
                queue.control([event], 0)
                os.kill(pid, signal.SIGKILL)
                assert queue.control(None, 1, 5)[0].fflags & select.KQ_NOTE_EXIT
        else:
            exited = os.pidfd_open(pid)
            try:
                os.kill(pid, signal.SIGKILL)
                assert select.select([exited], [], [], 5)[0]
            finally:
                os.close(exited)
        term.command(b"fg")
        assert b"no_stopped_job" in term.prompt()

        term.command(probe)
        term.ready()
        term.send(b"\x1a")
        assert b"suspended" in term.prompt()
        term.finish_prompt()
        end = time.monotonic() + 5
        while not (work / "hung-up").exists():
            assert time.monotonic() < end, "stopped job did not receive SIGHUP"
            time.sleep(.01)
    # Suspension ends the chain even after a one-shot shell hangs up the group.
    with Terminal("--private", "--native", "-c", "interact sh -c 'kill -STOP $$' || touch unexpected") as term:
        term.until(b"suspended outside a prompt")
        term.until(b"\n")
        assert term.finish() == 128 + signal.SIGSTOP and not (work / "unexpected").exists()
    # There is no prompt to resume a stopped one-shot invocation.
    with Terminal(*args) as term:
        term.ready()
        term.send(b"\x1a")
        term.until(b"suspended outside a prompt")
        term.until(b"\n")
        assert term.finish() == 128 + signal.SIGTSTP
    assert json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5)) == []

    # Add the actual interpreter by basename. Its probe needs all three
    # streams, terminal control and an unmodified argv through suspend/fg.
    env.update(BLUSH_INTERACTIVE="other:python3", NO_COLOR="1")
    with Terminal("--native") as term:
        term.prompt()
        term.command(b"cd work")
        term.prompt()
        term.command(b"printf before")
        assert b"before" in term.prompt() and b"%" in term.badge
        submitted = term.command("""python3 probe.py --fixture '' 'a | b' '$(exit 1)' 🩸""".encode())
        term.ready()
        assert "native·tty".encode() in submitted
        term.send(b"\x1a")
        assert b"suspended" in term.prompt()
        term.command(b"python3 -c 'open(\"unwanted\",\"w\")'")
        assert b"interactive_job_stopped" in term.prompt() and not (work / "unwanted").exists()
        term.command(b"fg")
        term.until(b"resumed\r\n")
        term.send(b"q")
        result = term.prompt()
        assert b"[37]" in term.badge and b"%" not in term.badge, (result, term.badge)
        # Up skips the direct program, the rejected attachment and fg.
        term.command(b"\x1b[A")
        assert b"before" in term.prompt()
        for cmd in (b"b run -- python3 -c 'print(45)'", b"python3 -c 'print(45)' | cat"):
            assert "native·tty".encode() not in term.command(cmd)
            assert b"45" in term.prompt()
        assert term.finish_prompt() == 0
    jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], env=env, timeout=5))
    assert len(jobs) == 4, jobs
    for path in home.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert b"probe.py" not in data and b"unwanted" not in data, path

print("Interactive terminal ownership, resize, interruption, suspend/resume and cleanup passed.")
