"""Recover lost job receipts by request key from another shell."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="builder", home="state", cwd=None, code=0, error=None, discard=False):
    proc = subprocess.run(
        [binary, "--json", *map(str, args)], cwd=cwd or root,
        env=dict(os.environ, HOME=str(root), BLUSH_HOME=str(root / home), BLUSH_AS=who),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=10,
    )
    assert proc.returncode == (1 if error else code), proc
    if error:
        problem = json.loads(proc.stderr)
        assert not proc.stdout and len(proc.stderr.splitlines()) == 1 and problem["error"] == error, proc
        return problem
    assert not proc.stderr, proc
    if not discard:
        return json.loads(proc.stdout)


def missing(key, **opts):
    problem = call("inspect", "--id", key, error="request_not_found", **opts)
    assert problem["hint"].strip(), problem


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    other = root / "other directory"
    other.mkdir()
    run = ("run", "--", "sh", "-c", 'echo "$1" >> "$HOME/starts"; echo "$1"; exit "$2"', "sh")
    first = call("--id", "--rows", *run, 11, 0)
    # Repair the lookup without resubmitting the work or exposing its arguments.
    for args, reason in [((), "missing"), (("--rows", "secret"), "extra")]:
        issue = call("inspect", "--id", *args, error="usage")
        assert set(issue) == {"error", "command", "hint"} and issue["command"] == "inspect", issue
        hint = issue["hint"].lower()
        assert reason in hint and "inspect --id key" in hint, issue
        assert "--rows" not in hint and "secret" not in hint, issue
    assert call("inspect", "--id", "--rows") == first
    assert (root / "starts").read_text() == "11\n"
    numeric = str(first["id"])
    # A job number is not a request key unless someone actually submits it.
    missing(numeric)
    missing("--rows", who="peer")
    missing("--rows", home="elsewhere")
    call("--id", numeric, *run, 22, 17, code=17, discard=True)
    peer = call("--id", "--rows", *run, 33, 0, who="peer")

    failed = call("inspect", "--id", numeric, cwd=other)
    assert failed["id"] != first["id"] and failed["outcome"]["code"] == 17
    assert failed["duplicate"] is False and failed == call("inspect", failed["id"])
    assert call("--rows", "inspect", "--id", numeric)["out"]["rows_state"] == "failed"
    assert call("inspect", "--id", "--rows", who="peer") == peer
    assert call("--native", "-c", "inspect --id $1", "--rows", cwd=other) == first
    script = root / "recover.blush"
    script.write_text("inspect --id $1\n")
    assert call("script", script, numeric, cwd=other) == failed
    assert call("--rows", "--native", "-c", "inspect --id $1", "--rows")["out"]["rows"] == [11]
    assert not call("complete", "--local", "inspect --id ")["items"]
    call("--id", numeric, "inspect", error="job_options_only")
    call("--id", "different", "inspect", "--id", numeric, error="job_options_only")
    assert "rows" not in first["out"]
    rows = call("--rows", "inspect", "--id", "--rows")
    assert rows == call("--rows", "inspect", first["id"]) and rows["out"]["rows"] == [11]
    call("inspect", "--id", "bad/key", error="invalid_label")
    call("inspect", "--id", "x" * 97, error="invalid_label")
    call("--id", "rejected", "--native", "-c", "cat < starts", error="keyed_file_input")
    missing("rejected")
    missing("never-submitted")
    assert call("home", "--cursor", home="elsewhere") == {"cursor": 0}

    # Publish one row only after opening the gate. Lookup must return before EOF.
    os.mkfifo(root / "gate")
    with os.fdopen(os.open(root / "gate", os.O_RDWR), "wb", buffering=0) as gate:
        command = 'exec 3<gate; echo 44 >> "$HOME/starts"; echo 44; read -r done <&3'
        job = call("--id", "active", "--timeout-ms", 30000, "start", "--", "sh", "-c", command)["id"]
        try:
            assert call("output", "--wait", 5000, job, "out")["next"] == 3
            live = call("--rows", "inspect", "--id", "active", cwd=other)
            assert live == call("--rows", "inspect", job) and live["phase"] == "Running"
            assert live["out"]["rows_state"] == "live" and live["out"]["rows"] is None
        finally:
            gate.write(b"finish\n")
            finished = call("wait", job)
    assert call("inspect", "--id", "active") == finished
    changes = call("home", "--since", 0)
    assert not changes["more"] and [(e["job"], e["kind"]) for e in changes["events"]] == [
        (report["id"], kind) for report in (first, failed, peer, finished)
        for kind in ("queued", "running", "done")
    ]
    assert (root / "starts").read_text().splitlines() == ["11", "22", "33", "44"]

print("Request lookup, owner and home scope, live and failed receipts and opt-in rows passed.")
