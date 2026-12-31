"""Preview retained captures without bootstrapping, sweeping or recovering the store."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def snapshot():
    # Include directories to catch transient creations. Reads may advance atime.
    tree = {}
    for path in [root, *root.rglob("*")]:
        s = path.lstat()
        digest = hashlib.sha256(path.read_bytes()).digest() if path.is_file() else None
        tree[path] = s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns, digest
    return tree


def call(*args, readonly=False):
    if readonly:
        before = snapshot()
    p = subprocess.run([binary, "--json", *args], cwd=root, env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
    if readonly:
        assert snapshot() == before, p
        output = p.stdout + p.stderr
        assert b"secret" not in output and os.fsencode(root) not in output, p
        if p.returncode:
            assert p.returncode == 1 and not p.stdout, p
            return json.loads(p.stderr)["error"]
    assert p.returncode == 0 and not p.stderr, p
    return json.loads(p.stdout)


def preview():
    result = call("home", "--storage", readonly=True)
    assert result == call("-c", "home --storage", readonly=True), result
    return result


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "missing" / "secret-home"
    env = dict(PATH=os.environ["PATH"], HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="secret-reader")
    db = home / "mail-v1"
    outer = home / ".mail-v1.lock"
    empty = dict(initialized=False, capacity=64, used=0, payload_bytes=0, would_evict=None, slots=[])
    assert preview() == empty
    assert call("-c", "home --storage || true", readonly=True) == empty
    home.mkdir(parents=True, mode=0o700)
    assert preview() == empty
    home.chmod(0o755)
    assert preview() == "private_home_required"
    home.chmod(0o700)
    outer.touch()
    db.mkdir()
    assert preview() == empty

    call("send", "secret-reader", "note", '"secret body"')
    assert preview() == dict(empty, initialized=True)
    job = call("--id", "secret-request", "run", "--", "printf", "secret output")
    saved = preview()
    slot, = saved["slots"]
    assert saved == dict(empty, initialized=True, used=1, payload_bytes=13, slots=[slot]), saved
    assert slot["id"] == job["id"] and slot["live"] is False and slot["input"] is False
    assert slot["out"] == dict(state="eof", prefix_bytes=13, tail_bytes=None)

    wal, = db.glob("wal-*.log")
    for lock in [outer, db / "LOCK"]:
        with lock.open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert preview() == "storage_busy"
    for path in [outer, db / "LOCK", db / "CURRENT", wal, db]:
        moved = path.rename(root / "aside")
        assert preview() == "storage_unavailable", path
        moved.rename(path)
    temporary = db / "CURRENT.tmp"
    temporary.write_bytes(b"secret leftover")
    assert preview() in (saved, "storage_unavailable")
    temporary.unlink()

    mode = wal.stat().st_mode
    wal.chmod(0o400)
    assert preview() == saved
    wal.chmod(mode)
    # Leave an actual partial record. Only an ordinary open may repair it.
    intact = wal.read_bytes()
    call("send", "secret-reader", "torn", '"secret interrupted"')
    os.truncate(wal, wal.stat().st_size - 1)
    assert preview() == "storage_unavailable"
    assert call("home")["pending"] == ["note"]
    assert wal.read_bytes() == intact and preview() == saved

print("Read-only storage previews and recovery passed.")
