"""Exercise nested admission and waits with all four real execution slots."""
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from waiting import finish

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, code=0, error=None):
    p = subprocess.run([binary, "--json", *args], **options, timeout=8)
    if error:
        assert p.returncode == 1 and not p.stdout and json.loads(p.stderr)["error"] == error, p
        return
    assert p.returncode == code and not p.stderr, p
    return json.loads(p.stdout)


def capture(key, stream):
    return base64.b64decode(call("task", key, stream)["base64"])


def until(ready):
    deadline = time.monotonic() + 4
    while not ready():
        assert time.monotonic() < deadline, call("jobs")
        time.sleep(.02)


# Keep each slot occupied until the test observes the whole group. A fast
# refusal must not free a slot and hide the other callers' dependencies.
gate = """
gate() {
    : > "$0.$1"
    while [ ! -f "$1" ]; do sleep .02; done
}
"""
hold = """
gate begin
"$BLUSH" --json "$@"
status=$?
gate release
exit "$status"
"""


def parent(key, command, *args):
    call("--timeout-ms", "10000", "task", key, "--", "sh", "-c", gate + command, key, *args)


def refused(key, error):
    report = call("task", key, "wait", code=125)
    assert report["outcome"]["reason"] == "finished", report
    problem = json.loads(capture(key, "err"))
    assert problem["error"] == error and problem["hint"], problem
    return problem


def saturated():
    fresh = ("--id", "child", "--timeout-ms", "200", "run", "--", "sh", "-c",
             "echo ran >> starts; exit 125")
    outside = ("--id", "outside", "run", "--", "sh", "-c", "echo ran >> outside.starts")
    (root / "launch.blush").write_text("# launch\ncd . && touch forbidden > redirected || jobs\n")
    (root / "join.blush").write_text(
        "sh -c 'echo ran >> saved.starts; exit 23' & %work --id saved\nwait %work || jobs\n")
    requests = {
        "new": fresh,
        "duplicate": outside,
        "launch": ("--script-errors", "script", "launch.blush"),
        "join": ("--script-errors", "script", "join.blush"),
    }
    for key, args in requests.items():
        parent(key, hold, *args)
    until(lambda: len(list(root.glob("*.begin"))) == 4)

    # An unrelated foreground submitter queues normally. A matching nested
    # retry may give up waiting but cannot cancel or replace that request.
    client = children.enter_context(subprocess.Popen([binary, "--json", *outside], **options))
    children.callback(client.kill)
    until(lambda: len(call("jobs")) == 5)
    queued = call("task", "outside")
    assert queued["phase"] == "Queued"
    (root / "begin").touch()
    time.sleep(1.2)  # Keep the outside submitter waiting past the nested grace.
    until(lambda: len(list(root.glob("*.release"))) == 4)
    saved = call("task", "saved")
    assert saved["phase"] == "Queued" and call("task", "outside") == queued
    assert len(call("jobs")) == 6 and client.poll() is None
    call("task", "child", error="request_not_found")
    assert not list(root.glob("*starts"))
    assert not (root / "forbidden").exists() and not (root / "redirected").exists()

    (root / "release").touch()
    refused("new", "nested_capacity")
    refused("duplicate", "nested_wait_pending")
    launch = refused("launch", "nested_capacity")
    join = refused("join", "nested_wait_pending")
    for key in ("new", "duplicate", "launch"):
        assert not capture(key, "out")
    for problem in (launch, join):
        assert problem["code"] == 125 and problem["line"] == 2 and problem["stage"] is None
    assert launch["branch"] == 2 and launch["job"] is None
    assert join["branch"] == 1 and json.loads(capture("join", "out")) == saved

    assert finish(client)["id"] == queued["id"]
    assert call("task", "saved", "wait", code=23)["id"] == saved["id"]
    assert (root / "outside.starts").read_text() == (root / "saved.starts").read_text() == "ran\n"
    assert not (root / "starts").exists()

    # Repeat the refused request under short contention. No queue entry
    # during grace, and the execution timeout starts only after reservation.
    for key in ("a", "b", "c"):
        parent(key, "gate open")
    until(lambda: len(list(root.glob("*.open"))) == 3)

    # One slot left. Whichever member starts first cannot resume its own
    # batch while waiting for its sibling to run.
    args = ("--timeout-ms", "2000", "batch", "loop", "--jobs", "2", "plan")
    (root / "plan").write_text(json.dumps([
        {"key": key, "argv": [str(binary), "--json", *args]} for key in ("first", "second")
    ]))
    items = call(*args, code=1)["items"]
    assert [row["code"] for row in items] == [125, 125], items
    for item in items:
        error = base64.b64decode(call("output", str(item["id"]), "err")["base64"])
        assert json.loads(error)["error"] == "nested_self_wait"

    parent("retry", ': > retrying; exec "$BLUSH" --json "$@"', *fresh)
    until(lambda: (root / "retrying").exists())
    time.sleep(.3)
    call("task", "child", error="request_not_found")
    assert call("task", "retry")["phase"] == "Running"
    (root / "open").touch()
    for key in ("a", "b", "c"):
        call("task", key, "wait")
    call("task", "retry", "wait", code=125)
    # This 125 is a real program exit, with a receipt and an effect.
    result = json.loads(capture("retry", "out"))
    assert not result["duplicate"] and result["outcome"]["code"] == 125
    assert call(*fresh, code=125) == dict(result, duplicate=True)
    assert (root / "starts").read_text() == "ran\n"


def self_wait():
    # Re-enter the live foreground request with three free slots and
    # an outer deadline shorter than the capacity grace.
    (root / "self.sh").write_text("""
[ -z "$REENTERED" ] || exit 99
export REENTERED=1
exec "$BLUSH" --json --id self --timeout-ms 750 run -- sh self.sh
""")
    args = ("--id", "self", "--timeout-ms", "750", "run", "--", "sh", "self.sh")
    original = call(*args, code=125)
    refused("self", "nested_self_wait")
    assert not capture("self", "out")
    assert call(*args, code=125) == dict(original, duplicate=True)


with tempfile.TemporaryDirectory() as directory, ExitStack() as children:
    root = Path(directory)
    env = dict(PATH=os.environ["PATH"], HOME=directory, BLUSH_HOME=str(root / "state"),
               BLUSH_AS="builder", BLUSH=str(binary))
    options = dict(cwd=root, env=env, stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        saturated()
        self_wait()
        assert all(job["phase"] == "Done" for job in call("jobs"))
    finally:
        for job in call("jobs"):
            if job["phase"] in ("Running", "Queued", "Cancelling"):
                call("cancel", str(job["id"]))
        until(lambda: all(job["phase"] in ("Done", "Cancelled", "Unknown") for job in call("jobs")))

print("Nested capacity, pending and self waits, detached recovery and keyed retries passed.")
