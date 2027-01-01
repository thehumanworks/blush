"""Opt-in VM drill. Boot one real KVM or Apple Virtualization guest at a time."""

import fcntl
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
import ipaddress
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time


APPLE = sys.platform == "darwin"


def command(*args, offline=True, code=0):
    options = ["--offline"] if offline else []
    result = subprocess.run([launcher, *options, work, "--", *args], input=b"host input",
                            env=env, capture_output=True, timeout=60)
    assert result.returncode == code, (result.returncode, result.stderr[-512:])
    return result


def interactive(interrupt=False):
    master, slave = pty.openpty()
    original = termios.tcgetattr(slave)
    flags = fcntl.fcntl(slave, fcntl.F_GETFL)
    try:
        with subprocess.Popen([launcher, "--offline", work], env=env,
                              stdin=slave, stdout=slave, stderr=slave) as proc:
            pending = b""
            mark = "❯ ".encode()

            def until(expected):
                nonlocal pending
                deadline = time.monotonic() + 25
                while expected not in pending:
                    timeout = deadline - time.monotonic()
                    assert timeout > 0 and select.select([master], [], [], timeout)[0], pending[-512:]
                    block = os.read(master, 65536)
                    assert block, pending[-512:]
                    pending += block
                before, _, pending = pending.partition(expected)
                return before

            def line(text):
                os.write(master, text + b"\r")
                # Ignore redraws of the input line, which also contain the prompt.
                until(b"\n")
                return until(mark)

            try:
                native = "native·rec @local".encode()
                assert native in until(mark)
                if interrupt:
                    proc.terminate()
                    assert proc.wait(timeout=10) == 143
                else:
                    assert b"bash @local" in line(b"bash")
                    assert b"function" in line(b"v=check; type -t b")
                    queued = line(b'b task "$v" -- sh -c "exit 17"')
                    assert b"%1" in queued and b"queued" in queued, queued
                    bash = line(b"b task check wa\t")
                    assert b"%1" in bash and b"exit 17" in bash, bash
                    assert native in line(b"exit")
                    # A job notice can redraw the first native prompt. Cross
                    # the submit sequence before looking for the actual result.
                    os.write(master, b"task check wait\r")
                    until(b"\x1b[?2004l")
                    saved = until(b"\x1b[?2004h")
                    assert b"%1" in saved and b"exit 17" in saved, saved
                    assert native in until(mark)
                    os.write(master, b"exit 23\r")
                    assert proc.wait(timeout=10) == 23
            finally:
                if proc.poll() is None:
                    proc.terminate()
        assert termios.tcgetattr(slave) == original
        assert fcntl.fcntl(slave, fcntl.F_GETFL) == flags
    finally:
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory(prefix="blush VM, ") as directory:
    root = Path(directory)
    launcher = Path(sys.argv[1]).resolve(strict=True)
    env = dict(os.environ, HOME=directory, BLUSH_AS="host", BLUSH_HOME=str(root / "state"),
               HOST_ONLY="host")
    source, work = root / "source", root / "work"

    def git(*args):
        subprocess.run(["git", *args], check=True, env={
            "PATH": os.environ["PATH"], "HOME": directory, "GIT_CONFIG_NOSYSTEM": "1"
        })

    git("init", "-q", source)
    (source / "main.c").write_text("int main(void) {return 0;}\n")
    git("-C", source, "add", "main.c")
    git("-C", source, "-c", "user.name=Example", "-c",
        "user.email=test@example.org", "commit", "-qm", "base")
    git("clone", "-q", "--no-local", "--depth=1", source, work)
    git("-C", work, "remote", "remove", "origin")

    alias = work.with_name("WORK")
    if alias.exists() and work.samefile(alias):
        refused = subprocess.run([launcher, "--offline", alias, "--", "true"], env=dict(env, HOME=str(work)),
                                 input=b"", capture_output=True, timeout=10)
        assert refused.returncode == 125 and b"disposable project" in refused.stderr, refused

    # Both absolute and relative symlinks resolve in the guest filesystem.
    (work / "outside").symlink_to(source / "main.c")
    (work / "sibling").symlink_to("../source/main.c")
    os.link(source / "main.c", work / "alias")
    assert b"hard link" in command("true", code=125).stderr
    (work / "alias").unlink()
    start = time.monotonic()
    shell = ["bash"] if APPLE else ["blush", "bash"]
    boot_id = "macos" if APPLE else Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    result = command(*shell, "-ec", r"""
        [[ $PWD == /work && $HOME == /home/cell && $EUID != 0 ]]
        [[ -z ${HOST_ONLY+x}${BLUSH_AS+x}${BLUSH_HOME+x} ]]
        [[ ! -e $1 && ! -e outside && ! -e sibling ]]
        [[ $(cat /proc/sys/kernel/random/boot_id) != "$2" ]]
        [[ $(cat /proc/1/comm) == init && $(hostname) == blush-vm ]]
        [[ ! -e /sys/class/net/eth0 && -z $(git remote) ]]
        [[ ! -w /nix/store && -z $(cat) ]]
        gcc main.c -o demo
        ./demo
        git status --porcelain | grep -q '?? demo'
        touch "$HOME/temporary"
        printf '%s\0' "${@:3}"
    """, "check", launcher,
        boot_id,
        "", " a\nb ", "$(exit 1)", b"\xff")
    assert result.stdout == b"\0 a\nb \0$(exit 1)\0\xff\0" and not result.stderr, result
    assert (work / "demo").is_file() and not (source / "demo").exists()
    print(f"Offline boot, isolation, literal argv, Git and GCC passed in {time.monotonic()-start:.2f}s")

    result = command("python3", "-c", """
from pathlib import Path
import sys
assert not (Path.home() / "temporary").exists()
assert Path("demo").is_file()
sys.stdout.buffer.write(bytes(range(256)) * 16384)
sys.stderr.buffer.write(bytes(reversed(range(256))) * 16384)
sys.exit(37)
""", code=37)
    assert result.stdout == bytes(range(256)) * 16384
    assert result.stderr == bytes(reversed(range(256))) * 16384
    print("Fresh home, persistent project, 4 MiB per stream and status passed")

    assert b"missing-program" in command("./missing-program", code=127).stderr
    command("sh", "-c", "kill -TERM $$", code=143)
    print("Missing program and guest termination status passed")

    public = root / "fixture"
    public.mkdir()
    (public / "hello").write_bytes(b"hello from the host")
    # The Mac's private NAT interface exists only while the guest runs.
    # Bind only that address (or QEMU's loopback), never the LAN.
    probe = """
        ip route | awk '$1 == "default" && $2 == "via" {print $3; exit}' > gateway.tmp
        mv gateway.tmp gateway
        until [ -s url ]; do sleep 0.05; done
        exec curl --max-time 5 -fsS "$(cat url)"
    """
    with subprocess.Popen([launcher, work, "--", "sh", "-ec", probe],
                          env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as guest:
        try:
            until = time.monotonic() + 30
            while not (work / "gateway").is_file():
                assert guest.poll() is None and time.monotonic() < until, "gateway unavailable"
                time.sleep(0.05)
            gateway = ipaddress.IPv4Address((work / "gateway").read_text().strip())
            assert gateway.is_private and not gateway.is_unspecified, gateway
            address = str(gateway) if APPLE else "127.0.0.1"
            with HTTPServer((address, 0), partial(SimpleHTTPRequestHandler, directory=public)) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    (work / "url.tmp").write_text(f"http://{gateway}:{server.server_port}/hello")
                    (work / "url.tmp").rename(work / "url")
                    out, err = guest.communicate(timeout=15)
                    assert guest.returncode == 0 and out == b"hello from the host" and not err, (out, err)
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            if guest.poll() is None:
                guest.terminate()
    print("Default outbound HTTP to a local fixture passed")
    if APPLE:
        # A SIGKILL cannot run a Python finally block. The VZ helper
        # must release the quiet guest itself on loss of its parent.
        assert b"requires -- PROGRAM" in subprocess.run(
            [launcher, work], input=b"", env=env, capture_output=True, timeout=5).stderr
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with subprocess.Popen([launcher, "--offline", work, "--", "sh", "-c",
                                   "echo ready; exec sleep 60"], stdout=subprocess.PIPE, env=env) as parent:
                try:
                    assert select.select([parent.stdout], [], [], 20)[0] and parent.stdout.readline() == b"ready\n"
                    helper = int(subprocess.check_output(["pgrep", "-P", str(parent.pid)]))
                    parent.send_signal(sig)
                    assert parent.wait(timeout=8) == (143 if sig == signal.SIGTERM else -signal.SIGKILL)
                    until = time.monotonic() + 8
                    while True:
                        try:
                            os.kill(helper, 0)
                        except ProcessLookupError:
                            break
                        assert time.monotonic() < until, "orphaned VM helper"
                        time.sleep(.05)
                finally:
                    if parent.poll() is None:
                        parent.terminate()
        print("Unsupported PTY rejection, guest interruption and parent loss passed")
    else:
        interactive()
        interactive(interrupt=True)
        print("Native prompt, Bash, Tab, guest task recovery, exit, interruption and terminal restoration passed")
