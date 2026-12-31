"""Follow a running build from independent byte offsets without consuming output."""
import base64
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)
producer = r"""
import os, sys
chunks = {b"a": (1, b"\x00A\xff"), b"b": (2, b"warning\n"), b"c": (1, b"done\n"), b".": (2, b".")}
with open("gate", "rb", buffering=0) as gate:
    os.write(2, b"building\n")
    while command := gate.read(1):
        os.write(*chunks[command])
sys.exit(17)
"""


def start(*args, stdin=subprocess.DEVNULL):
    return subprocess.Popen([binary, "--json", *map(str, args)], cwd=root, env=env,
                            stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def call(*args, code=0):
    return finish(start(*args), code)


def raw(*args):
    child = subprocess.run([binary, *map(str, args)], cwd=root, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=4, check=True)
    assert not child.stderr, child.stderr
    return child.stdout


def listen(*args, stdin=subprocess.DEVNULL):
    return registered(start(*args, stdin=stdin), home, watches=2)


def data(page):
    chunk = base64.b64decode(page["base64"], validate=True)
    assert page["next"] == page["offset"] + len(chunk)
    return chunk


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="builder")
    script = root / "follow.blush"
    for args in ["", "0", "-1 1", f"{2**64} 1", "0 x", "0 1 bad", "0 1 out tail",
                 "0 1 err -1", "0 1 out 0 0", "0 1 err 0 65537", "0 1 out 0 1 extra"]:
        line = f"output --wait {args}"
        script.write_text(f"touch ran\n{line}\n")
        problem = call("parse", line, code=1)["diagnostic"]["error"]
        assert call("script", script, code=1)["error"] == problem
        assert not (root / "ran").exists() and not home.exists()

    os.mkfifo(root / "gate")
    with os.fdopen(os.open(root / "gate", os.O_RDWR), "wb", buffering=0) as gate:
        job = call("--timeout-ms", 30000, "start", "--", sys.executable, "-c", producer)["id"]
        wait = ("output", "--wait", 15000, job)
        ready = call(*wait, "err")
        assert ready["state"] == "live" and data(ready) == b"building\n"
        assert call(*wait, "out", "tail", code=1)["error"] == "invalid_number"
        warning = listen(*wait, "err", ready["next"])
        with tempfile.TemporaryFile() as stream:
            stream.write(b"for the next command")
            stream.seek(0)
            first = listen(*wait, stdin=stream)
            peer = listen("-c", f"output --wait 15000 %{job}")
            gate.write(b"a")
            page = finish(first)
            assert page == finish(peer) == call("output", job) == call(*wait)
            assert page["state"] == "live" and data(page) == b"\x00A\xff"
            assert raw(*wait) == data(page)
            assert stream.tell() == 0 and warning.poll() is None

        script.write_text("output --wait 15000 $1 out $2 2\n")
        reader = listen("script", script, job, page["next"])
        ahead = listen(*wait, "out", page["next"] + 1)
        gate.write(b"b")
        warning = finish(warning)
        assert data(warning) == b"warning\n" and reader.poll() is None
        gate.write(b"c")
        part = finish(reader)
        assert part["state"] == "more" and data(part) == b"do"
        assert data(finish(ahead)) == b"one\n"
        last = call(*wait, "out", part["next"])
        assert data(last) == b"ne\n" and last["state"] == "live"

        # Repeated stderr writes must neither satisfy nor extend a stdout wait.
        offset = last["next"]
        empty = call("output", job, "out", offset)
        assert empty["state"] == "live" and empty["next"] == offset and not data(empty)
        timeout = dict(empty, state="timeout")
        assert raw("output", "--wait", 50, job, "out", offset) == b""
        assert call("output", "--wait", 0, job, "out", offset) == timeout
        progress = listen(*wait, "err", warning["next"], 1)
        began = time.monotonic()
        quiet = listen("output", "--wait", 300, job, "out", offset)
        while quiet.poll() is None and time.monotonic() - began < 2:
            gate.write(b".")
            time.sleep(.02)
        assert quiet.poll() is not None and time.monotonic() - began >= .25
        assert finish(quiet) == timeout and data(finish(progress)) == b"."
        with (home / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert call("output", "--wait", 100, job, "out", offset, code=1)["error"] == "store_busy"
            assert call("complete", "--local", "output --w")["items"][0]["value"] == "--wait"

        # A watch on just the job would miss a lost store and recreate it.
        moved = home / "moved"
        for path in [home / "mail-v1", home / f"run-{job}"]:
            reader = listen(*wait, "out", offset)
            path.rename(moved)
            try:
                assert finish(reader, code=1)["error"] == "watch_unavailable"
                assert not path.exists()
            finally:
                moved.rename(path)
        # During a contended retry both watched directories still exist,
        # but can no longer be opened in their original roles.
        store, log = home / "mail-v1", home / f"run-{job}"

        def swap():
            store.rename(moved)
            log.rename(store)
            moved.rename(log)

        reader = listen(*wait, "out", offset)
        with (home / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (store / "wake").write_bytes(b"hint")
            time.sleep(.06)
            swap()
        try:
            assert finish(reader, code=1)["error"] == "watch_unavailable"
            assert not (store / "CURRENT").exists()
        finally:
            swap()

        eof = listen(*wait, "out", offset)
        assert call("inspect", job)["phase"] == "Running"

    # Closing the gate releases the producer without another byte on stdout.
    final = finish(eof)
    assert final == call(*wait, "out", offset) == call("output", job, "out", offset)
    assert final["state"] == "eof" and final["total"] == offset and not data(final)
    assert call("wait", job, code=17)["outcome"]["code"] == 17
    events = call("home", "--since", 0)["events"]
    assert [event["kind"] for event in events] == ["queued", "running", "done"]
    assert all(event["job"] == job for event in events)

print("Independent output waits, live bytes, quiet deadlines, lock contention and EOF passed.")
