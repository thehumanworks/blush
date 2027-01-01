"""Follow script-local job names across launches, saved streams and handoffs."""
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def run(*args, data=b"", who="builder", code=0):
    result = subprocess.run([binary, "--json", *map(str, args)], cwd=root, input=data,
                            env=dict(os.environ, HOME=directory, BLUSH_HOME=str(root / "state"), BLUSH_AS=who),
                            capture_output=True, timeout=12)
    assert result.returncode == code, (args, result.returncode, result.stdout[-300:], result.stderr)
    if not code:
        assert not result.stderr, result.stderr
    return result


def call(*args, **options):
    return json.loads(run(*args, **options).stdout)


def contents(page):
    return base64.b64decode(page["base64"], validate=True)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    # Even an invalid reference on a skipped branch must stop the script
    # before an earlier launch, a redirection or creation of the home.
    for line, error in [
        ("true || wait %missing", "unknown_job_name"),
        ("false && %future.out\ntrue & %future", "unknown_job_name"),
        ("wait --any 0 %task %missing", "unknown_job_name"),
        ("true & %task", "duplicate_job_name"),
        ("echo hi & %1", "invalid_job_name"),
        ("echo hi & %task.out", "invalid_job_name"),
        ("echo hi & %$1", "invalid_job_name"),
        ("true & %" + "a" * 97, "invalid_job_name"),
        ("wait $1", "invalid_number"),
        ("printf hi && true & %other", "conditional_background"),
        ("jobs & %other", "standalone_builtin"),
        ("%task.out | @peer & %other", "invalid_handoff"),
    ]:
        result = run("--script-errors", "script", "-", "%task", code=1,
                     data=f"touch ran > wrote\ntrue & %task\n{line}\n".encode())
        problem = json.loads(result.stderr)
        assert not result.stdout and problem["error"] == error, (line, problem)
        assert problem["line"] == 3 and problem["branch"] is None and problem["job"] is None
        assert not list(root.iterdir())
    for args, data, error in [
        (("--private", "script", "-"), b"touch ran\ntrue & %a", "private_background"),
        (("--native", "-c", "touch ran & %task"), b"", "job_name_scope"),
        (("--native", "-c", "touch ran || cancel %task"), b"", "unknown_job_name"),
    ]:
        p = run(*args, data=data, code=1)
        assert not p.stdout and json.loads(p.stderr)["error"] == error and not list(root.iterdir())

    # Only bare job operands are references, even in a scope that binds
    # the same name. Both the file and the command's arguments are literal.
    literal = run("script", "-", "%s.out", data=b"""\
let s $1
printf '%s' first & %s
wait %s
printf %s %s.out "$s" '%s.out' > %s
complete --local 'wait %s'
complete --local '%s.o'
""")
    launch, done, _, jobs, streams = map(json.loads, literal.stdout.splitlines())
    assert launch["id"] == done["id"] and (root / "%s").read_bytes() == b"%s.out" * 3
    assert [s["value"] for s in jobs["items"]] == ["%s"]
    assert [s["value"] for s in streams["items"]] == ["%s.out"]
    assert not call("complete", "--local", "%s.")["items"]
    missing = run("script", "-", data=b"touch ran\nwait %s\n", code=1)
    assert json.loads(missing.stderr)["error"] == "unknown_job_name" and not (root / "ran").exists()


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    # A second shell reuses the same spelling and admits unrelated work
    # between the first shell's launch and its very first lookup.
    (root / "peer.blush").write_text("""printf peer & %build
printf unrelated
wait %build
""")
    (root / "check.blush").write_text("""printf anchor
sh -c 'printf report; printf broken >&2; exit 17' | cat & %build
env BLUSH_AS=peer $1 --json script peer.blush
wait %build || stderr %build 1
%build
inspect %build
%build.out
%build.err
output %build
output --wait 0 %build err
%build.out | cat & %copy
wait %copy
%build.err | @peer "see log"
send-stderr peer diagnostic %build 1
jobs --history %build
jobs --history %build | records at /jobs | records each | records get id
""")
    result = run("--script-errors", "script", "check.blush", binary)
    (anchor, launch, shell, waited, stage, bare, inspected, out, err, output, log,
     copy, copied, shared, sent, history, snapshot) = map(json.loads, result.stdout.splitlines())
    job = launch["id"]
    peer, other, joined = map(json.loads, contents(call("output", shell["id"])).splitlines())
    assert peer["owner"] == other["owner"] == "peer" and launch["owner"] == "builder"
    assert job < peer["id"] == joined["id"] < other["id"]
    assert contents(call("output", joined["id"])) == b"peer"
    assert waited == bare == inspected == call("inspect", job, who="peer")
    assert waited["outcome"]["code"] == 17 and waited["failure_stage"] == 1
    assert out == output == call("output", job) and contents(out) == b"report"
    assert err == log == call("output", job, "err") and contents(err) == b"broken"
    assert stage == call("stderr", job, 1) and contents(stage) == b"broken"
    assert copy["source"] == copied["source"] == f"%{job}.out"
    assert copy["id"] == copied["id"] and contents(call("output", copied["id"])) == b"report"
    assert history == call("jobs", "--history", job)
    assert snapshot["history"]["before"] == job
    assert contents(call("output", snapshot["id"])) == f"{anchor['id']}\n".encode()

    ref = call("read", shared["id"], who="peer")["message"]
    assert ref["body"] == dict(job=job, stream="err", note="see log")
    assert call("output", ref["body"]["job"], "err", who="peer") == err
    diagnostic = call("read", sent["id"], who="peer")["message"]
    assert diagnostic["stage_stderr"] == dict(job=job, stage=1) and diagnostic["body"] == stage

    # The lock keeps the first candidate pending until cancellation. Closing
    # it on any test failure also releases a worker still waiting for it.
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        result = run("--timeout-ms", 15000, "--script-errors", "script", "-", code=130, data=b"""\
python3 -c 'import fcntl; gate = open("gate"); fcntl.flock(gate, fcntl.LOCK_SH)' & %build
printf ready & %lint
wait --any 3000 %build %lint
cancel %build
wait %build
""")
    blocked, ready, winner, cancel, stopped = map(json.loads, result.stdout.splitlines())
    assert winner["id"] == ready["id"] and winner["outcome"]["code"] == 0
    assert blocked["id"] == cancel["id"] == stopped["id"] and stopped["phase"] == "Cancelled"
    assert json.loads(result.stderr) == dict(error="script_failed", line=5, branch=1,
                                            job=blocked["id"], stage=None, code=130, hint=None)

    result = run("--script-errors", "script", "-", code=23, data=b"""\
printf input | sh -c 'cat; exit 23' | cat & %lint
printf unrelated
wait %lint
""")
    launch, _, failed = map(json.loads, result.stdout.splitlines())
    assert failed["id"] == launch["id"] and failed["failure_stage"] == 2
    assert json.loads(result.stderr) == dict(error="script_failed", line=3, branch=1,
                                            job=launch["id"], stage=2, code=23, hint=None)

print("Named jobs, independent scripts, stream handoffs, cancellation and failure stages passed.")
