"""Recover a pair of checks from just their request keys in a fresh script."""
import base64
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def environment(who="builder", home="state"):
    return dict(os.environ, HOME=directory, BLUSH_HOME=str(root / home), BLUSH_AS=who)


def run(*args, data=b"", cwd=None, discard=False, code=0, error=None, **scope):
    p = subprocess.run([binary, "--json", *map(str, args)], cwd=cwd or root, env=environment(**scope),
                       input=data, stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=20)
    assert p.returncode == (1 if error else code), p
    if error:
        assert json.loads(p.stderr)["error"] == error, p
    else:
        assert not p.stderr, p
    return list(map(json.loads, (p.stdout or b"").splitlines()))


def call(*args, **options):
    result, = run(*args, **options)
    return result


def receipt(p):
    assert select.select([p.stdout], [], [], 8)[0], "recovery stalled"
    line = p.stdout.readline()
    assert line, p.stderr.read()
    return json.loads(line)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    work = root / "old checkout"
    work.mkdir()
    check = work / "check.py"
    check.write_text("""import fcntl, sys
name = sys.argv[1]
with open("starts", "a") as log:
    print(name, file=log)
print(name, flush=True)
with open(name) as gate:
    fcntl.flock(gate, fcntl.LOCK_SH)
if name == "lint":
    print("broken", file=sys.stderr)
    sys.exit(17)
""")
    recover = b"let --id %tests $1.tests\nlet --id %lint $1.lint\n"
    deliver = b"%lint.err | @peer diagnostic\nsend-stderr peer report %lint 1\n"
    with ExitStack() as stack:
        tests = stack.enter_context((work / "tests").open("wb"))
        lint = stack.enter_context((work / "lint").open("wb"))
        for gate in (tests, lint):
            fcntl.flock(gate, fcntl.LOCK_EX)
        # Both workers have loaded the old file before we replace it. Lose
        # all responses, including their IDs, and leave the checkout.
        run("--timeout-ms", 30000, "script", "-", cwd=work, discard=True, data=b"""\
python3 check.py tests & %a --id ci.tests
python3 check.py lint | cat & %b --id ci.lint
output --wait 5000 %a
output --wait 5000 %b
""")
        assert sorted((work / "starts").read_text().splitlines()) == ["lint", "tests"]
        check.write_text("open('replayed', 'w').close()\n")
        p = stack.enter_context(subprocess.Popen(
            [binary, "--json", "script", "-", "ci"], cwd=root, env=environment(), bufsize=0,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        stack.callback(p.kill)
        p.stdin.write(recover + b"""\
inspect --id $1.tests
inspect --id $1.lint
let --any %first 5000 %tests %lint
let --any %second 5000 %tests %lint --except %first
%second.out
""" + deliver + b"wait %first\n")
        p.stdin.close()
        unit, style = receipt(p), receipt(p)
        assert unit == receipt(p) and style == receipt(p)
        assert unit["phase"] == style["phase"] == "Running" and unit["id"] != style["id"]
        lint.close()
        failed = receipt(p)
        assert failed["id"] == style["id"] and failed["failure_stage"] == 1
        tests.close()
        done, output, shared, sent, waited = (receipt(p) for _ in range(5))
        assert p.wait(timeout=8) == 17 and not p.stderr.read() and not p.stdout.read()
    assert done["id"] == unit["id"] == output["id"] and base64.b64decode(output["base64"]) == b"tests\n"
    assert failed == waited == call("inspect", "--id", "ci.lint")
    invocation = call("invocation", "--id", "ci.lint")
    assert invocation["stages"] == [["python3", "check.py", "lint"], ["cat"]]
    assert done == call("inspect", "--id", "ci.tests") and done["outcome"]["code"] == 0
    assert not shared["duplicate"] and sent == dict(id="report", duplicate=False)
    ref, report = call("inbox", who="peer")["messages"]
    assert ref["id"] == shared["id"] and ref["body"] == dict(job=failed["id"], stream="err", note="diagnostic")
    assert report["stage_stderr"] == dict(job=failed["id"], stage=1)
    assert base64.b64decode(report["body"]["base64"]) == b"broken\n"

    before = call("home", "--since", 0)
    assert not before["more"] and len(before["events"]) == 8
    for job in (done, failed):
        assert [e["kind"] for e in before["events"] if e["job"] == job["id"]] == ["queued", "running", "done"]
    assert [e["message"] for e in before["events"] if e["kind"] == "sent"] == [shared["id"], "report"]
    assert run("script", "-", "ci", data=recover + deliver) == [
        done, failed, dict(shared, duplicate=True), dict(sent, duplicate=True)]
    for scope in (dict(who="peer"), dict(home="other")):
        assert not run("script", "-", "ci", data=recover, error="request_not_found", **scope)
    # Two independent lookups can resolve to the same job. Exclude
    # the numeric receipt even when later references use a different name.
    aliases = b"let --id %x ci.tests\nlet --id %y $1\nlet --any %next 0 %x %y --except %x\n"
    assert run("script", "-", "ci.tests", data=aliases, error="empty_job_set") == [done, done]
    assert call("home", "--since", 0) == before

    # A different owner can bind the same spelling and key to a different job.
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        run("--id", "ci.tests", "--timeout-ms", 30000, "start", "--", sys.executable, "-c",
            'import fcntl; gate = open("gate"); fcntl.flock(gate, fcntl.LOCK_SH)', who="peer", discard=True)
        bind = b"let --id %tests ci.tests\n"
        live, _, stopped = run("script", "-", who="peer", code=130, data=bind + b"cancel %tests\nwait %tests\n")
    assert live["id"] == stopped["id"] != done["id"] and stopped["phase"] == "Cancelled"
    assert call("script", "-", who="peer", data=bind) == stopped == call("inspect", "--id", "ci.tests", who="peer")
    assert call("script", "-", data=bind) == done

    # Real eviction removes bytes, while the receipt and prior deliveries survive.
    run("script", "-", data=b"true\n" * 64, discard=True)
    cursor = call("home", "--cursor")
    expired, window, retry, copied = run("script", "-", data=b"let --id %lint ci.lint\n%lint.err\n" + deliver)
    assert expired == call("inspect", "--id", "ci.lint") and expired["id"] == failed["id"]
    assert expired["err"]["state"] == window["state"] == retry["capture"]["state"] == "expired"
    assert call("invocation", expired["id"]) == call("invocation", "--id", "ci.lint") == invocation
    assert retry["id"] == shared["id"] and retry["duplicate"] and copied == dict(sent, duplicate=True)
    assert call("home", "--cursor") == cursor and call("inbox", who="peer")["messages"] == [ref, report]
    assert sorted((work / "starts").read_text().splitlines()) == ["lint", "tests"] and not (work / "replayed").exists()

print("Request-bound names, live selection, durable handoffs, cancellation and capture expiry passed.")
