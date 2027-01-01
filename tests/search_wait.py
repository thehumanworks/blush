"""Observe a task marker without consuming its stream or changing its lifetime."""
from contextlib import ExitStack
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)
prefix, tail = 8 << 20, 65536
service = r"""
import os
with open("gate", "rb", buffering=0) as gate:
    os.write(2, b"READY")
    os.write(1, b"\x00\xff" + b"x" * (65534 - 2) + b"RE")
    while command := gate.read(1):
        if command == b"a":
            os.write(1, b"ADY\n")
        elif command == b".":
            os.write(1, b".")
"""
noisy = r"""
import sys
with open("gate", "rb", buffering=0) as gate:
    sys.stdout.buffer.write(b"x" * ((8 << 20) - 3) + b"REA" + b" hidden ")
    sys.stdout.buffer.write(b"DY" + b"x" * (65536 - 7) + b"ALIVE")
    sys.stdout.flush()
    gate.read(1)
"""


def start(*words):
    return subprocess.Popen([binary, "--json", *map(str, words)], cwd=root, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def call(*words, code=0):
    return finish(start(*words), code)


def watch(text, target="task:dev:out", ms=10000):
    return registered(start("search", "--wait", ms, text, target), home, watches=2)


def search(text, target="task:dev:out", ms=10000, code=0):
    return call("search", "--wait", ms, text, target, code=code)


def hit(page, ref, start, length):
    assert page["state"] == "matched" and page["ref"] == ref, page
    assert (page["offset"], page["end"]) == (start, start + length), page


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="dev")
    os.mkfifo(root / "gate")
    with os.fdopen(os.open(root / "gate", os.O_RDWR), "wb", buffering=0) as gate:
        launch = ("--timeout-ms", 30000, "task", "dev", "--", sys.executable, "-c", service)
        job = call(*launch)["id"]
        out = f"%{job}.out"
        assert call("output", "--wait", 5000, job, "out", 65535)["next"] == 65536
        hit(search("READY", "task:dev:err"), f"%{job}.err", 0, 5)
        early = search("READY", ms=0, code=124)
        assert early["state"] == "timeout" and early["coverage"] == "live"
        assert early["phase"] == "Running" and early["code"] is None

        with watch("READY") as interrupted:
            interrupted.send_signal(signal.SIGINT)
            assert interrupted.wait(timeout=3) in (-signal.SIGINT, 130)
        assert call("task", "dev")["phase"] == "Running"
        moved = watch("READY")
        run_dir = home / f"run-{job}"
        run_dir.rename(home / "moved")
        try:
            assert finish(moved, code=1)["error"] == "watch_unavailable"
        finally:
            (home / "moved").rename(run_dir)
        active = watch("READY")
        gate.write(b"a")
        ready = finish(active)
        hit(ready, out, 65534, 5)
        assert ready["phase"] == "Running" and ready["code"] is None
        hit(search("READY", out, ms=0), out, 65534, 5)
        hit(search("x" * 1019 + "READY", out), out, 65534 - 1019, 1024)
        hit(call("--native", "-c", "search --wait 1000 READY task:dev:out"), out, 65534, 5)

        # The task lookup and all wakeups share a single deadline.
        with (home / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert search("READY", ms=80, code=1)["error"] == "store_busy"
        began = time.monotonic()
        busy = watch("not here", ms=350)
        while busy.poll() is None and time.monotonic() - began < 2:
            gate.write(b".")
            time.sleep(.015)
        assert busy.poll() is not None and time.monotonic() - began >= .30
        assert finish(busy, 124)["state"] == "timeout"

        # A stopped service still has evidence. A keyed replay returns it.
        pending = watch("not here")
        call("task", "dev", "cancel")
        stopped = finish(pending, 1)
        assert stopped["state"] == "absent" and stopped["coverage"] == "eof"
        assert stopped["phase"] == "Cancelled" and stopped["code"] == 130
        assert call("task", "dev", "wait", code=130)["phase"] == "Cancelled"
        replay = call(*launch)
        assert replay["duplicate"] and replay["id"] == job
        past = search("READY")
        hit(past, out, 65534, 5)
        assert past["phase"] == "Cancelled" and past["reason"] == "cancelled"

    # A writer that outlives the direct process still owns inherited pipes.
    late = """
import os, time
if os.fork():
    os._exit(7)
time.sleep(.25)
os.write(2, b'late marker')
"""
    job = call("--timeout-ms", 5000, "task", "late", "--", sys.executable, "-c", late)["id"]
    hit(search("marker", "task:late:err"), f"%{job}.err", 5, 6)
    ended = search("missing", "task:late:err", code=1)
    assert ended["state"] == "absent" and ended["phase"] == "Done" and ended["code"] == 7
    assert search("late", "task:late:err")["code"] == 7
    error_file = home / f"run-{job}/err"
    with error_file.open("ab") as log:
        log.write(b"garbage")
    assert search("missing", "task:late:err", code=125)["coverage"] == "unknown"
    error_file.unlink()
    expired = search("late", "task:late:err", code=125)
    assert expired["state"] == "inconclusive" and expired["coverage"] == "expired"

    with os.fdopen(os.open(root / "gate", os.O_RDWR), "wb", buffering=0) as gate:
        job = call("--timeout-ms", 30000, "task", "noise", "--", sys.executable, "-c", noisy)["id"]
        out = f"%{job}.out"
        assert call("output", "--wait", 5000, job, "out", prefix - 1)["next"] == prefix
        capped = search("ALIVE", out, code=125)
        assert capped["state"] == "inconclusive" and capped["coverage"] == "capped"
        assert capped["retained"] == prefix and capped["total"] is None
        gate.write(b"!")
        call("task", "noise", "wait")
    for word in ("READY", "hidden"):
        missing = search(word, out, code=125)
        assert missing["state"] == "inconclusive" and missing["coverage"] == "gap"
        assert missing["tail_offset"] == prefix + 8 and missing["offset"] is None
    suffix = search("ALIVE", out)
    hit(suffix, out, prefix + 8 + tail - 5, 5)
    assert suffix["coverage"] == "gap"

    job = call("--native", "-c", "printf hello > file")["id"]
    assert search("hello", f"%{job}.out", code=125)["coverage"] == "redirected"
    assert search("hello", "task:missing:out", code=1)["error"] == "request_not_found"

    # A queued task can time out before its program ever starts.
    with ExitStack() as slots:
        for n in range(4):
            slot = slots.enter_context((home / f".slot-{n}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX)
        job = call("task", "queued", "--", "printf", "ready")["id"]
        queued = search("ready", "task:queued:out", ms=180, code=124)
        assert queued["state"] == "timeout" and queued["phase"] == "Queued"
        call("cancel", job)
        assert search("ready", "task:queued:out", code=125)["coverage"] == "unavailable"

print("Literal waits, deadlines, interruption, late writers, cancellation, replay and capture gaps passed.")
