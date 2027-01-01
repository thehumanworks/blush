"""Black-box tests. Every request opens a new shell. No fixture needs a network."""
import base64
import fcntl
import json
import os
import random
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from waiting import registered
from results import validator

BIN = str(Path(sys.argv[1]).resolve())


def run(*args, who="lead", code=0, raw=False, cwd=None, input=b"", discard=False):
    result = subprocess.run(
        [BIN, *([] if raw else ["--json"]), *map(str, args)],
        cwd=cwd, input=input, timeout=12,
        env=dict(os.environ, BLUSH_AS=who, BLUSH_HOME=str(home)),
        stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != code:
        raise AssertionError((args, result.returncode, result.stdout and result.stdout[:250], result.stderr[:250]))
    if raw or discard:
        return result
    return json.loads(result.stdout or result.stderr)


def wait_for(predicate):
    end = time.monotonic() + 6
    while time.monotonic() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("timed out waiting for fixture")


def page(job, offset=0, limit=4096, stream="out", who="lead"):
    record = run("output", job, stream, offset, limit, who=who)
    data = base64.b64decode(record["base64"], validate=True)
    assert len(data) <= limit and record["next"] == offset + len(data)
    return record, data


def pipeline():
    line = run("parse", "%41.err | @lin 'review'")
    assert line["line"]["stages"] == [["%41.err"], ["@lin", "review"]]
    assert line["line"]["words"][1][0]["kind"] == "Peer"
    issue = run("parse", "猫 |", code=1)["diagnostic"]
    assert (issue["start"], issue["end"], issue["incomplete"]) == (4, 5, True)
    assert not home.exists()
    literal = ["", "a b", "x\ny", ";", "$(exit 1)", "*", '"quoted"', "☃"]
    result = run("run", "--", "printf", "<%s>", *literal, raw=True)
    assert result.stdout.decode() == "".join(f"<{s}>" for s in literal)
    assert run("--native", "-c", "cat | cat", raw=True, input=b"\xff\0abc").stdout == b"\xff\0abc"
    early = run("--native", "-c", "yes | head -c 1")["outcome"]
    assert early["stages"][0] == {"kind": "signal", "value": 13}
    assert early["stdout_bytes"] == 1
    failure = run("--native", "-c", "printf x | sh -c 'cat; exit 17' | cat", code=17)["outcome"]
    assert [s["value"] for s in failure["stages"]] == [0, 17, 0]
    missing = run("run", "--", "./no-blush-executable", code=127)["outcome"]
    assert missing["reason"] == missing["stages"][0]["kind"] == "launch_error"
    assert run("run", "--", "sh", "-c", "exit 127", code=127)["outcome"]["reason"] == "finished"
    assert run("--timeout-ms", "80", "--native", "-c", "sleep 10 | cat", code=124)["outcome"]["reason"] == "timeout"
    # Deadline must still fire if the caller never drains the echo pipe.
    proc = subprocess.Popen(
        [BIN, "--private", "--timeout-ms", "100", "run", "--", "yes"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        assert proc.wait(timeout=3) == 124
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
    # A closed reader on an unused stream cannot kill a silent command.
    silent = subprocess.Popen([BIN, "--private", "run", "--", "sleep", ".15"],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(.05)
    silent.stdout.close()
    assert silent.wait(timeout=2) == 0, silent.stderr.read()
    silent.stderr.close()
    before = run("jobs")
    assert run("--private", "--native", "-c", "printf ephemeral", raw=True).stdout == b"ephemeral"
    assert run("jobs") == before
    script = root / "file.blush"
    script.write_text("touch unexpected\necho |\n")
    assert run("script", script, code=1, cwd=root)["error"] == "trailing_pipe"
    script.write_text("touch unexpected\necho left | jobs\n")
    assert run("script", script, code=1, cwd=root)["error"] == "standalone_builtin"
    assert not (root / "unexpected").exists()
    (root / "two words").mkdir()
    script.write_text("# comment\ncd 'two words'\npwd | cat\nprintf 'ok'\n")
    assert run("script", script, cwd=root, raw=True).stdout == f"{root}/two words\nok".encode()
    assert run("--native", "-c", "pwd", cwd=root, raw=True).stdout == f"{root}\n".encode()
    script.write_text("cd 'two words'\nprintenv PWD\n")
    assert run("--timeout-ms", 500, "script", script, cwd=root, raw=True).stdout == f"{root}/two words\n".encode()
    # Two foreground callers share the outcome, even while the first is active.
    args = ("--id", "busy", "run", "--", "sh", "-c", "sleep .3; exit 23")
    with ThreadPoolExecutor(max_workers=2) as pool:
        task = pool.submit(run, *args, code=23)
        wait_for(lambda: run("jobs")[0]["phase"] == "Running")
        retry = run(*args, code=23)
        first = task.result()
        assert first["id"] == retry["id"] and retry["duplicate"]
        assert first["outcome"] == retry["outcome"]
    trigger = root / "late"
    run("--timeout-ms", "5", "run", "--", "sh", "-c",
        'sleep .018; touch "$1"', "test", trigger, code=124)
    time.sleep(.03)
    assert not trigger.exists()


def saved_errors():
    silent = run("run", "--", "true")["id"]
    run("run", "--", "printf", "another job")
    missing = "./missing-blush-fixture"
    job = run("--native", "-c", f"{missing} private-argument &", cwd=root)["id"]
    done = run("wait", job, code=127)
    assert done["outcome"]["reason"] == "launch_error"
    assert done["program"] == missing
    before = run("jobs")
    assert before[0]["id"] == job and before[0]["reason"] == "launch_error"
    assert run("--native", "-c", f"%{job}") == run("inspect", job)
    assert run("--native", "-c", f"%{silent}")["program"] == "true"
    empty = run("--native", "-c", f"%{silent}.err", raw=True)
    assert (empty.stdout, empty.stderr) == (b"", b"")
    error = run("--native", "-c", f"%{job}.err", raw=True)
    assert not error.stderr and b"not found" in error.stdout and missing.encode() in error.stdout
    assert b"private-argument" not in error.stdout
    assert done["outcome"]["stderr_bytes"] == len(error.stdout)
    assert (home / f"run-{job}/err").stat().st_mode & 0o077 == 0
    record, data = page(job, stream="err")
    assert data == error.stdout and record["state"] == "eof"
    assert run("--native", "-c", f"%{job}.err") == record
    assert run("jobs") == before  # inspecting and reading cannot launch another process
    assert run("--native", "-c", f"%{job}.err | tail -n 20", raw=True).stdout == data
    assert run("--native", "-c", f"%{silent}.err | wc -c", raw=True).stdout.strip() == b"0"

    # A real exit 127 must preserve the program's own stderr byte for byte.
    actual = run("run", "--", "sh", "-c", "printf original >&2; exit 127", code=127)
    assert actual["outcome"]["reason"] == "finished"
    assert run("--native", "-c", f"%{actual['id']}.err", raw=True).stdout == b"original"
    later = run("--native", "-c", f"printf x | {missing} | cat", cwd=root, code=127)
    assert later["outcome"]["stages"][1]["kind"] == "launch_error"
    assert b"stage 2: ./missing-blush-fixture" in page(later["id"], stream="err")[1]
    large = run("run", "--", "head", "-c", 150000, "/dev/zero")["id"]
    assert run("--native", "-c", f"%{large}.out", raw=True).stdout == bytes(150000)
    for flags in ([], ["--private"]):
        result = run(*flags, "run", "--", missing, code=127, raw=True, cwd=root)
        assert result.stderr.endswith(data) and not result.stdout
        # A disconnected diagnostic reader cannot change the exit code.
        reader, writer = os.pipe()
        os.close(reader)
        try:
            done = subprocess.run([BIN, *flags, "run", "--", missing], cwd=root,
                                  env=dict(os.environ, BLUSH_HOME=str(home)), stderr=writer, timeout=5)
            assert done.returncode == 127
        finally:
            os.close(writer)


def acceptance():
    # Both streams exceed a pipe buffer. A second shell finds a late failure,
    # follows the reference, and replies without copying megabytes of log.
    counter = root / "count"
    size = 2 * 1024 * 1024
    fixture = """
import os, sys, threading, time
with open(sys.argv[1], 'ab') as out:
    out.write(b'x')
time.sleep(.15)
def flood(fd):
    for _ in range(512):
        os.write(fd, bytes(range(256)) * 16)
t = threading.Thread(target=flood, args=(2,))
t.start()
flood(1)
t.join()
os.write(1, b'late failure\\n')
sys.exit(17)
"""
    args = ("--id", "compile", "start", "--", sys.executable, "-c", fixture, counter)
    run(*args, discard=True)
    job = run("home")["jobs"][0]["id"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for receipt in pool.map(lambda _: run(*args), range(6)):
            assert receipt["id"] == job and receipt["duplicate"]
    assert run("--id", "compile", "start", "--", "true", code=1)["error"] == "request_conflict"
    done = run("wait", job, code=17)
    assert done["phase"] == "Done" and done["outcome"]["stderr_bytes"] == size
    assert done["outcome"]["stdout_bytes"] == size + 13 and counter.read_bytes() == b"x"
    text = f"%{job}.out | @lin 'look at the end'"
    run("--id", "review", "--native", "-c", text, discard=True)
    assert run("--id", "review", "--native", "-c", text) == {"id": "review", "duplicate": True}
    assert run("home", who="lin")["pending"] == ["review"]
    body = run("read", "review", who="lin")["message"]["body"]
    assert body == {"job": job, "stream": "out", "note": "look at the end"}
    tail, data = page(job, size + 13 - 4096, who="lin")
    assert tail["state"] == "eof" and data.endswith(b"late failure\n")
    first, data = page(job, limit=64)
    assert data == bytes(range(64)) and first["state"] == "more"
    assert page(job, first["next"], 2)[1] == b"@A"
    assert run("--native", "-c", f"%{job}.out | tail -c 13", raw=True, who="lin").stdout == b"late failure\n"
    reply = ("reply", "review", "proof", json.dumps({"bytes": 4096, "offset": tail["offset"]}))
    run(*reply, who="lin", discard=True)
    assert run(*reply, who="lin")["duplicate"]
    assert run("inbox")["messages"][0]["reply_to"] == "review"
    ref = run("--native", "-c", text)["id"]
    assert run("--native", "-c", text) == {"id": ref, "duplicate": True}
    assert run("--native", "-c", text, who="pat")["id"] != ref
    assert run("--native", "-c", text.replace("end", "start"))["id"] != ref
    assert counter.read_bytes() == b"x"
    rng = random.Random(41)
    for _ in range(12):
        offset, limit = rng.randrange(size + 1), rng.randrange(1, 65537)
        record, data = page(job, offset, limit, "err")
        expect = min(limit, size - offset)
        assert data == (bytes(range(256)) * 257)[offset % 256:offset % 256 + expect]
        assert record["state"] == ("eof" if offset + expect == size else "more")
    big = run("run", "--", "head", "-c", 9 << 20, "/dev/zero")
    assert big["out"]["state"] == "gap" and big["err"]["state"] == "eof"
    assert run("output", "--wait", 3000, big["id"], "out", 8 << 20)["state"] == "gap"
    cap = 8 << 20
    last, data = page(big["id"], cap - 8)
    assert last["state"] == "gap" and data == bytes(8) and last["total"] == 9 << 20
    assert run("--native", "-c", f"%{big['id']}.out | cat", code=1)["error"] == "incomplete_stream"
    assert page(big["id"], cap)[1] == b""
    assert last["tail_offset"] == (9 << 20) - 65536
    assert page(big["id"], last["tail_offset"], 65536)[1] == bytes(65536)
    assert run("--native", "-c", f"%{big['id']}.out | @lin 'partial'")["capture"]["state"] == "gap"
    assert run("output", job, "out", 0, 65537, code=1)["error"] == "invalid_limit"


def queue_capacity(gate):
    def storage_view():
        # Queued workers briefly lock the store. The read-only preview
        # reports contention immediately, even while all slots stay full.
        result = subprocess.run(
            [BIN, "--json", "home", "--storage"], input=b"", capture_output=True, timeout=12,
            env=dict(os.environ, BLUSH_AS="new", BLUSH_HOME=str(home)),
        )
        if result.returncode == 1 and not result.stdout and json.loads(result.stderr)["error"] == "storage_busy":
            return None
        assert result.returncode == 0 and not result.stderr, result
        view = json.loads(result.stdout)
        assert view["initialized"], view
        return view

    validate = validator(run("describe", "result"))
    # Keep all four slots occupied through cancellation and replay,
    # independent of how quickly the host can create 16 workers.
    fcntl.flock(gate, fcntl.LOCK_EX)
    block = 'import fcntl, sys; gate = open(sys.argv[1]); fcntl.flock(gate, fcntl.LOCK_SH)'
    jobs = []
    try:
        for _ in range(4):
            jobs.append(run("start", "--", sys.executable, "-c", block, gate.name)["id"])
        wait_for(lambda: all(run("inspect", job)["phase"] == "Running" for job in jobs))
        assert run("inspect", jobs[0])["out"]["state"] == "live"
        # No launch reservation has been granted. Losing the submitter is
        # safely distinguishable from losing a supervisor after reservation.
        pending = subprocess.Popen(
            [BIN, "run", "--", "true"], env=dict(os.environ, BLUSH_HOME=str(home)),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            orphan = wait_for(lambda: next((j["id"] for j in run("jobs")
                               if j["program"] == "true" and j["phase"] == "Queued"), None))
        finally:
            pending.kill()
            pending.wait()
        assert run("wait", orphan, code=130)["phase"] == "Cancelled"
        marker = root / "cancelled"
        queued = run("--id", "cancelled", "start", "--", "touch", marker)["id"]
        assert run("inspect", queued)["phase"] == "Queued"
        assert run("cancel", queued)["phase"] == "Cancelled"
        assert run("wait", queued, code=130)["outcome"] is None
        assert run("jobs", "--history")["jobs"][0]["phase"] == "Cancelled"
        stopped = validate(run("--rows", "inspect", queued))
        assert stopped["err"]["state"] == "unavailable" and stopped["out"]["state"] == "unavailable"
        assert stopped["out"]["rows_state"] == "failed" and stopped["out"]["rows"] is None
        # The four live workers can briefly own the store. A zero budget
        # permits store_busy before await can observe the cancellation.
        assert validate(run("await", 3000, f"job:{queued}"), "wake")["code"] == 130
        assert page(queued)[0]["state"] == "unavailable"
        assert run("output", "--wait", 3000, queued)["state"] == "unavailable"
        for _ in range(16):
            jobs.append(run("start", "--", "touch", marker)["id"])
        assert set(jobs) <= {item["id"] for item in run("jobs")}
        assert run("start", "--", "true", code=1)["error"] == "queue_full"
        # Other identities share this queue. A refused task has no new
        # request binding or capture and cannot start at a later slot release.
        view = wait_for(storage_view)
        refused = run("task", "next", "--wait", "--", "touch", marker, who="new", code=1)
        assert refused["error"] == "queue_full" and "jobs" in refused["hint"]
        assert run("inspect", "--id", "next", who="new", code=1)["error"] == "request_not_found"
        assert wait_for(storage_view) == view
        assert set(jobs) <= {item["id"] for item in run("jobs", who="new")}
        # The key resolves even at capacity. A new launch has no free slot.
        replay = run("--json", "script", "-", marker, raw=True, code=130,
                     input=b"touch $1 & %saved --id cancelled\nwait %saved\n")
        duplicate, stopped = map(json.loads, replay.stdout.splitlines())
        assert stopped["id"] == queued and stopped["phase"] == "Cancelled"
        assert duplicate == dict(stopped, duplicate=True)
        # The home has no spare admission. Return an explicit empty
        # prefix. After one slot opens, only that prefix may be accepted.
        effects = root / "batch-effects"
        plan = json.dumps([dict(key=k, argv=["sh", "-c", 'echo "$0" >> "$1"', k, str(effects)])
                           for k in ["left", "right"]]).encode()
        full = run("batch", "pressure", "-", input=plan, code=75)
        assert full["state"] == "full" and full["admitted"] == 0
        assert run("batch", "pressure", code=1)["error"] == "batch_not_found"
        assert run("cancel", jobs.pop())["phase"] == "Cancelled"
        partial = run("batch", "pressure", "-", input=plan, code=75)
        assert partial["state"] == "full" and partial["admitted"] == 1
        assert partial["items"][1]["id"] is None and not effects.exists()
    finally:
        for job in reversed(jobs):
            run("cancel", job)
        for job in jobs:
            assert run("wait", job, code=130)["phase"] == "Cancelled"
    assert not marker.exists()
    resumed = run("batch", "pressure", "-", input=plan)
    assert resumed["state"] == "succeeded"
    assert resumed["items"][0]["id"] == partial["items"][0]["id"]
    assert sorted(effects.read_text().splitlines()) == ["left", "right"]


def supervisor_pid(pidfile):
    wait_for(lambda: pidfile.exists() and pidfile.read_text().strip())
    pid = int(pidfile.read_text())
    assert pid > 1
    if sys.platform == "darwin":
        executable = subprocess.check_output([os.environ["BLUSH_TEST_PROCESS"], str(pid), "path"], text=True)
        assert Path(executable.strip()).resolve() == Path(BIN)
    else:
        assert Path(f"/proc/{pid}/exe").resolve() == Path(BIN)
    return pid


def supervision():
    # Kill only the dedicated supervisor whose PID our fixture reported.
    pidfile = root / "supervisor"
    args = ("--id", "uncertain", "start", "--", sys.executable, "-c",
            "import os,sys,time; parent=os.getppid(); os.write(1,b'x'*11000); print(parent,file=open(sys.argv[1],'a')); "
            "end=time.monotonic()+10\nwhile os.getppid()==parent and time.monotonic()<end: time.sleep(.02)", pidfile)
    job = run(*args)["id"]
    wait_for(lambda: page(job)[0]["retained"] == 11000)
    pid = supervisor_pid(pidfile)
    cursor = run("home", "--cursor")["cursor"]
    # A lost lease has no corresponding WAL write to wake a sleeping reader.
    def listen(*args):
        return subprocess.Popen([BIN, "--json", *map(str, args)], stdin=subprocess.DEVNULL,
                                env=dict(os.environ, BLUSH_AS="lead", BLUSH_HOME=str(home)),
                                stdout=subprocess.PIPE)

    with listen("home", "--wait", cursor, 3000) as reader, listen("output", "--wait", 3000, job, "out", 11000) as stream, \
            listen("wait", "--any", 3000, job) as selected:
        registered(reader, home)
        registered(stream, home, watches=2)
        registered(selected, home)
        os.kill(pid, signal.SIGKILL)
        receipt = json.loads(selected.communicate(timeout=5)[0])
        assert selected.returncode == 125
        page_data = json.loads(reader.communicate(timeout=5)[0])
        assert json.loads(stream.communicate(timeout=5)[0])["state"] == "unknown"
        assert reader.returncode == stream.returncode == 0
        assert any(e["job"] == job and e["kind"] == "unknown" and e["sequence"] > cursor
                   for e in page_data["events"]), page_data
    lost = run("wait", job, code=125)
    assert receipt == lost
    assert lost["phase"] == "Unknown" and lost["outcome"] is None
    assert lost["failure_stage"] is None
    assert lost["out"]["state"] == lost["err"]["state"] == "unknown"
    assert run("jobs", "--history")["jobs"][0]["phase"] == "Unknown"
    assert page(job)[0]["state"] == "unknown"
    # Uncertain execution never turns into EOF, but a consumer must be
    # able to drain all retained bytes, even across multiple windows.
    pending = ["task:uncertain:out:0"]
    seen = bytearray()
    for offset in (0, 4096, 8192):
        wake = run("await", 0, *pending)
        assert wake["phase"] == "Unknown" and wake["code"] == 125
        assert wake["output"]["state"] == "unknown" and wake["output"]["offset"] == offset
        seen.extend(base64.b64decode(wake["output"]["base64"], validate=True))
        pending = wake["next"]
    assert seen == b"x" * 11000 and not pending
    again = run(*args)
    assert again["duplicate"] and again["id"] == job and again["phase"] == "Unknown"
    source = f"{shlex.quote(sys.executable)} -c $1 $2 & %saved --id uncertain\nwait %saved\n"
    replay = run("--json", "script", "-", *args[6:], input=source.encode(), raw=True, code=125)
    assert list(map(json.loads, replay.stdout.splitlines())) == [again, lost]
    assert pidfile.read_text().splitlines() == [str(pid)]

    # A missing lease cannot authorize the next item when this worker
    # may have left an external effect running in the only allowed slot.
    witness, marker = root / "batch-pid", root / "never"
    plan = root / "lost.json"
    plan.write_text(json.dumps([dict(key="first", argv=[*args[4:-1], str(witness)]),
                                dict(key="second", argv=["touch", str(marker)])]))
    command = ("batch", "lost", "--jobs", "1", str(plan))
    with subprocess.Popen([BIN, "--json", *command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          env=dict(os.environ, BLUSH_AS="lead", BLUSH_HOME=str(home))) as driver:
        try:
            pid = supervisor_pid(witness)
            os.kill(pid, signal.SIGKILL)
            lost = json.loads(driver.communicate(timeout=6)[0])
            assert driver.returncode == 3
        finally:
            if driver.poll() is None:
                driver.kill()
    assert lost["state"] == "unknown" and lost["admitted"] == 1
    assert lost["items"][0]["phase"] == "Unknown" and lost["items"][1]["id"] is None
    assert lost["items"][0]["code"] == 125 and lost["items"][0]["reason"] is None
    assert run(*command, code=3) == run("batch", "lost") == lost
    stopped = run("batch", "lost", "--cancel")
    assert stopped == dict(lost, state="stopped") == run(*command, code=130)
    assert witness.read_text().splitlines() == [str(pid)] and not marker.exists()


def retention():
    first = run("--id", "first", "run", "--", "printf", "first")["id"]
    second = run("run", "--", "head", "-c", 9 << 20, "/dev/zero")["id"]
    handoff = ("--id", "large", "--native", "-c", f"%{second}.out | @lin 'check tail'")
    assert run(*handoff)["capture"]["tail_offset"] == (9 << 20) - 65536
    suffix = home / f"run-{second}/out.tail"
    assert suffix.stat().st_size == 65536
    # The oldest capture is needed as stdin for the next admission.
    for _ in range(62):
        run("run", "--", "true")
    streams = run("complete", "--local", f"%{first}.")["items"]
    assert [s["value"] for s in streams] == [f"%{first}.out", f"%{first}.err"]
    derived = ("--id", "derived", "--native", "-c", f"%{first}.out | cat")
    assert run(*derived, raw=True).stdout == b"first"
    assert page(second)[0]["state"] == "expired" and not suffix.exists()
    repeated = run(*handoff)
    assert repeated["duplicate"] and repeated["capture"]["state"] == "expired"
    assert run("--native", "-c", f"%{second}.out | @bob new", code=1)["error"] == "expired"
    run("run", "--", "true")
    assert page(first)[0]["state"] == "expired"
    assert run("inspect", "--id", "first") == run("inspect", first)
    validate = validator(run("describe", "result"))
    assert validate(run("inspect", first))["out"] == {"ref": f"%{first}.out", "state": "expired"}
    assert not run("complete", "--local", f"%{first}.")["items"]
    assert run("output", "--wait", 3000, first)["state"] == "expired"
    assert run("wait", "--any", 0, first, second) == run("wait", first)
    assert run(*derived)["duplicate"]
    assert run("--native", "-c", f"%{first}.out | cat", code=1)["error"] == "expired"
    assert run("--id", "first", "run", "--", "printf", "first")["duplicate"]
    assert len(list(home.glob("run-*/out"))) == 64


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    pipeline()
    saved_errors()
    acceptance()
    with (root / "gate").open("wb") as gate:
        queue_capacity(gate)
    supervision()
    home = root / "retention"
    retention()
print("Pipelines, detached jobs, reference handoff, cancellation and lost-worker recovery passed.")
