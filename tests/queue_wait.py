"""A store hint may trigger an observation. Only a reservation allows launch."""
from contextlib import contextmanager, ExitStack
import fcntl
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile
import time

from waiting import armed, finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)


@contextmanager
def queued(limited=False, task=False):
    with tempfile.TemporaryDirectory() as directory, ExitStack() as slots:
        home = Path(directory)
        env = dict(os.environ, HOME=directory, BLUSH_HOME=directory, BLUSH_AS="builder")
        options = dict(cwd=directory, env=env, stdin=subprocess.DEVNULL)

        def call(*words):
            return json.loads(subprocess.check_output([binary, "--json", *words], timeout=5, **options))

        def limit():
            resource.setrlimit(resource.RLIMIT_NOFILE, (11, 11))

        for n in range(4):
            slot = slots.enter_context((home / f".slot-{n}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        launch = ["task", "pending", "--wait"] if task else ["--id", "pending", "run"]
        request = [binary, "--json", *launch, "--", "touch", "started"]
        with subprocess.Popen(request, **options, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              preexec_fn=limit if limited else None) as worker:
            try:
                if not limited:
                    registered(worker, home)
                else:
                    # A new watch would consume the headroom for KV tables.
                    # Observe repeated reads with no store writes.
                    io = Path(f"/proc/{worker.pid}/io")
                    deadline = time.monotonic() + 4
                    while not (home / "run-1/.lease.lock").exists():
                        assert worker.poll() is None and time.monotonic() < deadline
                        time.sleep(.01)
                    for _ in range(4):
                        before = io.read_bytes()
                        while io.read_bytes() == before:
                            assert worker.poll() is None and time.monotonic() < deadline
                            time.sleep(.01)
                    assert not armed(worker.pid, home)
                job = call("inspect", "--id", "pending")
                assert job["phase"] == "Queued"
                yield worker, home, call, str(job["id"]), slots.close
            finally:
                if worker.poll() is None:
                    worker.kill()


with queued(task=True) as (waiter, home, call, job, release):
    # A queued worker can disappear without writing a change. Its own
    # waiter needs dispatch free to detect this after the lease drops.
    run = home / f"run-{job}"
    with (home / ".mail-v1.lock").open("rb") as store, (run / ".dispatch.lock").open("rb") as guard:
        fcntl.flock(store, fcntl.LOCK_EX)
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert waiter.poll() is None
    stopped = call("task", "pending", "cancel")
    assert finish(waiter, 130) == stopped
    assert stopped["phase"] == "Cancelled" and stopped["outcome"] is None
    assert call("task", "pending", "--", "touch", "started") == dict(stopped, duplicate=True)
    # Leave the slots occupied until the detached worker has left.
    with (run / ".lease.lock").open("rb") as lease:
        end = time.monotonic() + 4
        while True:
            try:
                fcntl.flock(lease, fcntl.LOCK_SH | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                assert time.monotonic() < end
                time.sleep(.01)
    assert not (home / "started").exists()

with queued() as (worker, home, call, job, release):
    # Releasing file locks is silent on the store watch.
    release()
    assert finish(worker)["phase"] == "Done" and (home / "started").exists()

for limited in ([False, True] if sys.platform == "linux" else [False]):
    with queued(limited) as (worker, home, call, job, release):
        # The supervisor must leave even if no slot ever opens.
        stopped = call("cancel", job)
        assert stopped["phase"] == "Cancelled" and finish(worker, 130) == stopped
        assert not (home / "started").exists()

with queued() as (worker, home, call, job, release):
    # Stop outside the critical section. Make cancellation and a free
    # slot visible together. A stale read may never grant permission.
    with (home / ".mail-v1.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        worker.send_signal(signal.SIGSTOP)
        assert os.WIFSTOPPED(os.waitpid(worker.pid, os.WUNTRACED)[1])
    try:
        stopped = call("cancel", job)
        release()
    finally:
        worker.send_signal(signal.SIGCONT)
    assert finish(worker, 130) == stopped and not (home / "started").exists()

with queued() as (worker, home, call, job, release):
    store = home / "mail-v1"
    moved = store.rename(home / "moved")
    try:
        release()
        assert finish(worker, 1)["error"] == "watch_unavailable"
        assert not store.exists() and not (home / "started").exists()
    finally:
        moved.rename(store)
    assert call("inspect", job)["phase"] == "Cancelled"

print("Queued release, cancellation, stale reservations and watch loss passed.")
