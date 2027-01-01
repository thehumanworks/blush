"""Freeze worker slots to compare concurrent job queries at their admission points."""
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

binary = str(Path(sys.argv[1]).resolve(strict=True))
signal.signal(signal.SIGINT, signal.default_int_handler)


def call(*args, code=0):
    proc = subprocess.run([binary, *map(str, args)], capture_output=True, timeout=5, **options)
    assert proc.returncode == code and not proc.stderr, (args, proc)
    return json.loads(proc.stdout)


def query(key):
    source = "jobs --history" if key.startswith("history-") else "jobs"
    return ["--json", "--rows", "--id", key, "--native", "-c", source + " | records"]


def start(key):
    proc = children.enter_context(subprocess.Popen([binary, *query(key)], stdout=subprocess.PIPE,
                                                   stderr=subprocess.PIPE, **options))
    children.callback(proc.kill)
    return proc


def queued(n):
    deadline = time.monotonic() + 5
    while True:
        jobs = call("--json", "jobs")
        if len(jobs) == n + 1:
            assert jobs[-1:] == seed and all(j["phase"] == "Queued" for j in jobs[:-1]), jobs
            return jobs
        assert time.monotonic() < deadline and len(jobs) <= n, jobs
        time.sleep(.01)


with tempfile.TemporaryDirectory() as directory:
    home = Path(directory) / "state"
    home.mkdir(mode=0o700)
    target = home / "run-1"
    target.mkdir(mode=0o700)
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder")
    options = dict(cwd=directory, env=env, stdin=subprocess.DEVNULL)
    request = ("--json", "--id", "held", "run", "--", "touch", "unexpected")
    with (target / ".lease.lock").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        first = call(*request, code=130)
        assert first["id"] == 1 and first["phase"] == "Cancelled" and first["outcome"] is None
        assert not first["duplicate"]
    assert call("--json", "inspect", "--id", "held") == first
    assert call(*request, code=130) == dict(first, duplicate=True)
    assert not (Path(directory) / "unexpected").exists()
    events = call("--json", "home", "--since", "0")["events"]
    assert [e["kind"] for e in events] == ["queued", "cancelled"]
    assert call("--json", "run", "--", "true")["phase"] == "Done"


with tempfile.TemporaryDirectory() as directory:
    home = Path(directory) / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder")
    options = dict(cwd=directory, env=env, stdin=subprocess.DEVNULL)
    # Stop a real foreground supervisor after the first effect. The child
    # exits on its own even if the test process is interrupted.
    marker = Path(directory) / "launches"
    command = """import os, time
parent = os.getppid()
with open('launches', 'a') as marker:
    marker.write('x')
end = time.monotonic() + 10
while os.getppid() == parent and time.monotonic() < end:
    time.sleep(.01)
"""
    request = ("--json", "--id", "foreground", "run", "--", sys.executable, "-c", command)
    with subprocess.Popen([binary, *request], stdout=subprocess.DEVNULL, **options) as supervisor:
        try:
            deadline = time.monotonic() + 5
            while not marker.exists() or not marker.read_bytes():
                assert supervisor.poll() is None and time.monotonic() < deadline
                time.sleep(.01)
            # Execution must release the store but retain all three guards.
            with (home / ".mail-v1.lock").open("rb") as store:
                fcntl.flock(store, fcntl.LOCK_EX | fcntl.LOCK_NB)
                for name in ["run-1/.dispatch.lock", "run-1/.lease.lock", ".slot-0.lock"]:
                    with (home / name).open("rb") as held:
                        try:
                            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            continue
                        raise AssertionError(f"released {name} before child exit")
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
    assert supervisor.returncode == -signal.SIGKILL
    lost = call("--json", "inspect", "--id", "foreground")
    assert lost["phase"] == "Unknown" and lost["outcome"] is None and not lost["duplicate"]
    retry = call(*request, code=125)
    assert retry == dict(lost, duplicate=True)
    assert retry["phase"] == "Unknown" and retry["duplicate"] and retry["id"] == 1
    events = call("--json", "home", "--since", "0")["events"]
    assert [e["kind"] for e in events] == ["queued", "running", "unknown"]
    assert marker.read_bytes() == b"x"


with tempfile.TemporaryDirectory() as directory, ExitStack() as children:
    home = Path(directory) / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder")
    options = dict(cwd=directory, env=env, stdin=subprocess.DEVNULL)
    call("--json", "--native", "-c", "true")
    seed = call("--json", "jobs")

    with ExitStack() as slots:
        for index in range(4):
            slot = slots.enter_context((home / f".slot-{index}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        first = start("interrupted")
        oldest = queued(1)[0]

        # Contend for admission together. The order of publication, not the
        # order of process creation, determines the contents of each array.
        with (home / ".mail-v1.lock").open("rb") as store:
            # The first submitter briefly takes this lock while it polls.
            fcntl.flock(store, fcntl.LOCK_EX)
            readers = [start(f"{kind}-{i}") for i in range(3) for kind in ("reader", "history")]
        before = queued(1 + len(readers))
        assert before[-2] == oldest
        pending = call("--json", "inspect", "--id", "interrupted")
        assert pending["id"] == oldest["id"] and pending["phase"] == "Queued" and pending["jobs_snapshot"]
        assert [j["id"] for j in before] == sorted((j["id"] for j in before), reverse=True)

        # Change a previously visible phase before any reader can execute.
        first.send_signal(signal.SIGINT)
        assert first.wait(timeout=5) in (-signal.SIGINT, 130)
        lost = call("--json", "--rows", "wait", oldest["id"], code=130)
        assert lost["phase"] == "Cancelled" and lost["outcome"] is None
        assert lost["out"]["rows"] is None and lost["out"]["rows_state"] == "failed"

    expected = {job["id"]: before[i + 1:] for i, job in enumerate(before[:-2])}
    for reader in readers:
        out, err = reader.communicate(timeout=5)
        assert reader.returncode == 0 and not err, (reader.args, out, err)
        report = json.loads(out)
        assert not report["duplicate"]
        snapshot = call("--native", "-c", report["out"]["ref"])
        assert report["out"]["rows"] == [snapshot]
        prior = expected.pop(report["id"])
        if "--history" in reader.args[-1]:
            assert report["history"] == dict(before=None, next=None, more=False)
            assert snapshot == dict(jobs=prior, next=None, more=False)
            continue
        assert snapshot == prior, (report["id"], snapshot, prior)
    assert not expected
    retry = call(*query("interrupted"), code=130)
    assert retry == dict(lost, duplicate=True)
    assert len(call("--json", "jobs")) == len(before)

print("Concurrent job snapshots, queued input, interruption and retry passed.")
