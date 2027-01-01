"""Inspect a home without bootstrapping, sweeping or recovering the store."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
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


def call(*args, readonly=False, plain=False, **overrides):
    if readonly:
        before = snapshot()
    flags = [] if plain else ["--json"]
    p = subprocess.run([binary, *flags, *args], cwd=root, env=env | overrides,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
    if readonly:
        assert snapshot() == before, p
        output = p.stdout + p.stderr
        assert b"secret" not in output and os.fsencode(root) not in output, p
        if p.returncode:
            assert p.returncode == 1 and not p.stdout, p
            return json.loads(p.stderr)["error"]
    assert p.returncode == 0 and not p.stderr, p
    return p.stdout if plain or (readonly and not p.stdout) else json.loads(p.stdout)


def preview():
    result = call("home", "--storage", readonly=True)
    assert result == call("--native", "-c", "home --storage", readonly=True), result
    return result


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "missing" / "secret-home"
    env = dict(PATH=os.environ["PATH"], HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="secret-reader")
    db = home / "mail-v1"
    outer = home / ".mail-v1.lock"
    empty = dict(initialized=False, capacity=64, used=0, payload_bytes=0, would_evict=None, slots=[])
    assert preview() == empty
    assert call("--native", "-c", "home --storage || true", readonly=True) == empty
    # Static mode errors in a later branch must precede any delivery.
    for probe in ("--scope", "--expect s1." + "0" * 32, "--storage"):
        line = f"send peer ticket 7 && home {probe}"
        assert call("--timeout-ms", "1000", "--native", "-c", line, readonly=True) == "job_options_only"
    guarded = ("--native", "-c", "home --expect $1 && ack note")
    assert call("home", "--scope", readonly=True) == "scope_unavailable"
    assert call("--native", "-c", "b home --scope", readonly=True) == "scope_unavailable"
    # A nested CLI at the start of a chain must decide whether to initialize.
    assert call("--native", "-c", 'b --native -c "home --scope" && home --scope',
                plain=True, readonly=True) == "scope_unavailable"
    assert call("--native", "-c", 'b --native -c "home --expect s1.' + "0" * 32 + '" && ack note',
                plain=True, readonly=True) == "scope_unavailable"
    assert call(*guarded, "s1." + "0" * 32, readonly=True) == "scope_unavailable"
    home.mkdir(parents=True, mode=0o700)
    assert preview() == empty
    token = call("home", "--scope", readonly=True)["scope"]
    assert re.fullmatch(r"s1\.[0-9a-f]{32}", token)
    assert call("--native", "-c", "b home --scope", readonly=True, plain=True) == f"{token}\n".encode()
    assert call("home", "--expect", token, readonly=True) == b""
    # An unrelated home override disables inherited cell routing.
    assert call("home", "--expect", token, readonly=True, plain=True,
                BLUSH_CELL="stale", BLUSH_TEAM_HOME=root) == b""
    assert call("home", "--expect", readonly=True) == "usage"
    assert call(*guarded, "secret-invalid", readonly=True) == "invalid_scope"
    assert call("home", "--expect", token, readonly=True, BLUSH_AS="secret-Reader") == "scope_mismatch"
    home.chmod(0o755)
    assert preview() == "private_home_required"
    assert call("home", "--scope", readonly=True) == "private_home_required"
    assert call("home", "--expect", token, readonly=True) == "private_home_required"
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
    assert call("home", "--scope", readonly=True) == {"scope": token}
    assert call("home")["pending"] == ["note"]
    assert wal.read_bytes() == intact and preview() == saved

    # Same recipient and ID in two live homes. Only the intended ack may commit.
    other = root / "secret-other"
    call("send", "secret-reader", "note", "false", BLUSH_HOME=other)
    assert call(*guarded, token, readonly=True, BLUSH_HOME=other) == "scope_mismatch"
    assert call(*guarded, token) == dict(id="note", duplicate=False)
    assert not call("read", "note")["pending"]
    assert call("read", "note", BLUSH_HOME=other)["pending"]

print("Read-only home checks, storage previews and recovery passed.")
