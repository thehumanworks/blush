"""Opt-in Linux behavioral and cost check. Run one box at a time."""

from contextlib import contextmanager
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time


def command(*args, offline=False, code=0, fds=()):
    options = ["--offline"] if offline else []
    result = subprocess.run([launcher, *options, work, "--", *args], input=b"host input",
                            env=env, pass_fds=fds, capture_output=True, timeout=15)
    assert result.returncode == code, (result.returncode, result.stderr[-512:])
    return result


def process_tree(pid):
    proc = Path(f"/proc/{pid}")
    yield proc
    for child in (proc / "task" / str(pid) / "children").read_text().split():
        yield from process_tree(child)


@contextmanager
def quiet_box():
    with subprocess.Popen([launcher, work, "--", "sleep", "30"], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    tree = list(process_tree(proc.pid))
                    if (tree[-1] / "comm").read_text().strip() == "sleep":
                        break
                except FileNotFoundError:
                    pass  # A short-lived setup process exited during the scan.
                assert proc.poll() is None
                time.sleep(0.01)
            else:
                raise AssertionError("sleep did not start")
            time.sleep(0.05)
            yield proc, tree
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=3)
    deadline = time.monotonic() + 3
    while any(p.exists() for p in tree) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not any(p.exists() for p in tree), tree


def measure():
    samples = []
    for _ in range(5):
        start = time.monotonic()
        command("true")
        samples.append((time.monotonic() - start) * 1000)
    print("Five full launches of true (ms)", *(round(t) for t in samples))

    with quiet_box() as (_, tree):
        pss = rss = 0
        for node in tree:
            lines = (node / "smaps_rollup").read_text().splitlines()
            values = {line.split()[0]: int(line.split()[1]) for line in lines
                      if line.startswith(("Pss:", "Rss:"))}
            pss += values["Pss:"]
            rss += values["Rss:"]
            print((node / "comm").read_text().strip(), values)
        print(f"Live tree incl. sleep: {pss} KiB PSS, {rss} KiB summed RSS")
    print("All processes gone after terminating launcher")


def disconnect():
    with quiet_box() as (proc, _):
        proc.stdout.close()
        proc.stderr.close()
        assert proc.wait(timeout=3) == 141

    args = ["sh", "-c", "printf still-running >&2; exit 23"]
    with subprocess.Popen([launcher, work, "--", *args], env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        proc.stdout.close()
        assert proc.wait(timeout=5) == 23
        assert proc.stderr.read() == b"still-running"
    print("Quiet disconnect ended the process tree, single-stream close preserved stderr")


with tempfile.TemporaryDirectory(prefix="blush box, ") as directory:
    root = Path(directory)
    launcher = Path(sys.argv[1]).resolve(strict=True)
    env = dict(os.environ, HOME=directory, BLUSH_AS="host", BLUSH_HOME=str(root / "state"),
               HOST_ONLY="host", SSH_AUTH_SOCK=str(root / "agent.sock"))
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
    measure()
    disconnect()

    sentinel = root / "host-only"
    sentinel.write_text("host private data")
    (work / "outside").symlink_to(sentinel)
    (work / "sibling").symlink_to("../source/main.c")
    os.link(sentinel, work / "alias")
    assert b"hard link" in command("touch", "ran", code=125).stderr
    (work / "alias").unlink()
    os.mkfifo(work / "alias")
    assert b"special file" in command("touch", "ran", code=125).stderr
    (work / "alias").unlink()
    alternates = work / ".git/objects/info/alternates"
    alternates.write_text(str(source / ".git/objects") + "\n")
    assert b"independent" in command("touch", "ran", code=125).stderr
    alternates.unlink()
    assert not (work / "ran").exists()

    namespaces = ["user", "pid", "mnt", "uts", "ipc", "cgroup", "net"]
    host = [os.readlink(f"/proc/self/ns/{name}") for name in namespaces]
    with sentinel.open() as leaked:
        for offline in (False, True):
            command("python3", "-c", """
import os, sys
from pathlib import Path
assert os.getpid() == 2 and os.getuid() != 0
assert sorted(p.name for p in Path("/proc").iterdir() if p.name.isdigit()) == ["1", "2"]
assert Path.cwd() == Path("/work") and Path.home() == Path("/home/cell")
assert not any(Path(p).exists() for p in [*sys.argv[1:3], "outside", "sibling"])
assert not os.access("/nix/store", os.W_OK)
assert all(not os.access(p, os.W_OK) for p in Path("/nix/store").iterdir())
for pid in ("1", "self"):
    assert b"HOST_ONLY=" not in Path(f"/proc/{pid}/environ").read_bytes()
    assert all(os.readlink(fd) != sys.argv[1] for fd in Path(f"/proc/{pid}/fd").iterdir()
               if fd.exists())
assert not {"HOST_ONLY", "BLUSH_HOME", "BLUSH_AS", "SSH_AUTH_SOCK"}.intersection(os.environ)
assert not sys.stdin.buffer.read()
for host in sys.argv[4:]:
    name = host.split(":")[0]
    shared = name == "net" and sys.argv[3] == "False"
    assert (os.readlink("/proc/self/ns/" + name) == host) == shared
""", sentinel, launcher, str(offline), *host, offline=offline, fds=(leaked.fileno(),))
    with (root / "out").open("wb") as output:
        subprocess.run([launcher, work, "--", "sh", "-ec",
                        "test -p /proc/self/fd/1 && test -p /proc/self/fd/2"],
                       env=env, stdout=output, stderr=output, check=True, timeout=15)
    print("Namespaced processes, files, environment, stdin and descriptor checks passed")

    result = command("blush", "bash", "-ec", r"""
        [[ -z $(git remote) ]]
        gcc main.c -o demo
        ./demo
        git status --porcelain | grep -q '?? demo'
        touch "$HOME/temporary" /tmp/temporary
        printf '%s\0' "$@"
    """, "check", "", " a\nb ", "$(exit 1)", b"\xff", offline=True)
    assert result.stdout == b"\0 a\nb \0$(exit 1)\0\xff\0" and not result.stderr, result
    assert (work / "demo").is_file() and not (source / "demo").exists()
    command("bash", "-ec", '[[ ! -e $HOME/temporary && ! -e /tmp/temporary ]]; ./demo; touch built')
    assert (work / "built").exists() and sentinel.read_text() == "host private data"
    print("GCC build, Git, literal argv, fresh home and tmp, persistent writes passed")

    result = command("python3", "-c", """
import sys
sys.stdout.buffer.write(bytes(range(256)) * 16384)
sys.stderr.buffer.write(bytes(reversed(range(256))) * 16384)
sys.exit(37)
""", code=37)
    assert result.stdout == bytes(range(256)) * 16384
    assert result.stderr == bytes(reversed(range(256))) * 16384
    assert b"missing-program" in command("./missing-program", code=127).stderr
    command("sh", "-c", "kill -TERM $$", code=143)
    command("sh", "-c", "sleep 30 &")
    print("4 MiB per stream, status, signal and background cleanup passed")

    public = root / "fixture"
    public.mkdir()
    (public / "hello").write_bytes(b"hello from the host")
    with HTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=public)) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            curl = ["curl", "-4", "--max-time", "3", "-fsS", f"http://127.0.0.1:{server.server_port}/hello"]
            assert command(*curl).stdout == b"hello from the host"
            command(*curl, offline=True, code=7)
        finally:
            server.shutdown()
            thread.join()
    print("Default IPv4 reaches host HTTP fixture, offline cannot")
