"""Read the owner's saved invocation after the launching shell and checkout are gone."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, cwd=None, who="builder", home="state", code=0, error=None, script=None):
    proc = subprocess.run(
        [binary, "--json", *map(str, args)], cwd=cwd or root,
        env=dict(os.environ, HOME=str(root), BLUSH_HOME=str(root / home), BLUSH_AS=who),
        stdin=subprocess.DEVNULL if script is None else None, input=script,
        capture_output=True, timeout=10,
    )
    assert proc.returncode == (1 if error else code), proc
    if error:
        problem = json.loads(proc.stderr)
        assert not proc.stdout and problem["error"] == error, proc
        return problem
    assert not proc.stderr, proc
    if script is not None:
        return [json.loads(line) for line in proc.stdout.splitlines()]
    return json.loads(proc.stdout)


def expected(report, stages, **changes):
    plan = dict(schema_version=1, id=report["id"], owner=report["owner"], cwd=str(root),
                stages=stages, source=None, files=dict(input="", output="", mode=""),
                timeout_ms=0, background=False, jobs_snapshot=False, history=None,
                local_filter_stages=[])
    return dict(plan, **changes)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    checkout = root / "checkout-secret 雪"
    checkout.mkdir()
    check = checkout / "check.py"
    program = 'with open("../starts", "a") as f: print("start", file=f)\n'
    check.write_text(program + 'assert True\nprint("output-secret")\n')
    plain = ("--id", "--rows", "--native", "-c", "python3 check.py | cat")
    first = call(*plain, cwd=checkout)
    job = first["id"]
    numeric = str(job)
    call("invocation", "--id", numeric, error="request_not_found")
    check.write_text(program + 'assert False\nprint("output-secret")\n')
    optimized = "python3 -O check.py | cat"
    second = call("--id", numeric, "--native", "-c", optimized, cwd=checkout)
    assert first["pipeline"] == second["pipeline"] and job != second["id"]
    assert first["outcome"] == second["outcome"] and first["outcome"]["code"] == 0
    assert call("--native", "-c", "python3 check.py | cat", cwd=checkout, code=1)["failure_stage"] == 1
    cursor = call("home", "--cursor")
    assert call(*plain, cwd=checkout) == dict(first, duplicate=True)
    conflict = call("--id", "--rows", "--native", "-c", optimized, cwd=checkout, error="request_conflict")
    assert "invocation --id KEY" in conflict["hint"] and "check.py" not in json.dumps(conflict)
    call(*plain, error="request_conflict")
    check.unlink()
    checkout.rmdir()

    original = expected(first, [["python3", "check.py"], ["cat"]], cwd=str(checkout))
    other = expected(second, [["python3", "-O", "check.py"], ["cat"]], cwd=str(checkout))
    assert call("invocation", job) == call("--native", "-c", "invocation --id $1", "--rows") == original
    assert call("invocation", "--id", numeric) == call("invocation", f"%{second['id']}") == other
    # The same recovery instructions must work without disclosing a hidden invocation.
    hidden = call("invocation", job, who="peer", error="job_not_found")
    assert hidden == call("invocation", 999999, who="peer", error="job_not_found")
    missing = call("--native", "-c", f"%{job}.err | cat", home="empty", error="job_not_found")
    assert all(term in missing["hint"] for term in ("BLUSH_HOME", "jobs --history", "inspect --id KEY"))
    assert "owner" in hidden["hint"] and "secret" not in str(hidden)
    assert call("jobs", home="empty") == []
    for who in ["builder", "peer"]:
        assert not call("complete", "--local", "invocation %", who=who)["items"]
        assert not call("complete", "--local", "invocation --id ", who=who)["items"]
        assert call("complete", "--local", "inspect %", who=who)["items"]
    call("invocation", "--id", "--rows", who="peer", error="request_not_found")
    call("invocation", "--id", "--rows", home="empty", error="request_not_found")
    assert call("home", "--cursor") == cursor and (root / "starts").read_text() == "start\n" * 3

    # The same key belongs to a different failed job for the peer.
    argv = ["sh", "-c", "exit 7", "arg-secret", "", "--id", "|", "%1.out", "$1", "雪\n\t'\\\"", "x" * 512]
    failed = call("--id", "--rows", "run", "--", *argv, who="peer", code=7)
    assert call("invocation", "--id", "--rows", who="peer") == expected(failed, [argv])
    assert call("invocation", "--id", "--rows") == original
    call("invocation", failed["id"], error="job_not_found")
    for args in [("invocation", job), ("--native", "-c", f"invocation %{job}")]:
        call("--rows", *args, error="rows_require_json_job")
        call("--private", *args, error="private_job_only")
        call("--id", "global", *args, error="job_options_only")
    call("invocation", "--id", error="usage")
    call("invocation", "--id", "bad/key", error="invalid_label")

    # Hold the child open while a script uses its name and another shell uses its key.
    worker = 'import fcntl; f = open("gate"); print("ready", flush=True); fcntl.flock(f, fcntl.LOCK_SH)'
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        live, named = call("--timeout-ms", 30000, "script", "-", worker,
                           script=b"python3 -c $1 & %task --id live\ninvocation %task\n")
        assert call("output", "--wait", 5000, live["id"])["next"] == 6
        assert named == expected(live, [["python3", "-c", worker]], background=True, timeout_ms=30000)
        assert call("invocation", "--id", "live") == named
    done = call("wait", live["id"])
    assert call("invocation", done["id"]) == named
    assert call("script", "-", script=b"let --id %recovered live\ninvocation %recovered\n") == [done, named]

    path = "path-secret > &"
    source = done["out"]["ref"]
    copy = ("--id", "copy-secret", "--native", "-c", f"{source} | cat >> $1", path)
    saved = call(*copy)
    cursor = call("home", "--cursor")
    assert call(*copy) == dict(saved, duplicate=True)
    call("--id", "copy-secret", "--native", "-c", f"{source} | cat > $1", path, error="request_conflict")
    assert call("invocation", "--id", "copy-secret") == expected(
        saved, [["cat"]], source=source, files=dict(input="", output=path, mode="append"))
    assert call("home", "--cursor") == cursor and (root / path).read_bytes() == b"ready\n"
    copied = call("--native", "-c", "cat < $1 > result", path)
    (root / path).unlink()
    assert call("invocation", copied["id"]) == expected(
        copied, [["cat"]], files=dict(input=path, output="result", mode="write"))

    for report in [first, second, failed, saved, copied, call("inspect", job, who="peer"),
                   call("inspect", "--id", "copy-secret"), call("inspect", failed["id"]),
                   call("wait", saved["id"]), call("jobs"), call("jobs", "--history"),
                   call("home"), call("home", "--since", 0)]:
        text = json.dumps(report)
        assert "secret" not in text and "check.py" not in text, report

    # Filter argv is the stored command, including the internal snapshot options.
    mac = sys.platform == "darwin"
    head = "records" if mac else "/proc/self/exe"
    for suffix, history in [("", None), (" --history", dict(before=None)),
                            (f" --history %{job}", dict(before=job))]:
        query = call("--native", "-c", f"jobs{suffix} | records | records count")
        flags = ["--private"] if history is None else ["--private", "--json"]
        stages = [[head, *flags, "records"], [head, "records", "count"]]
        assert call("invocation", query["id"]) == expected(
            query, stages, jobs_snapshot=True, history=history, local_filter_stages=[1, 2] if mac else [])

print("Saved invocations, owner scope, live scripts, retry identity and filters passed.")
