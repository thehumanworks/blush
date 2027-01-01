"""Join jobs independently through wait, wait --any and foreground retries."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)
worker = """
import fcntl, sys
with open(sys.argv[1], "a+b", buffering=0) as gate:
    gate.write(b"x")
    fcntl.flock(gate, fcntl.LOCK_SH)
    print(42)
    sys.exit(int(sys.argv[2]))
"""


def start(*args, who="lin", stdin=subprocess.DEVNULL, preexec_fn=None):
    return subprocess.Popen([binary, "--json", *map(str, args)], cwd=root, stdin=stdin,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, preexec_fn=preexec_fn,
                            env=dict(os.environ, HOME=str(root), BLUSH_HOME=str(home), BLUSH_AS=who))


def call(*args, code=0, **options):
    return finish(start(*args, **options), code)


@contextmanager
def held(name, code, who):
    # Closing a gate also releases a worker that hasn't reached flock yet.
    with (root / name).open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        job = call("--timeout-ms", 30000, "start", "--", sys.executable, "-c", worker, name, code, who=who)["id"]
        try:
            # A zero-budget observation must not race the reservation write.
            deadline = time.monotonic() + 5
            while call("inspect", job)["phase"] != "Running":
                assert time.monotonic() < deadline
                time.sleep(.01)
            yield job, gate.close
        finally:
            gate.close()
            call("wait", job, code=code)


@contextmanager
def watching(*args, **options):
    with start(*args, **options) as reader:
        try:
            yield registered(reader, home)
        finally:
            reader.kill()


def listen(ms, *jobs, **options):
    return watching("wait", "--any", ms, *jobs, **options)


def problem(reader, error):
    with reader:
        try:
            out, err = reader.communicate(timeout=6)
        except subprocess.TimeoutExpired:
            reader.kill()
            raise
    assert reader.returncode == 1 and not out and json.loads(err)["error"] == error, (reader.args, out, err)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    launches = root / "launches"
    request = ("--id", "busy", "--timeout-ms", 30000, "run", "--", sys.executable, "-c", worker, launches, 23)
    with launches.open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        original = start(*request)
        try:
            # Each launch appends one byte before blocking on the gate.
            deadline = time.monotonic() + 5
            while not launches.stat().st_size:
                assert original.poll() is None and time.monotonic() < deadline
                time.sleep(.01)
            live = call("inspect", "--id", "busy")
            assert live["phase"] == "Running"
            # Two independent agents can observe the same delivery. A
            # notification from another mailbox cannot select a winner.
            with watching("await", 10000, "mail", "task:busy") as inbox, \
                    watching("await", 10000, "mail:rescue") as specific:
                call("send", "@other", "unrelated", "null", who="helper")
                call("send", "@lin", "rescue", '"private body"', who="helper")
                mail = dict(state="ready", source="mail", message="rescue", pending=True,
                            job=None, phase=None, code=None, next=[])
                assert finish(inbox) == dict(mail, next=["task:busy"])
                assert finish(specific) == dict(mail, source="mail:rescue")
            assert call("await", 0) == mail and call("read", "rescue")["pending"]
            problem(start("await", 0, "mail", "task:absent"), "request_not_found")
            problem(start("await", 0, "mail", "job:999"), "job_not_found")
            problem(start("await", 0, *(["mail"] * 21)), "await_usage")
            assert call("await", 0, *(["mail"] * 20)) == dict(mail, next=["mail"] * 19)
            call("ack", "rescue")
            assert call("await", 20, "mail", "mail:unrelated", code=124)["state"] == "timeout"
            assert call("await", 0, "mail:rescue") == dict(mail, source="mail:rescue", pending=False)
            with watching(*request) as retry, watching("wait", live["id"]) as reader, \
                    watching("await", 10000, "mail", "task:busy") as agent:
                assert retry.poll() is None and reader.poll() is None
                gate.close()
                repeated = finish(retry, code=23)
                waited = finish(reader, code=23)
                wake = finish(agent)
                assert wake == dict(state="ready", source="task:busy", job=live["id"], phase="Done",
                                    code=23, message=None, pending=None, next=["mail"])
                numbered = "job:" + str(live["id"])
                assert call("await", 0, numbered, "mail:rescue") == dict(wake, source=numbered, next=["mail:rescue"])
                assert call("await", 0, "mail:rescue", numbered)["message"] == "rescue"
        finally:
            gate.close()
            first = finish(original, code=23)
    assert first["phase"] == "Done" and first["outcome"]["code"] == 23
    assert waited == first and not first["duplicate"]
    assert repeated == dict(first, duplicate=True)
    assert launches.read_bytes() == b"x"


if sys.platform == "linux":
    def limit_reader():
        # stdio, the store lock, KV lock and WAL leave one slot for the
        # lease probe. Giving that slot to inotify breaks the next check.
        resource.setrlimit(resource.RLIMIT_NOFILE, (7, 7))

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        home = root / "state"
        done = call("run", "--", "printf", "done")["id"]
        with held("limited", 0, "lin") as (job, complete):
            # A terminal capture is ready even when there are no spare
            # descriptors to watch a live sibling.
            result = call("await", 3000, f"job:{done}:out:0", f"job:{job}:err:0", preexec_fn=limit_reader)
            assert result["job"] == done and result["output"]["state"] == "eof"
            with start("wait", job, preexec_fn=limit_reader) as limited:
                problem(start("wait", "--any", 3000, job, preexec_fn=limit_reader), "watch_unavailable")
                # Keep the gate shut through repeated reads. Releasing it
                # before the first check would exercise only the fast path.
                io = Path(f"/proc/{limited.pid}/io")
                deadline = time.monotonic() + 3
                for _ in range(3):
                    before = io.read_bytes()
                    while io.read_bytes() == before:
                        assert limited.poll() is None and time.monotonic() < deadline
                        time.sleep(.01)
                complete()
                assert finish(limited) == call("inspect", job)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    with held("slow", 0, "lin") as (slow, release), held("fast", 124, "peer") as (fast, complete):
        jobs = slow, f"%{fast}"
        problem(start("wait", "--any", 0, *jobs), "wait_timeout")
        (root / "check.blush").write_text("wait --any 0 $1 $2 && touch advanced\n")
        timeout = call("--script-errors", "script", "check.blush", *jobs, code=1)
        assert timeout == dict(error="wait_timeout", line=1, branch=1, code=1, job=None, stage=None, hint=None)
        assert not (root / "advanced").exists()
        retry = ("--native", "-c", "wait --any 0 $1 || cd .", slow)
        assert call(*retry)["error"] == "wait_timeout"
        store = home / "mail-v1"
        with (home / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            problem(start("wait", "--any", 100, *jobs), "store_busy")
            assert call(*retry)["error"] == "store_busy"

        # Wake both inotify and kqueue without competing for the lock at
        # expiry. Two separate job budgets would take at least 1200 ms.
        began = time.monotonic()
        with listen(600, *jobs) as reader:
            hint = store / "wake"
            while reader.poll() is None and time.monotonic() - began < 1.1:
                hint.write_bytes(b"hint")
                hint.unlink()
                time.sleep(.02)
            assert reader.poll() is not None and time.monotonic() - began >= .55
            problem(reader, "wait_timeout")

        with listen(15000, *jobs) as reader, watching("wait", slow) as single:
            moved = store.rename(home / "moved")
            try:
                problem(reader, "watch_unavailable")
                problem(single, "watch_unavailable")
                assert not store.exists()
            finally:
                moved.rename(store)

        with tempfile.TemporaryFile(dir=root) as stream:
            stream.write(b"for the next command")
            stream.seek(0)
            with listen(15000, *jobs, stdin=stream) as first, listen(15000, fast, slow, who="peer") as second:
                call("send", "lin", "request", "null", who="peer")
                call("run", "--", "true")
                call("run", "--", "true", who="other")
                assert first.poll() is None and second.poll() is None
                complete()
                failed = finish(first, code=124)
                assert failed == finish(second, code=124) == call("wait", fast, code=124)
                assert failed["outcome"]["reason"] == "finished" and stream.tell() == 0
        assert call("read", "request")["pending"]
        assert call("inspect", slow)["phase"] == "Running"
        assert call("wait", "--any", 0, *jobs, code=124) == failed

        # Both terminal now. Neither completion order nor job number breaks ties.
        release()
        done = call("wait", slow)
        events = call("home", "--since", 0)
        assert call("wait", "--any", 0, *jobs) == done
        assert call("wait", "--any", 0, fast, slow, code=124) == failed
        assert call("wait", "--any", 0, *([slow] * 20)) == done
        problem(start("wait", "--any", 0, *([slow] * 21)), "usage")
        problem(start("wait", "--any", 0, slow, 999999), "job_not_found")
        problem(start("wait", "--any", 0, slow, "bad"), "invalid_number")
        rows = call("--rows", "wait", "--any", 0, f"%{slow}")
        assert call("--rows", "--native", "-c", "wait --any 0 $1 $2", *jobs) == rows
        assert rows == call("--rows", "wait", slow) and rows["out"]["rows"] == [42]
        assert call("home", "--since", 0) == events

print("Independent wait sets, foreground retries, job status, stdin, deadlines and watch failures passed.")
