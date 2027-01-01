"""Keep the selected job through later completions, retries and handoffs."""
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
worker = 'import fcntl; gate = open("gate"); fcntl.flock(gate, fcntl.LOCK_SH)'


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


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    # An invalid declaration cannot hide behind a skipped branch, bind
    # twice or silently change which jobs the parser will consider.
    for line, error in [
        ("let --id", "usage"),
        ("let --id %chosen", "usage"),
        ("let --id %chosen key extra", "usage"),
        ("let --id %chosen bad/key", "invalid_label"),
        ("let --id %chosen " + "k" * 97, "invalid_label"),
        ("let --id %chosen $2", "invalid_label"),
        ("let --id %chosen $3", "missing_argument"),
        ("let --id $2 key", "dynamic_command"),
        ("let --id '%chosen' key", "invalid_job_name"),
        ("let --id %2 key", "invalid_job_name"),
        ("let --id %job key", "duplicate_job_name"),
        ("true || let --id %choice key", "standalone_builtin"),
        ("let --id %chosen key && true", "standalone_builtin"),
        ("let --id %chosen key &", "standalone_builtin"),
        ("let --any %chosen 0", "usage"),
        ("let --any %chosen 0 2 --except", "usage"),
        ("let --any %chosen 0 --except 3", "usage"),
        ("let --any %chosen 0 1 2 --except 1 --except 2", "usage"),
        ("let --any %chosen 0 2 $1 3", "dynamic_command"),
        ("let --any $2 0 2", "dynamic_command"),
        ("let --any '%chosen' 0 2", "invalid_job_name"),
        ("let --any %1 0 2", "invalid_job_name"),
        ("let --any %chosen 0 4 --except 1", "invalid_exclusion"),
        ("let --any %chosen 0 1 2 --except %job 3", "invalid_exclusion"),
        ("let --any %chosen 0 1 2 %job --except 3 3 4", "invalid_exclusion"),
        ("let --any %chosen 0 1 %job --except 1 2", "empty_job_set"),
        ("let --any %chosen 0 1 %01 --except 01", "empty_job_set"),
        ("let --any %chosen 0 %job --except %job", "empty_job_set"),
        ("let --any %chosen 0 %chosen", "unknown_job_name"),
        ("let --any %chosen 0 %job 2 --except %missing", "unknown_job_name"),
        ("let --any %chosen 0 1 %1 --except %job", "empty_job_set"),
        ("let --any %job 0 4", "duplicate_job_name"),
        ("let --any %chosen 0 " + "1 " * 21, "usage"),
        ("let --any %chosen 0 1 --except " + "1 " * 21, "usage"),
        ("true || let --any %chosen 0 2", "standalone_builtin"),
        ("let --any %chosen 0 2 && true", "standalone_builtin"),
        ("let --any %chosen 0 2 &", "standalone_builtin"),
    ]:
        p = run("--script-errors", "script", "-", "--except", "%job", code=1,
                data=f"touch ran\ntrue & %job\n{line}\n".encode())
        issue = json.loads(p.stderr)
        assert not p.stdout and issue["error"] == error and issue["line"] == 3, (line, issue)
        assert issue["branch"] is None and issue["job"] is None
        assert not list(root.iterdir())
    bad = b"touch ran\ntrue & %a\nlet --any %one 0 %a\nlet --any %two 0 %a --except %one"
    p = run("--script-errors", "script", "-", code=1, data=bad)
    assert json.loads(p.stderr)["error"] == "empty_job_set" and not list(root.iterdir())
    for args, data, error in [
        (("--private", "script", "-"), b"touch ran\nlet --id %pick x\n", "private_job_only"),
        (("--native", "-c", "let --id %pick x"), b"", "job_name_scope"),
        (("let", "--id", "%pick", "x"), b"", "job_name_scope"),
        (("--private", "script", "-"), b"touch ran\nlet --any %pick 0 1\n", "private_job_only"),
        (("--native", "-c", "let --any %pick 0 1"), b"", "job_name_scope"),
        (("let", "--any", "%pick", "0", "1"), b"", "job_name_scope"),
    ]:
        p = run(*args, data=data, code=1)
        assert not p.stdout and json.loads(p.stderr)["error"] == error and not list(root.iterdir())
    # Only lint can finish until we cancel unit. Join the cancellation before
    # reading first.err, when a fresh lookup in original order would pick unit.
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        result = run("--script-errors", "script", "-", worker, code=17, data=b"""\
python3 -c $1 & %unit
sh -c 'printf x >> launches; printf broken >&2; exit 17' | cat & %lint
let --any %first 3000 %unit %lint
cancel %unit
let --any %second 3000 %lint %first %unit --except %first
%first.err
%first.err | @peer diagnostic
inspect %second
wait %first
""")
    unit, lint, first, cancel, second, err, shared, inspected, waited = map(json.loads, result.stdout.splitlines())
    assert first == waited == call("wait", lint["id"], code=17)
    assert json.loads(result.stderr) == dict(error="script_failed", line=9, branch=1,
                                            job=lint["id"], stage=1, code=17, hint=None)
    assert cancel["id"] == unit["id"] and second["phase"] == "Cancelled"
    assert second == inspected == call("wait", unit["id"], code=130)
    assert err == call("output", lint["id"], "err") and base64.b64decode(err["base64"]) == b"broken"
    message = call("read", shared["id"], who="peer")["message"]
    assert message["body"] == dict(job=lint["id"], stream="err", note="diagnostic")

    # A real exit 124 is a selectable receipt. Both orders of the same tie
    # work, and filtering the full lists removes every alias without consuming it.
    exited = call("run", "--", "sh", "-c", "printf y >> launches; exit 124", code=124)
    assert exited["outcome"]["reason"] == "finished"
    events = call("home", "--since", 0)
    p = run("script", "-", str(exited["id"]), code=1, data=b"let --any %found 0 $1 999999\n")
    assert not p.stdout and json.loads(p.stderr)["error"] == "job_not_found"
    result = run("--script-errors", "script", "-", data=f"""\
let --any %one 0 %{exited['id']} {lint['id']}
let --any %two 0 {lint['id']} %{exited['id']}
let --any %three 0 {'%one %two ' * 9}{exited['id']} %{unit['id']} --except {'%one %two ' * 10}
%three
let --any %again 0 %one %two
""".encode())
    assert list(map(json.loads, result.stdout.splitlines())) == [exited, first, second, second, exited]
    assert call("home", "--since", 0) == events and (root / "launches").read_bytes() == b"xy"

    # A selector can have another name for the same receipt. Neither
    # unrelated IDs nor the values of script variables belong in Tab.
    result = run("script", "-", data=f"""\
let --any %a 0 {lint['id']}
let --any %b 0 {unit['id']}
let --any %other 0 {exited['id']}
let --any %first 0 %a %b
complete --local 'let --any %next 0 %a %b --except %'
complete --local 'let --any %next 0 $1 --except %'
""".encode())
    *_, offers, hidden = map(json.loads, result.stdout.splitlines())
    assert {s["value"] for s in offers["items"]} == {"%a", "%b", "%first", f"%{unit['id']}", f"%{lint['id']}"}
    assert not hidden["items"]

    # Excluding the only ready ID leaves the worker alone. Closing the lock
    # releases it even if the timeout assertion fails.
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        pending = call("--timeout-ms", 15000, "start", "--", sys.executable, "-c", worker)["id"]
        try:
            result = run("--script-errors", "script", "-", code=1, data=f"""\
let --any %seen 1000 {exited['id']}
let --any %next 100 %seen %{exited['id']} {pending} --except %seen
wait %next
""".encode())
            assert json.loads(result.stdout) == exited
            assert json.loads(result.stderr) == dict(error="wait_timeout", line=2, branch=1,
                                                    job=None, stage=None, code=1, hint=None)
            assert call("inspect", pending)["phase"] in ("Queued", "Running")
        finally:
            gate.close()
            call("wait", pending)

print("Job selection, stable bindings, exclusions, ties, handoffs and timeout status passed.")
