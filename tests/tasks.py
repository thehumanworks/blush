"""Rejoin a durable task using just the name from a different terminal."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="a", cwd=None, code=0, error=None, raw=False):
    p = subprocess.run([binary, *([] if raw else ["--json"]), *args],
                       cwd=cwd or root, env=dict(os.environ, BLUSH_AS=who, BLUSH_HOME=str(home)),
                       input=b"", capture_output=True, timeout=15)
    if error:
        assert not p.stdout and p.returncode == 1, p
        assert json.loads(p.stderr)["error"] == error, p
        return
    assert p.returncode == code and not p.stderr, p
    return p.stdout if raw else json.loads(p.stdout)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    # Reject typos before opening storage, particularly missing separators.
    for args in (["task"], ["task", "test", "make"], ["task", "x", "--"],
                 ["task", "x", "--wait"], ["task", "x", "--wait", "--"],
                 ["task", "x", "--wait", "touch", "ran"], ["task", "x", "wait", "--", "touch", "ran"],
                 ["task", "x", "out", "extraneous"], ["tasks", "two", "keys"],
                 ["--id", "other", "task", "x", "--", "touch", "ran"],
                 ["--timeout-ms", "10", "task", "x", "wait"]):
        call(*args, error="task_usage")
    call("task", "a/b", "--", "touch", "ran", error="invalid_label")
    call("--private", "task", "x", "--", "touch", "ran", error="private_job_only")
    call("--rows", "task", "x", "--", "touch", "ran", error="rows_require_json_job")
    assert not list(root.iterdir())
    assert call("describe", "task")["kind"] == "builtin"
    assert call("tasks") == dict(tasks=[], next=None, more=False)
    # Race first use of a nested home. Even the parent is missing here.
    home = root / "team" / "project" / "state"
    # Repeated launches by several sessions have a single effect. Shell
    # metacharacters, whitespace, empty values and newlines are data.
    words = ["--wait", "", "$(touch ran)", "secret a b", ";", "a\nb", "--", "雪"]
    launch = ["task", "42", "--", sys.executable, "-c", """
import json, sys
with open('count', 'ab') as f:
    f.write(b'.')
print(json.dumps(sys.argv[1:]))
sys.stderr.buffer.write(b'bad\\x00\\xff')
sys.exit(17)
""", *words]
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda _: call(*launch), range(4)))
    job = reports[0]["id"]
    assert {r["id"] for r in reports} == {job} and job != 42
    assert sum(not r["duplicate"] for r in reports) == 1
    done = call("task", "42", "wait", cwd=home, code=17)
    assert done == call("inspect", "--id", "42") == call("task", "42")
    assert (root / "count").read_bytes() == b"." and not (root / "ran").exists()
    assert json.loads(call("task", "42", "out", raw=True)) == words
    assert call("task", "42", "err", raw=True) == b"bad\0\xff"
    assert base64.b64decode(call("task", "42", "err")["base64"]) == b"bad\0\xff"
    call(*launch, cwd=home, error="request_conflict")
    call(*launch, "b", error="request_conflict")
    call("task", "42", "cancel", who="aa", error="request_not_found")
    assert call("task", "42", "cancel") == done
    single = call("--id", "42", "run", "--", "printf", "true", who="aa")
    assert call("--rows", "task", "42", "wait", who="aa")["out"]["rows"] == [True]
    assert call("tasks", who="aa")["tasks"][0]["job"]["id"] == single["id"] != job
    slow = call("task", "slow", "--", "sleep", "30")
    deadline = time.monotonic() + 6
    while call("task", "slow")["phase"] != "Running":
        assert time.monotonic() < deadline
        time.sleep(.01)
    watcher = subprocess.Popen([binary, "--json", "task", "slow", "wait"], cwd=root,
                               env=dict(os.environ, BLUSH_AS="a", BLUSH_HOME=str(home)),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        registered(watcher, home)
        call("task", "slow", "cancel")
        stopped = finish(watcher, 130)
        assert stopped["phase"] == "Cancelled" and stopped["id"] == slow["id"]
        assert call("task", "slow", "wait", code=130) == stopped
    finally:
        if watcher.poll() is None:
            watcher.kill()
            watcher.wait()
    # Read keys admitted by other interfaces. Check range boundaries and
    # adjacent owner labels on both sides of the '/' delimiter.
    for owner in ["a-", "a.", "a0", "a_", "A", "a.Z"]:
        call("--id", "other", "run", "--", "true", who=owner)
    keys = ["a" * n for n in range(1, 32)] + ["-", "0", "Z", "--", "a-", "a.a", "a0", "a_"]
    for key in keys:
        call("--id", key, "run", "--", "true")
    result = []
    page = call("tasks")
    while True:
        assert "secret" not in json.dumps(page)
        result += [item["key"] for item in page["tasks"]]
        assert all(item["job"]["owner"] == "a" for item in page["tasks"])
        if not page["more"]:
            assert page["next"] is None
            break
        assert len(page["tasks"]) == 16 and result[-1] == page["next"]
        page = call("tasks", page["next"])
    assert result == sorted(keys + ["42", "slow"])
    assert not call("tasks", "z")["tasks"]
    assert call("task", "--")["phase"] == "Done"
    for n in range(30):
        call("run", "--", "true")
    call("task", "42", "err", raw=True, error="expired")
    stale = call("await", "0", "task:42:err:0")
    assert stale["output"]["state"] == "expired" and stale["next"] == []
    assert call(*launch)["id"] == job and (root / "count").read_bytes() == b"."

    # Hold two workers at the same gate. Leave stdin open until the workers
    # have seen EOF and started writing to their saved streams.
    check = root / "check.py"
    check.write_text("""
import fcntl, json, sys
assert sys.stdin.buffer.read() == b''
print(json.dumps(sys.argv[1:]), flush=True)
with open('gate') as gate:
    fcntl.flock(gate, fcntl.LOCK_SH)
with open('effects', 'a') as f:
    print(sys.argv[1], file=f)
sys.exit(19)
""")

    def submit(key):
        proc = clients.enter_context(subprocess.Popen(
            [binary, "--json", "task", key, "--wait", "--", sys.executable, check, key, *words],
            cwd=root, env=dict(os.environ, BLUSH_AS="a", BLUSH_HOME=str(home)),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
        clients.callback(proc.kill)
        return registered(proc, home)

    with ExitStack() as clients:
        with (root / "gate").open("wb") as gate:
            fcntl.flock(gate, fcntl.LOCK_EX)
            first = submit("--wait")
            lost = submit("lost")
            for key in ("--wait", "lost"):
                job = call("task", key)["id"]
                page = call("output", "--wait", "5000", str(job))
                assert page["state"] == "live" and page["next"] > 0
            lost.kill()
            lost.wait(timeout=5)
            retry = submit("lost")
            argv = [sys.executable, check, "--wait", *words]
            live = call("task", "--wait", "--", *argv)
            assert live["duplicate"] and live["phase"] == "Running"
            call("task", "--wait", "--wait", "--", *argv, "extra", error="request_conflict")
        done = finish(first, 19)
        assert done["id"] == live["id"] and not done["duplicate"]
        assert done == call("task", "--wait", "wait", code=19)
        assert finish(retry, 19) == dict(call("task", "lost", "wait", code=19), duplicate=True)
    check.write_text("raise SystemExit(0)\n")
    assert call("task", "--wait", "--wait", "--", *argv, code=19) == dict(done, duplicate=True)
    assert json.loads(call("task", "--wait", "out", raw=True)) == ["--wait", *words]
    assert sorted((root / "effects").read_text().splitlines()) == ["--wait", "lost"]
    line = "b --json --rows --timeout-ms 2000 task rows --wait -- printf '[7]'"
    report = json.loads(call("--native", "-c", line, raw=True))
    assert report["out"]["rows"] == [[7]]
    assert call("--rows", "task", "rows", "wait") == report

    # A traversable directory need not be readable for a directory sync.
    # Stop before admitting work. Once initialized, reads need only search.
    outer = root / "outer"
    home = outer / "nested" / "state"
    home.mkdir(parents=True, mode=0o700)
    attempt = ["task", "publish", "--", "sh", "-c", "printf + >> effect"]
    outer.chmod(0o111)
    try:
        if not os.access(outer, os.R_OK):
            call(*attempt, error="store_error: Error.Io")
            assert not (home / "mail-v1" / "CURRENT").exists()
            assert not (root / "effect").exists()
    finally:
        outer.chmod(0o700)
    accepted = call(*attempt)
    assert call("task", "publish", "wait")["id"] == accepted["id"]
    outer.chmod(0o111)
    try:
        assert call(*attempt)["duplicate"] and (root / "effect").read_bytes() == b"+"
    finally:
        outer.chmod(0o700)

print("Concurrent first launch, task recovery, lossless arguments and retention passed.")
