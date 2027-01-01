"""Recover a late failure and follow a live sibling after losing all reader state."""
import base64
from contextlib import contextmanager, ExitStack
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve(strict=True)
worker = """
import fcntl, os, sys
with open(sys.argv[1], "ab", buffering=0) as gate:
    os.write(1, b"secret")
    gate.write(b"x")
    fcntl.flock(gate, fcntl.LOCK_SH)
    os.write(1, b"next")
sys.exit(int(sys.argv[2]))
"""


def call(*args, who="lin", code=0):
    p = subprocess.run([binary, "--json", *map(str, args)], cwd=root, env=dict(env, BLUSH_AS=who),
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
    assert p.returncode == code and not p.stderr, (args, p.returncode, p.stdout[:500], p.stderr[:500])
    return json.loads(p.stdout)


@contextmanager
def held(name, *args, code=0, who="lin"):
    with (root / name).open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        job = call("--timeout-ms", 30000, *args, "--", sys.executable, "-c", worker, name, code, who=who)
        try:
            assert call("output", "--wait", 5000, job["id"], "out", 5)["next"] == 6
            yield job["id"], gate.close
        finally:
            gate.close()
            call("wait", job["id"], code=code, who=who)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="lin")
    assert call("home", "--resume") == dict(identity="lin", pending=[], more=False, cursor=0,
                                           live=[], recent=[], recent_after=0)
    with held("old", "task", "z.audit", code=17) as (old, finish), \
            held("other", "start") as (other, advance), held("peer", "task", "peer-secret", who="peer"):
        # Serial admissions make completion order deterministic. Batch member
        # keys are internal addresses, never valid personal request labels.
        plan = [dict(key=f"secret-{i}", argv=["true"]) for i in range(18)]
        (root / "plan").write_text(json.dumps(plan))
        batch = call("batch", "checks", "--jobs", 1, "plan")
        ids = [item["id"] for item in batch["items"]]
        before = call("home", "--cursor")["cursor"]
        finish()
        failed = call("wait", old, code=17)
        assert old not in [row["id"] for row in call("jobs")]
        call("--id", "secret", "run", "--", "true", who="peer")
        call("send", "lin", "review", '"secret body"', who="peer")
        call("send", "elsewhere", "hidden-secret", "null", who="peer")
        plain = call("home")
        cursor = call("home", "--cursor")["cursor"]

        call("--private", "run", "--", "printf", "secret")
        view = call("home", "--resume")
        assert view == call("--native", "-c", "home --resume")
        assert "secret" not in json.dumps(view)
        assert call("home") == plain == dict(identity="lin", pending=["review"], more=False, jobs=call("jobs"))
        assert view == dict(identity="lin", pending=["review"], more=False, cursor=cursor,
                            recent_after=view["recent"][-1]["sequence"] - 1,
                            live=view["live"], recent=view["recent"]), view
        assert call("home", "--cursor") == dict(cursor=cursor)
        failure, *members = view["recent"]
        assert failure == dict(id=old, program=failed["program"], key="z.audit", phase="Done",
                               background=True, code=17, reason="finished", sequence=before + 1)
        assert [m["id"] for m in members] == ids[-1:-6:-1]
        assert all(m["key"] is None for m in members)
        sequences = [m["sequence"] for m in view["recent"]]
        assert sequences == sorted(set(sequences), reverse=True)

        live, = view["live"]
        wait = f"job:{other}"
        assert live == dict(id=other, program=failure["program"], key=None, phase="Running",
                            background=True, code=None, reason=None, wait=wait,
                            out=dict(state="available", retained=6, next=wait + ":out:6"),
                            err=dict(state="available", retained=0, next=wait + ":err:0"))
        # A missing file is different from the observed empty stream above.
        err = home / f"run-{other}/err"
        moved = err.rename(root / "moved")
        try:
            missing, = call("home", "--resume")["live"]
            assert missing["err"] == dict(state="unavailable", retained=None, next=None)
        finally:
            moved.rename(err)
        sources = [live["out"]["next"], live["wait"]]
        assert call("await", 0, *sources, code=124)["next"] == sources
        advance()
        data = call("await", 5000, *sources)
        assert base64.b64decode(data["output"]["base64"]) == b"next"
        assert call("await", 5000, live["wait"])["code"] == 0
        event, = call("home", "--since", view["cursor"])["events"]
        assert (event["sequence"], event["job"], event["kind"]) == (cursor + 1, other, "done")
        assert call("read", "review")["pending"]

    # A queued stream has no known size. Redirection and a full prefix
    # never offer a selector promising more captured bytes.
    cap = 8 << 20
    producer = """
import fcntl, os
os.write(2, b"x" * (9 << 20))
fcntl.flock(open("gate"), fcntl.LOCK_SH)
"""
    with (root / "gate").open("wb") as gate, ExitStack() as slots:
        fcntl.flock(gate, fcntl.LOCK_EX)
        for n in range(4):
            slot = slots.enter_context((home / f".slot-{n}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX)
        job = call("--id", "compile", "--timeout-ms", 30000,
                   "--native", "-c", "python3 -c $1 > secret-file &", producer)["id"]
        try:
            queued, = call("home", "--resume")["live"]
            assert queued["key"] == "compile"
            assert queued["phase"] == "Queued" and queued["wait"] == f"job:{job}"
            assert queued["out"] == dict(state="redirected", retained=None, next=None)
            assert queued["err"] == dict(state="queued", retained=None, next=None)
            slots.close()
            assert call("output", "--wait", 8000, job, "err", cap - 1)["next"] == cap
            running, = call("home", "--resume")["live"]
            assert running["key"] == "compile" and running["wait"] == queued["wait"]
            assert running["phase"] == "Running" and running["out"] == queued["out"]
            assert running["err"] == dict(state="capped", retained=cap, next=None)
        finally:
            slots.close()
            gate.close()
            call("wait", job)

    # The first read after supervisor loss must include the transition
    # it reconciles, without inventing an exit status or replaying work.
    args = [binary, "--json", "--id", "lost", "run", "--", sys.executable, "-c", worker, "marker", "0"]
    with (root / "marker").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        with subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as p:
            try:
                deadline = time.monotonic() + 5
                while not (root / "marker").stat().st_size:
                    assert p.poll() is None and time.monotonic() < deadline
                    time.sleep(.01)
                before = call("home", "--cursor")["cursor"]
            finally:
                p.kill()
        # A storage preview must leave the abandoned worker in the live
        # index. The ordinary recovery read is responsible for reconciling it.
        slots = call("home", "--storage")["slots"]
        assert [s["id"] for s in slots if s["live"]] == [slots[-1]["id"]]
        view = call("home", "--resume")
        lost = view["recent"][0]
        assert not view["live"] and lost["sequence"] == view["cursor"] == before + 1
        assert lost["phase"] == "Unknown" and lost["key"] == "lost" and not lost["background"]
        assert lost["code"] is lost["reason"] is None
        assert view == call("home", "--resume") and (root / "marker").read_bytes() == b"x"

print("Personal recovery, late completion, live offsets and lost supervision passed.")
