"""Compare actual Bash workloads and use Blush from one resident interpreter."""
from contextlib import contextmanager
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import time

binary = Path(sys.argv[1]).resolve(strict=True)
mark = "❯ ".encode()
bash = shutil.which("bash")
assert bash, "The Bash session tests require bash on PATH"


def run(*args, data=b"", env=None):
    return subprocess.run(args, cwd=root, env=env or environment, input=data,
                          capture_output=True, timeout=10)


def same(*args, data=b""):
    # Name the interpreter exactly the same way in diagnostics and $0.
    direct = run("bash", *args, data=data)
    actual = run(binary, "bash", *args, data=data)
    assert (actual.stdout, actual.stderr, actual.returncode) == (
        direct.stdout, direct.stderr, direct.returncode), (direct, actual)


class Shell:
    def __init__(self, fd, pid):
        self.fd = fd
        self.pid = pid
        self.pending = b""

    def until(self, end=mark):
        stop = time.monotonic() + 7
        while end not in self.pending:
            assert select.select([self.fd], [], [], max(0, stop - time.monotonic()))[0], (
                end, self.pending[-400:])
            chunk = os.read(self.fd, 65536)
            assert chunk, self.pending
            self.pending += chunk
        head, self.pending = self.pending.split(end, 1)
        return head

    def command(self, text):
        os.write(self.fd, text.encode() + b"\r")
        # Readline may repaint a colored prompt before accepting input.
        # Cross the submitted line first so a repaint cannot end a command.
        self.until(b"\n")
        return self.until()

    def native(self, text):
        # Mail and job notifications can redraw the previous prompt.
        # Cross the editor's submit and re-enable sequences before returning.
        os.write(self.fd, text.encode() + b"\r")
        self.until(b"\x1b[?2004l")
        output = self.until(b"\x1b[?2004h")
        return output + self.until()

    def finish(self, code, *, send=None):
        # Drain through shell shutdown. Darwin may wait on outstanding PTY output.
        os.write(self.fd, send or f"exit {code}\r".encode())
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if select.select([self.fd], [], [], .03)[0]:
                try:
                    os.read(self.fd, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
            done, status = os.waitpid(self.pid, os.WNOHANG)
            if done:
                self.pid = None
                assert os.waitstatus_to_exitcode(status) == code
                return
        raise AssertionError("session failed to close")


@contextmanager
def session(*args, who="ada", color=False, controlled=True, **variables):
    env = dict(environment, TERM="xterm-256color", BLUSH_AS=who, **variables)
    if not color:
        env["NO_COLOR"] = "1"
    if controlled:
        pid, fd = pty.fork()
    else:
        # Codex can pass a PTY without assigning a controlling terminal.
        fd, slave = os.openpty()
        pid = os.fork()
        if not pid:
            os.setsid()
            os.close(fd)
            for stream in range(3):
                os.dup2(slave, stream)
        os.close(slave)
    if not pid:
        os.chdir(root)
        termios.tcsetwinsize(0, (30, 120))
        os.execve(binary, [str(binary), *args], env)
    sh = Shell(fd, pid)
    try:
        yield sh
    finally:
        os.close(fd)
        if sh.pid is not None:
            try:
                os.kill(sh.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(sh.pid, 0)


# A stored check must keep its identity across all three native surfaces
# and a round trip through real Bash, even with an unrelated b on PATH.
with tempfile.TemporaryDirectory(prefix="blush boundary ") as directory:
    root = Path(directory).resolve()
    home = root / "state"
    environment = dict(PATH=f"{root}:{os.environ['PATH']}", HOME=str(root), BLUSH_HOME=str(home),
                       BLUSH_AS="ada", LC_ALL=os.environ.get("LANG") or "C")
    private = run(binary, "--native", "-c", "b --private run -- printf CANARY",
                  env=dict(environment, BLUSH_HOME="relative"))
    assert private.returncode == 0 and private.stdout == b"CANARY" and not home.exists()
    for argv in [("exit", "0"), ("--native", "-c", "b exit 0"), ("script", "-")]:
        before = run(binary, *argv, data=b"touch wrong\nexit 0\n")
        assert before.returncode == 1 and b"prompt_only" in before.stderr, before
        assert not (root / "wrong").exists() and not home.exists()
    for name in ("task", "b", "blush", "peers", "await"):
        decoy = root / name
        decoy.write_text('#!/bin/sh\necho external > selected\n')
        decoy.chmod(0o755)
    for prefix in ("", "b ", "blush "):
        probe = run(binary, "--native", "-c", prefix + "bash -c 'cat; b --json peers'", data=b"in\x00put")
        assert probe.returncode == 0 and probe.stdout.startswith(b"in\x00put"), probe
        assert json.loads(probe.stdout[6:])["identity"] == "ada"
        for bad in ("bash -c 'echo CANARY' | cat", "bash -c 'echo CANARY' > wrong",
                    '"$BLUSH" --json task CANARY', "task old --", "task key -- $1", "peers extra", "batch bad --jobs 0 plan",
                    "team send @dev id 'bad JSON'", "cell fit retry left left", "await 20 invalid"):
            source = ("touch wrong\n" + prefix + bad + "\n").encode()
            p = run(binary, "script", "-", "touch", data=source)
            assert p.returncode == 1 and not p.stdout and not (root / "wrong").exists(), (bad, p)
    launch = b"""task check -- sh -c 'echo first; echo broken >&2; exit 23' # && touch wrong
b task check wait || blush task check err
"""
    p = run(binary, "script", "-", data=launch)
    assert p.returncode == 0 and p.stdout.endswith(b"broken\n"), p
    job = json.loads(run(binary, "--json", "task", "check").stdout)
    assert job["outcome"]["code"] == 23
    for controlled, entry in ((True, "bash"), (False, "b bash")):
        with session(controlled=controlled) as sh:
            intro = sh.until()
            assert b"plaintext" in intro and b"native" in intro and b"@ada" in intro, intro
            for line in ("peers", "b peers", "blush peers"):
                assert b"@ada" in sh.command(line)
            assert json.loads(run(binary, "peers").stdout)["peers"] == ["ada"]
            assert b"guest_standalone" in sh.command("bash -c 'echo CANARY' | cat")
            assert b"terminal_options" in sh.command("b --json interact -- touch wrong")
            problem = sh.command('"$BLUSH" --json task check')
            assert b"dynamic_command" in problem and b"b --json tasks" in problem, problem
            assert b"CANARY" in sh.command("b --private run -- printf CANARY")
            assert b"CANARY" in sh.command("bash -c 'printf CANARY'")
            entered = sh.command(entry)
            assert b"bash @ada" in entered, (controlled, entered)
            sh.command("parts=('a b' c)")
            assert b"<a b><c>" in sh.command(r"""printf '<%s>' "${parts[@]}"; echo""")
            assert b"CANARY" in sh.command("echo CANARY")
            assert b"first\r\n" in sh.command("b task check out")
            assert b"native" in sh.command("exit")
            assert b"broken\r\n" in sh.command("task check err")
            sh.finish(0, send=b"exit\r")
        assert not json.loads(run(binary, "peers").stdout)["peers"]
    # isatty alone cannot establish foreground ownership. No fallback
    # launch or receipt when the caller supplied a PTY without control.
    with session(controlled=False, BLUSH_INTERACTIVE="touch") as sh:
        sh.until()
        error = sh.command("touch wrong CANARY")
        assert b"terminal_required" in error and b"bash" in error, error
        sh.finish(1, send=b"exit\r")
    assert not (root / "CANARY").exists()
    command = 'unset -f b; PATH=/missing; "$BLUSH" --json task check'
    again = run(binary, "join", "ada", "--", "bash", "-c", command)
    assert json.loads(again.stdout)["id"] == job["id"]
    assert len(json.loads(run(binary, "jobs").stdout)) == 1
    assert all(b"CANARY" not in f.read_bytes() for f in home.rglob("*") if f.is_file())
    assert not (root / "selected").exists() and not (root / "wrong").exists()
    assert run(binary, "--native", "-c", "task check err | cat").stdout == b"broken\n"
    assert run(binary, "--native", "-c", "'task'").returncode == 0 and (root / "selected").exists()
    with session("join", "ada") as sh:
        sh.until()
        output = sh.command(r"""printf '%s\n' '{"k":"blue"}' | b records get k""")
        assert b'"blue"' in output and b"[0]" in output, output
        latest = json.loads(run(binary, "jobs").stdout)[0]
        assert f"%{latest['id']} ".encode() in output, output
        assert b"[1]" in sh.command("false | true && touch wrong") and not (root / "wrong").exists()
        assert b"task_usage" in sh.command("task")
        assert b"  @ada" in sh.command("b && peers")
        sh.finish(0, send=b"exit\r")

    # A successful assignment can end with a deliberately cancelled server.
    # Override the prompt status without reading the store or losing other work.
    with session() as sh:
        sh.until()
        sh.native("task live -- sh -c 'echo awake; exec sleep 20'")
        assert b"awake" in sh.native("search --wait 5000 awake task:live:out")
        sh.native("task site -- sleep 20")
        sh.native("task site cancel")
        end = sh.native("task site wait")
        assert b"cancelled" in end and b"[130]" in end, end
        cancelled = run(binary, "--json", "task", "site", "wait")
        assert cancelled.returncode == 130
        with (home / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            sh.finish(0)
    again = run(binary, "--json", "task", "site", "wait")
    assert again.returncode == 130 and again.stdout == cancelled.stdout
    with session() as sh:
        sh.until()
        live = sh.native("b --json task live")
        assert b'"Running"' in live, live
        sh.native("task live cancel")
        end = sh.native("task live wait")
        assert b"cancelled" in end and b"[130]" in end, end
        sh.finish(130, send=b"exit\r")
    with session() as sh:
        sh.until()
        assert b"invalid_exit_status" in sh.native("exit 256")
        sh.finish(1, send=b"\x04")
    with session() as sh:
        sh.until()
        sh.native("let result '008'")
        sh.finish(8, send=b"b exit $result\r")


with tempfile.TemporaryDirectory(prefix="blush bash ") as directory:
    root = Path(directory).resolve()
    home = root / "shared home"
    environment = dict(PATH=os.environ["PATH"], HOME=str(root), BLUSH_HOME=str(home), BLUSH_SHELL="bash",
                       LC_ALL=os.environ.get("LC_ALL") or os.environ.get("LANG") or "C")
    (root / ".bashrc").write_text("echo unexpected-startup > started\n")
    (root / ".bash_history").write_text("echo unrelated-session\n")
    (root / "one file.txt").write_text("word\n")
    (root / "another.txt").write_text("next\n")
    (root / "env.sh").write_text("export ACTUAL=42\n")
    (root / "input.sh").write_text('printf "script <%s>\\n" "$0" "$1" "$@"\nexit 6\n')
    for script in (
        'set -e; for f in *.txt; do printf "<%s>\\n" "$f"; done',
        "a=('a b' 'two'); f() { printf '<%s>\\n' \"$@\"; }; f \"${a[@]}\"",
        'set -o pipefail; (exit 19) | cat',
        'printf "%s\\n" "$0" "$1" "$2" "$#" "$@"',
        'echo "$(cat <(printf ok))"; A=4 bash -c \'echo "$A"\'',
        "cat <<'BODY'\n$literal %88.err | @no-one\nBODY\n",
        'source ./env.sh; [[ $ACTUAL == 42 ]] && echo $((ACTUAL * 2))',
        "trap 'echo final' EXIT; false || exit 23",
        'printf "%s\\n" "$@" | while read -r row; do echo "$row"; done',
        "printf 'not-run\\n'; do",
        "cat; exit 127",
    ):
        same("-c", script, "agent", "a b", "%x.out", "", data=b"in\0line\n")
    # An explicitly requested interactive login reads the user's profile,
    # independently of the managed Bash prompt below.
    (root / ".bash_profile").write_text("shopt -q login_shell && echo LOGIN-PROFILE\nPS1='login-test> '\n")
    with session("bash", "-il", HISTFILE=os.devnull) as sh:
        banner = sh.until(b"login-test> ")
        assert banner.count(b"LOGIN-PROFILE") == 1 and b"Blush Bash" not in banner, banner
        sh.finish(17)
    same("input.sh", "a b", "")
    same("--help")
    same("-s", "--", "one", data=b'printf "arg <%s>\\n" "$1"\n')
    same(data=b"echo stdin\nexit 7\n")
    same("-c", 'printf "%s" "$1"', "agent", b"raw-\xff")
    assert not home.exists()
    for args in (["--json", "bash", "-c", "touch ran"], ["join", "lin", "touch", "ran"],
                 ["join", "../bad", "--", "touch", "ran"], ["join", "lin", "--"],
                 ["--id", "id", "join", "lin", "--", "touch", "ran"], ["join", "lin"],
                 ["--native"], ["--private", "bash", "-c", "touch ran"]):
        result = run(binary, *args)
        assert result.returncode and not (root / "ran").exists() and not home.exists(), result
    # Blush source stays in its own language. There is never a second parse.
    result = run(binary, "--native", "-c", "touch ran; false")
    assert result.returncode and not (root / "ran").exists() and not home.exists()
    missing = run(binary, "bash", "-c", "echo bad", env=dict(environment, PATH=directory))
    assert missing.returncode == 127 and b"--native" in missing.stderr
    # After -- even b is a program. Distinguish failure to start from
    # a running program that happens to return the same status.
    for name in ("b", "blush", "unrelated"):
        args = (binary, "join", "review", "--", name, "CANARY")
        child = run(*args, env=dict(environment, PATH=directory))
        assert child.returncode == 127 and b"CANARY" not in child.stderr, child
        assert (b"absolute path" in child.stderr) == (name != "unrelated"), child
    path = root / "b"
    args = (binary, "join", "review", "--", "b")
    path.write_text("#!/bin/sh\nprintf ran\nexit 127\n")
    denied = run(*args, env=dict(environment, PATH=directory))
    assert denied.returncode == 126 and b"absolute path" not in denied.stderr, denied
    path.chmod(0o700)
    child = run(*args, env=dict(environment, PATH=directory))
    assert (child.returncode, child.stdout, child.stderr) == (127, b"ran", b""), child
    path.write_text("#!/missing/blush-interpreter\n")
    missing = run(*args, env=dict(environment, PATH=directory))
    assert missing.returncode == 127 and b"interpreter not found" in missing.stderr, missing
    plain = root / "plain"
    plain.write_text("echo ran > ran\n")
    plain.chmod(0o700)
    for name in ("./plain", "plain"):
        rejected = run(binary, "join", "review", "--", name, env=dict(environment, PATH=directory))
        assert rejected.returncode == 126 and not (root / "ran").exists(), rejected
    raw = run(binary, "join", "review", "--", "bash", "-c", 'printf "%s" "$1"', "example", b"\xfe")
    assert raw.returncode == 0 and raw.stdout == b"\xfe", raw
    # A non-shell agent starts a new Bash per request. A login profile
    # may reset PATH and another parent may have exported its own b.
    tool = root / "tools $(touch ran) '"
    tool.mkdir()
    saved = tool / "blush"
    shutil.copy2(binary, saved)
    child = run(saved, "join", "review", "--", sys.executable, "-c",
                'import subprocess; subprocess.run(["bash", "-c", "PATH=/missing; b --json peers"], check=True)',
                env={**environment, "BASH_FUNC_b%%": "() { echo wrong; }"})
    assert not child.stderr and child.returncode == 0 and not (root / "ran").exists(), child
    assert json.loads(child.stdout) == {"identity": "review", "peers": ["review"]}, child
    # Tools which discard exported functions can still call the binary.
    child = run(saved, "join", "review", "--", "bash", "-c",
                'unset -f b; PATH=/missing; "$BLUSH" --json peers')
    assert json.loads(child.stdout)["identity"] == "review" and not child.stderr, child
    # An explicit standalone Bash script retains its own exported
    # functions. Bash verbose mode would reveal any extra imports.
    same("-vc", "exit 27")
    child = run(saved, "bash", "-c", "b", env={**environment, "BASH_FUNC_b%%": "() { echo original; }"})
    assert child.stdout == b"original\n" and not child.stderr, child
    with session("bash", BLUSH_HOME=str(root / "dispatch")) as sh:
        sh.until()
        for entry in ("b", "blush", '"$BLUSH"'):
            source = r"""-c 'printf "%s\n" "$1"' tool value"""
            assert b"value\r\n" in sh.command(f"{entry} {source}")
            assert b"tool\r\n" in sh.command(f"{entry} --native {source}")
            assert b"--native -c" in sh.command(f"{entry} --json -c 'touch ran'")
        assert not (root / "ran").exists()
        completed = sh.command("b --json --rows --n\t\t'printf 42'")
        assert b'"rows":[42]' in completed, completed
        sh.finish(0)
    with session() as sh:
        intro = sh.until()
        assert b"b task" in intro and b"@ada ~ " in intro and b"\x1b[38;" not in intro, intro
        assert os.tcgetpgrp(sh.fd) == sh.pid
        assert b'"identity":"ada"' in sh.command("bash -c 'b --json peers'")
        assert b"unrelated-session" not in sh.command("history")
        sh.command("source ./env.sh; f() { printf 'from function %s\\n' \"$ACTUAL\"; }")
        sh.command("a=('a b' c)")
        assert b"from function 42\r\n" in sh.command("f")
        assert b"[a b][c]\r\n" in sh.command("printf '[%s]' \"${a[@]}\"; echo")
        assert b"one file.txt" in sh.command('printf "%s\\n" *.txt')
        assert b"[1]" in sh.command("false")
        assert b"status=1\r\n" in sh.command('echo status=$?')
        assert b"0 1 0\r\n" in sh.command('true | false | true; echo "${PIPESTATUS[*]}"')
        assert b"Saved " in sh.command("cat <<'END'\nSaved $1\nEND")
        assert b"@ada ~/sub " in sh.command("mkdir sub && cd sub")
        # Both b and the full shell name resolve when it isn't in PATH.
        assert b"@ada" in sh.command("b")
        guide = sh.command("blush help task")
        assert b"b task KEY" in guide and b'"$BLUSH" tasks' in guide, guide
        assert b"Start one with b task KEY" in sh.command("b tasks")
        assert b"queued" in sh.command("b task check -- sh -c 'echo ok-$ACTUAL; exit 17'")
        assert b"exit 17" in sh.command("b task check wait")
        assert b"ok-42\r\n" in sh.command("b task check out | head -1")
        assert b"exit 17" in sh.command("b task check wa\t")
        saved_job = json.loads(run(binary, "--json", "jobs").stdout)[0]
        ref = "%" + str(saved_job["id"])
        sh.command("set -u")
        assert b"List up to 16 pending messages" in sh.command("b inbox --he\t")
        assert b'"name":"jobs"' in sh.command("blush --json jobs --he\t")
        assert b"BLUSH_MCP_CONFIG" in sh.command("b mcp --he\t")
        for command, index in (("b mcp", 2), ("blush mcp --json", 3)):
            replies = sh.command(f"COMP_WORDS=({command} ''); COMP_CWORD={index}; "
                                 '__blush_complete; echo "${COMPREPLY[*]}"')
            assert b"servers tools schema call" in replies, replies
        for command in ("b records --help", "b help records"):
            assert b"Blush pipeline" in sh.command(command + " wh\t")
        assert b"s1." in sh.command("b home --sc\t")
        sh.command("saved=$(b home --scope)")
        assert b"ok-42\r\n" in sh.command('b home --ex\t"$saved" && b task check out')
        blocked = sh.command('BLUSH_AS=peer b home --expect "$saved" && b task check out')
        assert b"scope_mismatch" in blocked and b"ok-42" not in blocked
        assert b"ok-42\r\n" in sh.command(f"b {ref}.o\t | tail -n 1")
        assert (ref + ".err is empty (sh)").encode() in sh.command(f"b {ref}.e\t")
        assert b'"stream":"err"' in sh.command(f"b --json {ref}.e\t")
        assert b"Read a job receipt" in sh.command("b help res\t")
        assert b"b team inbox" in sh.command("b help mai\t")
        assert b"Keep a check in one tool call" in sh.command("b help too\t")
        joined = sh.command("b --json --rows task check --w\t\tsh -c 'echo ok-$ACTUAL; exit 17'")
        assert b'"duplicate":true' in joined and b'"rows_state":"failed"' in joined, joined
        assert b'"failure_stage":1' in sh.command(f"b --json {ref}")
        empty = sh.command("b stderr task:check failure")
        assert f"{ref} stage 1 stderr  ·  complete  ·  0 bytes\r\n".encode() in empty, empty
        assert b'"rows_state":"failed"' in sh.command("b --json --rows %\t")
        sh.command("set +u")
        # Bash jobs remain in their own namespace while b reads a receipt.
        sh.command("sleep 15 &")
        assert b"ok-42" in sh.command(f"b {ref}.out")
        assert b"sleep 15" in sh.command("jobs %+")
        sh.command("kill %+; wait")
        sh.finish(12)
    assert not (root / "started").exists()
    assert (root / ".bash_history").read_text() == "echo unrelated-session\n"
    assert len(json.loads(run(binary, "--json", "jobs").stdout)) == 1
    report = json.loads(run(binary, "--json", "run", "--", sys.executable, "-c",
                            "import os; os.write(2, b'bad\\x1b[2J\\r\\xff\\n' + b'x'*70000)").stdout)
    err = report["err"]["ref"]
    with session("join", "ada", color=True) as sh:
        intro = sh.until()
        assert b"@ada" in intro and b"\x1b[38;5;204m" in intro, intro
        assert b"ok-42" in sh.command("b task check out")
        assert b"check" in sh.command("b tasks")
        preview = sh.command(f"b {err}")
        assert b"bad\\x1b[2J" in preview and b"\x1b[2J" not in preview
        assert f'b --json output {report["id"]} err 4096'.encode() in preview
        assert b"70010" in sh.command(f"b {err} | wc -c")
        stage = f"b stderr %{report['id']} 1"
        suffix = sh.command(stage)
        header = f"%{report['id']} stage 1 stderr  ·  truncated  ·  last 16384 of 70010 bytes\r\n"
        assert header.encode() + b"x" * 16384 + b"\r\n" in suffix
        assert b"16384" in sh.command(stage + " | wc -c")
        sh.command(f"b {err} > saved.err")
        assert (root / "saved.err").read_bytes() == b'bad\x1b[2J\r\xff\n' + b'x'*70000
        sh.finish(0)
    # Deliver before the recipient has ever joined this home.
    mail_home = str(root / "mail")
    with session("join", "local", BLUSH_HOME=mail_home) as sender:
        sender.until()
        send = """send lin review '{"job":41}'"""
        saved = sender.command("b " + send)
        assert "Saved review in @lin’s inbox".encode() in saved and b"job" not in saved, saved
        assert "Already saved review in @lin’s inbox".encode() in sender.command("b " + send)
        assert "@local · inbox empty".encode() in sender.command("b inbox")
        retry = b'{"id":"review","duplicate":true}\r\n'
        assert retry in sender.command("b --json " + send)
        assert retry in sender.command("b " + send + " | cat")
        with session("join", "lin", BLUSH_HOME=mail_home) as recipient:
            recipient.until()
            index = recipient.command("b inbox")
            assert "@lin · inbox · 1 pending".encode() in index and b"@local  review" in index, index
            page = run(binary, "inbox", env=dict(environment, BLUSH_AS="lin", BLUSH_HOME=mail_home)).stdout
            message, = json.loads(page)["messages"]
            assert page.strip() in recipient.command("b --json inbox")
            assert page.strip() in recipient.command("b inbox | cat")
            assert message["id"] == "review" and message["body"] == {"job": 41}
            assert b'"pending":true' in recipient.command("b read review")
            answer = recipient.command("""b reply review result '{"ok":true}'""")
            assert "Saved result in @local’s inbox".encode() in answer and b"ok" not in answer, answer
            index = sender.command("b inbox")
            assert "@local · inbox · 1 pending".encode() in index and b"@lin  result  reply to review" in index
            assert b"Already saved" in sender.command("b " + send)
            assert "@lin · inbox empty".encode() in recipient.command("b inbox")
            recipient.finish(0)
        sender.finish(0)
    with session("join", "@west", POSIXLY_CORRECT="1", POSIX_PEDANTIC="1", SHELLOPTS="posix") as sh:
        assert b"@west" in sh.until()
        assert b"request_not_found" in sh.command("b task check")
        with session("join", "ada") as sender:
            sender.until()
            assert json.loads(run(binary, "--json", "peers").stdout)["peers"] == ["ada", "west"]
            with session("join", "ada") as other:
                other.until()
                assert json.loads(run(binary, "--json", "peers").stdout)["peers"] == ["ada", "west"]
                other.finish(0)
            assert b"@ada" in sh.command("b peers")
            assert b"queued" in sender.command(
                r"""b task report -- bash -c 'printf "bad\\033[2J\\nline two\\377" >&2; exit 9'""")
            assert b"exit 9" in sender.command("b task report wait")
            report = json.loads(
                run(binary, "--json", "task", "report", env=dict(environment, BLUSH_AS="ada")).stdout)
            stage = "b stderr task:report failure"
            preview = sender.command(stage)
            raw = b"bad\x1b[2J\nline two\xff"
            assert f"%{report['id']} stage 1 stderr  ·  complete  ·  {len(raw)} bytes\r\n".encode() in preview
            assert "bad\\x1b[2J\r\nline two\ufffd\r\n".encode() in preview and b"\x1b[2J" not in preview, preview
            document = sender.command("b --json stderr task:report failure")
            assert b'"truncated":false' in document and b"stage 1 stderr" not in document, document
            sender.command(stage + " > report.err")
            assert (root / "report.err").read_bytes() == raw
            sent = sender.command(f"b send-stderr @west trace %{report['id']} fai\t")
            assert "Saved trace in @west’s inbox".encode() in sent and b"bad" not in sent, sent
            assert b"note" in sender.command("b send @wes\tnote 'true'")
            index = sh.command("b inbox")
            assert b"b read trace stderr" in index and b"base64" not in index and b"note" in index
            view = sh.command("b read trace")
            assert b"pending" in view and b"bad\\x1b[2J\r\nline two" in view and b"\x1b[2J" not in view, view
            assert b"trace" in sh.command("b ack trace")
            assert b"acknowledged" in sh.command("b read trace")
            sender.finish(0)
        assert json.loads(run(binary, "--json", "peers").stdout)["peers"] == ["west"]
        sh.finish(0)
    # A final command may replace the joined shell. POSIX lock queries
    # alone omit the querying process itself.
    for command in ([binary, "peers"], ["bash", "-c", 'exec "$BLUSH" peers']):
        me = run(binary, "join", "lin", "--", *command)
        assert json.loads(me.stdout) == {"identity": "lin", "peers": ["lin"]}, me
    # The joined process dies while a child is still running. A child
    # inheriting the descriptor must not inherit the parent's presence.
    with subprocess.Popen([binary, "join", "old", "--", binary, "join", "Lin", "--", "bash", "-c",
                           "sleep 2 & echo alive; wait"], cwd=root, env=environment,
                          stdout=subprocess.PIPE, start_new_session=True) as live:
        try:
            assert select.select([live.stdout], [], [], 5)[0] and live.stdout.readline() == b"alive\n"
            assert json.loads(run(binary, "--json", "peers").stdout)["peers"] == ["Lin"]
            live.kill()
            live.wait(timeout=5)
            assert json.loads(run(binary, "--json", "peers").stdout)["peers"] == []
        finally:
            try:
                os.killpg(live.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    # Command mode is a normal process with literal argv and regular pipes.
    child = run(binary, "join", "west", "--", sys.executable, "-c",
                "import os, sys, json; print(json.dumps([os.getenv(k) for k in "
                "['BLUSH_AS','BLUSH_HOME','BLUSH']] + sys.argv[1:] + [sys.stdin.read()])); sys.exit(23)",
                "x y", "$(touch ran)", "", data=b"stdin")
    assert child.returncode == 23 and not child.stderr, child
    assert json.loads(child.stdout) == ["west", str(home), str(binary), "x y", "$(touch ran)", "", "stdin"]
    assert not (root / "ran").exists()
    # Two live terminals in separate checkouts share only team presence
    # and the evidence their agents deliberately copy.
    tree = root / "project"
    tree.mkdir()
    for args in (["git", "init", "-q"],
                 ["git", "-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
                  "commit", "--allow-empty", "-qm", "base"],
                 [binary, "cell", "new", "builder"], [binary, "cell", "new", "checker"]):
        subprocess.run(args, env=environment, cwd=tree, check=True, stdout=subprocess.DEVNULL, timeout=10)
    del environment["BLUSH_SHELL"]
    with session("cell", "enter", "builder") as member:
        intro = member.until()
        assert b"team inbox" in intro and b"@builder cell/builder" in intro, intro
        assert b"@builder" in member.command("team peers")
        assert "builder" in json.loads(run(binary, "team", "peers").stdout)["peers"]
        member.finish(0, send=b"exit\r")
    environment["BLUSH_SHELL"] = "bash"
    with session("cell", "enter", "builder") as left, session("cell", "enter", "checker") as right:
        assert b"@builder cell/builder" in left.until()
        assert b"@checker cell/checker" in right.until()
        assert b"@checker" not in left.command("b peers")
        assert b"@checker" in left.command("b team peers")
        assert b"@checker" in left.command("bash -c 'b team peers'")
        assert b"checker" in left.command("b cell show chec\t")
        assert b"queued" in left.command("b task first -- bash -c 'echo cell-test >&2; exit 17'")
        assert b"exit 17" in left.command("b task fir\twait")
        for prefix in ("task:", "task:fir"):
            error = left.command(f"b stderr {prefix}\tfai\t")
            assert b"cell-test" in error, error
        assert "@checker · local inbox empty".encode() in right.command("b inbox")
        assert "@checker · team inbox empty".encode() in right.command("b team inbox")
        sent = right.command("b send checker draft 42")
        assert "Saved draft in @checker’s local inbox".encode() in sent, sent
        sent = left.command("b team send-stderr @check\tsample task:fir\tfai\t")
        assert "Saved sample in @checker’s team inbox".encode() in sent and b"cell-test" not in sent, sent
        local = right.command("b inbox")
        assert "@checker · local inbox · 1 pending".encode() in local and b"draft" in local and b"sample" not in local
        index = right.command("b team inbox")
        assert "@checker · team inbox · 1 pending".encode() in index and b"draft" not in index
        assert b"cell @builder job 1" in index and b"b team read sample stderr" in index, index
        assert b"cell-test" in right.command("b team read sample")
        assert b"team read sample" in right.command("b team ack sample")
        assert "Saved check in @checker’s team inbox".encode() in left.command("b team send checker check true")
        reply = right.command("b team reply check checked false")
        assert "Saved checked in @builder’s team inbox".encode() in reply and b"false" not in reply, reply
        assert b"queued" in left.command("b task price -- printf '90\\n'")
        assert b"done 0" in left.command("b task price wait")
        line = r"""printf '%s\n' '[{"key":"build","argv":["true"]},{"key":"lint","argv":["false"]}]' | b batch verify --jobs 2 -"""
        report = left.command(line)
        assert b"2/2 admitted" in report and b"build  done 0" in report and b"lint  exit 1" in report, report
        assert b"verify  failed" in left.command("b batch verify")
        assert b"batch_not_found" in right.command("b batch verify")
        sent = left.command("b team send-output @checker example task:price out")
        assert "Saved example in @checker’s team inbox".encode() in sent and b"90" not in sent, sent
        left.finish(0)
        assert b"@builder" not in right.command("b team peers")
        assert b"b team read example out" in right.command("b team inbox")
        assert b"90\r\n" in right.command("b team read example out")
        assert b"example" in right.command("b team ack example")
        right.finish(0)
print("Bash differential corpus, interactive state, completion, history, task recovery and named agents passed.")
