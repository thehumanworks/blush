"""Swap in a distinct build while a detached supervisor owns the old job."""
import base64
from contextlib import ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from waiting import registered
from results import validator

old, new = [Path(p).resolve(strict=True) for p in sys.argv[1:3]]
assert old.read_bytes() != new.read_bytes()
installer = Path(sys.argv[4]) if len(sys.argv) > 4 else Path(__file__).resolve().parents[1] / "scripts/install"

with tempfile.TemporaryDirectory(prefix="blush upgrade ") as directory:
    root = Path(directory)
    prefix = root / "prefix"
    target = prefix / "bin/blush"
    home = root / "state"
    # Keep the installed program outside the checkout and the developer shell.
    env = dict(HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder", PATH=str(target.parent))

    def install(*args):
        subprocess.run([installer, "--prefix", prefix, *args], cwd=root, env=dict(env, PATH=os.environ["PATH"]),
                       check=True, timeout=10)

    def replace(binary):
        global installed
        install("--replace", binary)
        installed = binary

    def call(*args, binary=target, who="builder", code=0, source=None):
        p = subprocess.run([binary, "--json", *map(str, args)], cwd=root,
                           env=dict(env, BLUSH_AS=who), capture_output=True, input=source,
                           stdin=subprocess.DEVNULL if source is None else None, timeout=10)
        assert p.returncode == code, (args, p.returncode, p.stdout[:250], p.stderr[:250])
        return json.loads(p.stdout or p.stderr)

    def keyed(key, line, *args, binary=target, code=0):
        # Replays cross both upgrades and rollbacks at the same path. Select
        # the syntax of the installed build before submitting the request.
        build = installed if binary == target else binary
        command = ("--native", "-c") if build == new or old_version == "0.1.0-rc.8" else ("-c",)
        return call("--id", key, *command, line, *args, binary=binary, code=code)

    # Reproduce the shell-only receipt written by the previous installer.
    target.parent.mkdir(parents=True)
    shutil.copy(old, target)
    installed = old
    target.with_name(".blush.sha256").write_text(hashlib.sha256(old.read_bytes()).hexdigest() + "\n")
    old_version = call("--version")["version"]
    assert old_version == sys.argv[3]
    previous = call("describe", "inspect")
    link = call("describe", "inspect", binary=new)["result"]
    validate = validator(call(*link["describe"], binary=new))
    has_results = old_version in ("0.1.0-rc.7", "0.1.0-rc.8")
    if has_results:
        # Both builds advertise the schema. Validate the report against
        # the schema of the reader, allowing later builds to add fields.
        assert previous["result"] == link
        validate_old = validator(call(*previous["result"]["describe"]))
        task = ("--rows", "task", "carry.1", "--wait", "--", sys.executable, "-c",
                """with open("calls", "a") as log:
    log.write("+")
print('{"verified":true}')""")
        first = validate_old(call(*task))
        assert not first["duplicate"] and first["out"]["rows"] == [{"verified": True}]

        def recover_task(check):
            saved = check(call("--rows", "task", "carry.1"))
            assert saved["id"] == first["id"] and saved["out"] == first["out"]
            assert check(call(*task)) == dict(saved, duplicate=True)
            assert (root / "calls").read_bytes() == b"+"
    else:
        assert "result" not in previous

    legacy = old_version == "0.1.0-dev"
    worker = """
from pathlib import Path
import sys, time
with open("effects", "a") as log:
    log.write(sys.argv[1] + "\\n")
deadline = time.monotonic() + 30
while sys.argv[1] == "release-test" and not Path("finish").exists():
    assert time.monotonic() < deadline
    time.sleep(.02)
print('{"stage":"compile","code":17}', file=sys.stderr)
sys.exit(17)
"""
    errors = [b'{"stage":"compile","code":17}\n']
    report = root / "report"
    effects = root / "effects"
    effects.touch()

    def pipeline(key, mode, path=report):
        return (key, f"./python compile.py {key} | ./python report.py {mode} $1 &", path)

    (root / "python").symlink_to(sys.executable)
    submit = call if legacy else keyed
    if legacy:
        request = ["--id", "release-test", "start", "--", sys.executable, "-c", worker, "release-test"]
    else:
        (root / "compile.py").write_text(worker)
        (root / "report.py").write_text("""
import sys
sys.stdin.read()
print('{"stage":"report"}', file=sys.stderr)
print("built")
""")
        errors.append(b'{"stage":"report"}\n')
        report.write_text("prior\n")
        request = pipeline("release-test", ">>")

    def rejoin():
        # Recreate the old CLI plan from a new script. The local name is
        # deliberately absent from the original submission.
        line = f"{shlex.quote(sys.executable)} -c $1 release-test &" if legacy else request[1]
        source = f"{line} %build --id release-test\n".encode()
        return call("script", "-", worker if legacy else report, source=source)

    def verify(job, request, outcome, *binaries):
        assert outcome["stages"] == [dict(kind="exit", value=v) for v in ([17] if legacy else [17, 0])]
        assert outcome["stdout_bytes"] == 0 and outcome["stderr_bytes"] == sum(map(len, errors))
        # The development baseline did not publish per-stage counts.
        assert outcome["stage_stderr_bytes"] == ([] if legacy else list(map(len, errors)))
        for binary in binaries:
            receipt = submit(*request, binary=binary)
            assert receipt["duplicate"] and receipt["id"] == job
            viewed = call("inspect", job, binary=binary)["outcome"]
            assert receipt["outcome"] == viewed
            viewed.setdefault("stage_stderr_bytes", [])
            assert viewed == outcome
            if legacy and binary == old:
                continue
            for n, data in enumerate(errors, 1):
                page = call("stderr", job, n, binary=binary, who="reader")
                assert page == dict(id=job, stage=n, offset=0, total=len(data), truncated=False,
                                    base64=base64.b64encode(data).decode())

    if legacy:
        body = {"status": "building"}
        handoff = ["send", "reader", "before", json.dumps(body)]
    else:
        # Publish a complete capture before starting the live upgrade.
        saved_request = pipeline("saved", ">>", "saved-report")
        saved = keyed(*saved_request)["id"]
        saved_outcome = call("wait", saved, code=17)["outcome"]
        verify(saved, saved_request, saved_outcome, target)
        body = dict(job=saved, stream="err", note="Review failure")
        handoff = ("before", f"%{saved}.err | @reader 'Review failure'")

    compiler_handoff = has_results or old_version == "0.1.0-rc.6"
    if compiler_handoff:
        # Leave an actual compiler diagnostic pending through both swaps.
        clang = shutil.which("clang")
        assert clang
        (root / "prepare.py").write_text("""
from pathlib import Path
with open("launches", "a") as log:
    log.write("x")
print(Path("main.c").read_text())
""")
        source_file = root / "main.c"
        source_file.write_text("int main(void) { return MISSING; }")
        build = f"./python prepare.py | {shlex.quote(clang)} -x c -S -emit-llvm -o - -"
        broken = ("broken", build)
        failed = keyed(*broken, code=1)
        assert failed["failure_stage"] == 2 and not failed["duplicate"]
        invocation = call("invocation", "--id", "broken")
        assert invocation["id"] == failed["id"] and invocation["stages"] == [
            ["./python", "prepare.py"], [clang, "-x", "c", "-S", "-emit-llvm", "-o", "-", "-"]]
        diagnostic = call("stderr", failed["id"], 2)
        assert b"MISSING" in base64.b64decode(diagnostic["base64"]) and not diagnostic["truncated"]
        send = ("send-stderr", "reader", "compiler", failed["id"], 2)
        assert call(*send) == dict(id="compiler", duplicate=False)

        def check_compiler():
            assert keyed(*broken, code=1) == dict(failed, duplicate=True)
            assert call("invocation", "--id", "broken") == invocation
            assert call("stderr", failed["id"], 2) == diagnostic
            mail = call("read", "compiler", who="reader")
            assert mail["pending"] and mail["message"]["body"] == diagnostic
            assert mail["message"]["stage_stderr"] == dict(job=failed["id"], stage=2)
            assert call(*send) == dict(id="compiler", duplicate=True)
            assert call(*send[:-1], 1, code=1)["error"] == "id_conflict"
            assert call("read", "compiler", who="reader") == mail

    cursor = call("home", "--cursor")["cursor"]
    assert submit(*handoff) == dict(id="before", duplicate=False)
    job = submit(*request)["id"]
    try:
        deadline = time.monotonic() + 10
        while "release-test" not in effects.read_text().splitlines():
            assert time.monotonic() < deadline
            time.sleep(.02)
        replace(new)
        if sys.platform == "darwin" or "avx2" in Path("/proc/cpuinfo").read_text().split():
            assert call("web", "status")["browser"] == "ready"
        version = call("--version")["version"]
        assert version != old_version
        if has_results:
            recover_task(validate)
        if compiler_handoff:
            check_compiler()
        active = call("inspect", job)
        assert active["phase"] == "Running" and active["failure_stage"] is None
        assert call("wait", "--any", 0, job, code=1)["error"] == "wait_timeout"
        assert call("inspect", "--id", "release-test") == active
        assert call("task", "release-test") == active
        assert call("inspect", "--id", "release-test", who="reader", code=1)["error"] == "request_not_found"
        plan = call("invocation", "--id", "release-test")
        assert plan["id"] == job and plan["cwd"] == str(root.resolve()) and plan["background"]
        assert plan["source"] is None and not plan["jobs_snapshot"] and plan["history"] is None
        assert plan["stages"] == ([request[4:]] if legacy else [
            ["./python", "compile.py", "release-test"], ["./python", "report.py"]])
        assert plan["files"]["mode"] == ("" if legacy else "append")
        history = call("jobs", "--history")
        assert history["jobs"] == call("jobs", binary=old)
        assert history["jobs"][0]["id"] == job and history["next"] is None
        receipt = submit(*request)
        assert receipt["duplicate"] and receipt["id"] == job
        assert rejoin() == receipt
        before = call("read", "before", who="reader")
        assert before["pending"] and before["message"]["body"] == body
        if not legacy:
            verify(saved, saved_request, saved_outcome, target)
            assert call("inspect", saved)["failure_stage"] == 1
            assert (root / "saved-report").read_text() == "built\n"
        assert submit(*handoff) == dict(id="before", duplicate=True)
        call("reply", "before", "after", '{"status":"watching"}', who="reader")
    finally:
        (root / "finish").touch()
    result = validate(call("wait", job, code=17))
    assert rejoin() == dict(result, duplicate=True)
    assert call("wait", "--any", 0, job, code=17) == result
    assert call("inspect", "--id", "release-test") == result
    assert call("task", "release-test") == result
    assert call("invocation", job) == plan
    assert result["failure_stage"] == 1
    assert result["err"] == {"ref": f"%{job}.err", "state": "eof"}
    assert [s["stage"] for s in result["pipeline"]] == list(range(1, len(errors) + 1))
    verify(job, request, result["outcome"], target, old)
    for binary in [target, old]:
        assert call("read", "after", binary=binary)["message"]["body"] == {"status": "watching"}
        events = call("home", "--since", cursor, binary=binary)["events"]
        assert [(e["kind"], e["job"]) for e in events] == [
            ("sent", 0), ("queued", job), ("running", job), ("replied", 0), ("done", job),
        ]
    query = call("--native", "-c", f"%{job}.err | records get stage")
    assert query["outcome"]["code"] == 0
    stages = base64.b64decode(call("output", query["id"])["base64"]).splitlines()
    assert sorted(map(json.loads, stages)) == [json.loads(e)["stage"] for e in errors]
    assert effects.read_text().splitlines() == (["release-test"] if legacy else ["saved", "release-test"])

    # Rows are a read option. Both generations use the same job and bytes.
    prior = call("start", "--", sys.executable, "-c", "print(37)", binary=old)
    assert call("--rows", "wait", prior["id"])["out"]["rows"] == [37]
    current = call("--rows", "run", "--", sys.executable, "-c", "print(42)")
    assert current["out"]["rows"] == [42]
    assert call("output", current["id"], binary=old)["base64"] == "NDIK"

    if not legacy:
        # Changing only the mode or path must conflict in either direction.
        def conflicts(binary, key, mode, changed):
            for attempt in [pipeline(key, changed), pipeline(key, mode, "elsewhere")]:
                assert keyed(*attempt, binary=binary, code=1)["error"] == "request_conflict"
            assert not (root / "elsewhere").exists()

        conflicts(target, "release-test", ">>", ">")
        assert report.read_text() == "prior\nbuilt\n"
        request = pipeline("next", ">")
        next_job = call("script", "-", report, source=f"{request[1]} %next --id next\n".encode())["id"]
        next_result = call("wait", next_job, code=17, binary=old)
        assert report.read_text() == "built\n"
        # A second truncation could otherwise leave identical bytes.
        with report.open("a") as log:
            log.write("keep\n")
        verify(next_job, request, next_result["outcome"], target, old)
        conflicts(old, "next", ">", ">>")
        assert report.read_text() == "built\nkeep\n"
        assert effects.read_text().splitlines() == ["saved", "release-test", "next"]

        # RC.1 ignores new plan fields. It must still distinguish an
        # ordinary records pipeline from a query with the same filters.
        key = "jobs-snapshot"
        query = "jobs | records count"
        snapshot = keyed(key, query)
        assert snapshot["jobs_snapshot"] and keyed(key, query) == dict(snapshot, duplicate=True)
        assert keyed(key, "records count", binary=old, code=1)["error"] == "request_conflict"
        assert call("inspect", snapshot["id"])["jobs_snapshot"]

        # Force a nonempty continuation, then freeze its upper bound.
        for _ in range(17):
            newest = call("--native", "-c", "records count")
        boundary = newest["id"]
        page = call("jobs", "--history", boundary)
        assert page["more"] and page["next"]
        # Cancellation must preserve the original request identity even
        # when the older client predates snapshot queries.
        with ExitStack() as slots:
            for i in range(4):
                lock = slots.enter_context((home / f".slot-{i}.lock").open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            prior = boundary
            for key, command in [("cancel-query", query), ("cancel-page", f"jobs --history {boundary} | records count")]:
                request = ["--id", key, "--native", "-c", command]
                with subprocess.Popen([target, "--json", *request], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as pending:
                    try:
                        deadline = time.monotonic() + 5
                        while True:
                            latest = call("jobs")[0]
                            if latest["id"] > prior:
                                break
                            assert time.monotonic() < deadline
                            time.sleep(.01)
                        assert latest["phase"] == "Queued"
                        assert call("cancel", latest["id"], binary=old)["phase"] == "Cancelled"
                        out, err = pending.communicate(timeout=5)
                        assert pending.returncode == 130 and not err, (out, err)
                    finally:
                        pending.kill()
                cancelled = json.loads(out)
                assert cancelled["jobs_snapshot"] and cancelled["outcome"] is None
                admission = call("invocation", "--id", key)
                assert admission["jobs_snapshot"] and admission["id"] == cancelled["id"]
                assert admission["history"] == (dict(before=boundary) if key == "cancel-page" else None)
                assert call(*request, code=130) == dict(cancelled, duplicate=True)
                prior = cancelled["id"]
                if key == "cancel-page":
                    assert cancelled["history"] == dict(before=boundary, next=page["next"], more=True)
                    assert call(*request[:-1], query, code=1)["error"] == "request_conflict"

    # An old client can read and acknowledge the exact stage body without
    # understanding the new origin field. The immutable receipt survives.
    forward = ("send-stderr", "reader", "diagnostic", job, 1)
    preview = call("stderr", job, 1)
    assert call(*forward) == dict(id="diagnostic", duplicate=False)
    assert call("read", "diagnostic", binary=old, who="reader")["message"]["body"] == preview
    call("ack", "diagnostic", binary=old, who="reader")
    assert call(*forward) == dict(id="diagnostic", duplicate=True)
    delivered = call("read", "diagnostic")
    assert not delivered["pending"] and delivered["message"]["stage_stderr"] == dict(job=job, stage=1)

    # Older decoders accepted a lone surrogate and stored U+FFFD. That
    # stored value is all an upgraded reader can recover.
    legacy_body = ("send", "reader", "legacy-key", r'{"\ud800":1}')
    replacement = (*legacy_body[:-1], r'{"\ufffd":1}')
    if old_version in ("0.1.0-dev", "0.1.0-rc.1"):
        assert not call(*legacy_body, binary=old)["duplicate"]
    else:
        assert call(*legacy_body, binary=old, code=1)["error"] == "invalid_json"
        assert not call(*replacement, binary=old)["duplicate"]
    cursor = call("home", "--cursor")
    assert call(*legacy_body, code=1)["error"] == "invalid_json"
    assert call(*legacy_body[:-1], r'{"\ud801":1}', code=1)["error"] == "invalid_json"
    assert call("read", "legacy-key", who="reader")["message"]["body"] == {"\ufffd": 1}
    assert call(*replacement)["duplicate"]
    assert call("home", "--cursor") == cursor
    call("ack", "legacy-key", who="reader")
    assert not call("read", "legacy-key", binary=old)["pending"]

    # The stdin transport is new. Its jobs must be ordinary receipts that
    # remain readable even by a shell that only accepts script files.
    script_job = call("script", "-", "after upgrade", source=b"./python -c 'import sys; print(sys.argv[1])' $1\n")
    assert script_job["outcome"]["code"] == 0

    # Hold the installed script open until its executable has been replaced.
    def launch_after_swap(replacement, key, line):
        with subprocess.Popen([target, "--json", "--script-errors", "script", "-"], cwd=root, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as live:
            try:
                replace(replacement)
                source = f"{line} %late --id {key}\nwait %late\n".encode()
                out, err = live.communicate(source, timeout=10)
            finally:
                if live.poll() is None:
                    live.kill()
        assert live.returncode == 0 and not err, (live.returncode, out, err)
        launched, finished = map(json.loads, out.splitlines())
        assert not launched["duplicate"] and launched["id"] == finished["id"]
        return finished

    # The Linux baseline 787c3c0 predates records, so running its worker would fail.
    late = "./python -c 'print(42)' | records count &"
    # Roll back the executable with the current installer's full bundle.
    rollback = root / "blush"
    shutil.copy(old, rollback)
    for name in (".blush-browser", ".blush-browser-NOTICES.txt"):
        shutil.copy(new.with_name(name), root / name)
    finished = launch_after_swap(rollback, "after-rollback", late)
    assert base64.b64decode(call("output", finished["id"])["base64"]) == b"1\n"
    assert call("--version")["version"] == old_version
    if has_results:
        recover_task(validate_old)
    assert call("inspect", job)["outcome"]["code"] == 17
    assert call("read", "diagnostic", who="reader")["message"]["body"] == preview
    page = call("output", script_job["id"])
    assert base64.b64decode(page["base64"]) == b"after upgrade\n"
    if compiler_handoff:
        check_compiler()
        source_file.write_text("int main(void) { return 0; }")
        fixed = launch_after_swap(new, "fixed", build + " &")
        for binary in (target, old):
            assert keyed("fixed", build + " &", binary=binary) == dict(fixed, duplicate=True)
            assert keyed("fixed", build, binary=binary, code=1)["error"] == "request_conflict"
        output = call("output", fixed["id"])
        assert b"@main(" in base64.b64decode(output["base64"])
        assert call("output", fixed["id"], binary=old) == output
        check_compiler()
        assert (root / "launches").read_text() == "xx"
    else:
        replace(new)
    assert call("--version")["version"] == version
    if has_results:
        recover_task(validate)
    assert keyed("after-rollback", late) == dict(finished, duplicate=True)
    assert call("inspect", "--id", "release-test") == result
    assert call(*forward) == dict(id="diagnostic", duplicate=True)
    # A single write by the old client must wake the new reader, even
    # for versions that predate mailbox hints.
    with subprocess.Popen([target, "--json", "await", "30000", "mail:legacy-wake"], cwd=root,
                          env=dict(env, BLUSH_AS="reader"), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as reader:
        try:
            registered(reader, home)
            call("send", "reader", "legacy-wake", "true", binary=old)
            out, err = reader.communicate(timeout=6)
            assert not reader.returncode and not err, (out, err)
            assert json.loads(out)["message"] == "legacy-wake"
            assert call("read", "legacy-wake", who="reader")["pending"]
        finally:
            if reader.poll() is None:
                reader.kill()
    install("--remove")
    assert not target.exists() and call("inspect", job, binary=new)["outcome"] == result["outcome"]
    print(f"Live upgrade {old_version} to {version} passed with distinct builds and no repeated effects.")
