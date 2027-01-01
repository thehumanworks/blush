"""A sleeping reader never owns the store, consumes stdin or acknowledges mail."""
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)


def start(*args, who="lin", stdin=subprocess.DEVNULL):
    return subprocess.Popen([binary, "--json", *map(str, args)], cwd=root, stdin=stdin,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS=who))


def call(*args, code=0, who="lin"):
    return finish(start(*args, who=who), code)


def listen(cursor, ms=4000, **options):
    return registered(start("home", "--wait", cursor, ms, **options), home)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "home"
    assert call("complete", "home --w")["items"][0]["value"] == "--wait"
    assert call("complete", "home --wait 0 ")["expected"] == "timeout_ms"
    assert call("complete", "home --wait 0 1 ")["expected"] == "end of command"
    assert call("parse", "home --wait 0", code=1)["diagnostic"]["incomplete"]
    script = root / "test.blush"
    for args in ["", "0", "0 -1", f"{2**64} 0", f"0 {2**64}", "0 0 extra"]:
        script.write_text(f"touch ran\nhome --wait {args}\n")
        assert call("script", script, code=1)["error"] in ("usage", "invalid_number")
        assert not (root / "ran").exists()
    assert call("--private", "home", "--wait", 0, 0, code=1)["error"] == "private_job_only"
    assert not home.exists()

    script.write_text("home --wait 0 0\n")
    empty = dict(events=[], next=0, more=False, oldest=0, latest=0, state="timeout")
    assert call("script", script) == call("--native", "-c", "home --wait 0 0") == empty
    assert call("home", "--wait", 1, 10000)["state"] == "future"

    with tempfile.TemporaryFile() as stream:
        stream.write(b"input for another command")
        stream.seek(0)
        a, b = listen(0, stdin=stream), listen(0, 2**64 - 1)
        call("send", "other", "secret", "null", who="peer")
        call("send", "lin", "request", "null", who="peer")
        page = finish(a)
        assert finish(b) == page == call("home", "--since", 0) == call("home", "--wait", 0, 0)
        assert [e["message"] for e in page["events"]] == ["request"] and page["next"] == 2
        assert stream.tell() == 0
    assert call("read", "request")["pending"] and call("jobs") == []

    # Change directory entries on every iteration so both inotify and
    # Darwin's directory vnode see repeated unrelated work.
    call("send", "other", "hidden", "null", who="peer")
    reader = listen(2, 250)
    stop = time.monotonic() + 2
    # Continue to wake the watcher without taking the lock at the deadline.
    # A real writer may hold the lock then and legitimately cause store_busy.
    while reader.poll() is None and time.monotonic() < stop:
        hint = home / "mail-v1" / "wake"
        hint.write_bytes(b"hint")
        hint.unlink()
        time.sleep(.02)
    assert reader.poll() is not None
    timeout = finish(reader)
    assert timeout["state"] == "timeout" and not timeout["events"] and timeout["next"] > 2

    # No writes are needed for a busy store to respect the caller's deadline.
    with (home / ".mail-v1.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert call("home", "--wait", 0, 100, code=1)["error"] == "store_busy"

    # A second shell can observe cancellation of an already running job.
    job = call("start", "--", "sleep", "8")["id"]
    try:
        cursor = timeout["next"]
        while True:
            page = call("home", "--wait", cursor, 3000)
            assert page["events"]
            cursor = page["next"]
            if any(e["job"] == job and e["kind"] == "running" for e in page["events"]):
                break
        reader = listen(cursor)
    finally:
        call("cancel", job)
    events = finish(reader)["events"]
    assert events[0]["job"] == job and events[0]["kind"] in ("cancelling", "cancelled")
    assert call("wait", job, code=130)["phase"] == "Cancelled"

    # Original bookmark, not the last invisible event, determines expiry.
    home = root / "rollover"

    def hidden_batch(first, count):
        script.write_text("".join(f"send other hidden-{n} null\n" for n in range(first, first + count)))
        with start("script", script, who="peer") as fill:
            try:
                out, err = fill.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                fill.kill()
                raise
            assert fill.returncode == 0 and len(out.splitlines()) == count, err

    # Populate the prefix outside the wait deadline. Leave the last 16
    # hidden writes and the first visible write for the registered reader.
    hidden_batch(0, 120)
    hidden_batch(120, 120)
    # Require a wakeup. A deadline rescan could otherwise mask a missed
    # notification. finish() bounds the response to six seconds.
    with listen(0, 2**64 - 1) as reader:
        try:
            hidden_batch(240, 16)
            full = dict(events=[], next=256, more=False, oldest=1, latest=256, state="ok")
            assert call("home", "--since", 0) == full
            assert reader.poll() is None
            call("send", "lin", "visible", "null", who="peer")
            expired = dict(events=[], next=257, more=False, oldest=2, latest=257, state="expired")
            assert finish(reader) == call("home", "--since", 0) == expired
        finally:
            if reader.poll() is None:
                reader.kill()

    for busy in [False, True]:
        home = root / f"lost-{busy}"
        call("send", "lin", "request", "null", who="peer")
        reader = listen(1)
        store = home / "mail-v1"
        with (home / ".mail-v1.lock").open("rb") as lock:
            if busy:
                fcntl.flock(lock, fcntl.LOCK_EX)
                (store / "wake").write_bytes(b"wake the reader")
                time.sleep(.06)
            store.rename(home / "moved")
        assert finish(reader, code=1)["error"] == "watch_unavailable"
        assert not store.exists()

    # Renaming a parent need not generate a watch event on its child. A new
    # home with the same sequence number cannot reuse a skipped hidden prefix.
    home = root / "replaced"
    call("send", "other", "hidden", "null", who="peer")
    reader = listen(0, 500)
    home.rename(root / "original")
    call("send", "lin", "visible", "null", who="peer")
    assert finish(reader, code=1)["error"] == "watch_unavailable"
    assert call("home", "--since", 0)["events"][0]["message"] == "visible"

print("Independent waits, stdin, hidden mail, deadlines, lock pressure and lost watches passed.")
