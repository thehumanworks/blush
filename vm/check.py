"""Opt-in Linux drill. Run one real KVM guest at a time."""

import fcntl
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
import termios
import threading
import time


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
            def until(expected):
                data = b""
                deadline = time.monotonic() + 25
                while expected not in data:
                    timeout = max(0, deadline - time.monotonic())
                    assert select.select([master], [], [], timeout)[0], data[-512:]
                    data += os.read(master, 65536)
                return data

            try:
                assert b"@local" in until("❯".encode())
                if interrupt:
                    proc.terminate()
                    assert proc.wait(timeout=10) == 143
                else:
                    os.write(master, b"v=check; type -t b\r")
                    until(b"function")
                    os.write(master, b'b task "$v" -- sh -c "exit 17"\r')
                    until(b"queued")
                    os.write(master, b"b task check wa\t\r")
                    until(b"exit 17")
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

    # Both absolute and relative symlinks resolve in the guest filesystem.
    (work / "outside").symlink_to(source / "main.c")
    (work / "sibling").symlink_to("../source/main.c")
    os.link(source / "main.c", work / "alias")
    assert b"hard link" in command("true", code=125).stderr
    (work / "alias").unlink()
    start = time.monotonic()
    result = command("blush", "bash", "-ec", r"""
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
        Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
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
    with HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=public)) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            url = f"http://10.0.2.2:{server.server_port}/hello"
            result = command("curl", "--max-time", "5", "-fsS", url, offline=False)
            assert result.stdout == b"hello from the host" and not result.stderr
        finally:
            server.shutdown()
            thread.join()
    print("Default outbound HTTP to a loopback fixture passed")
    interactive()
    interactive(interrupt=True)
    print("Managed Bash, Tab, exit, interruption and terminal restoration passed")
