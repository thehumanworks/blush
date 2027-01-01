"""Two agents edit the same files independently, then exchange checked evidence."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from waiting import finish, registered

binary = Path(sys.argv[1]).resolve(strict=True)


def run(*args, cwd=None, code=0, env=None, data=None):
    p = subprocess.run(args, cwd=cwd or project, env=env or environment, input=data or b"",
                       capture_output=True, timeout=20)
    assert p.returncode == code, (args, p.returncode, p.stdout[:200], p.stderr[:200])
    return p.stdout


def git(*args, cwd=None, data=None):
    return run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
               *args, cwd=cwd, data=data)


def blush(*args, cell=None, error=None, code=0, cwd=None, who=None, without_team=False):
    prefix = [binary, "cell", "enter", cell, "--"] if cell else []
    env = dict(environment, BLUSH_AS=who or "owner")
    if who and cell:
        prefix.extend([binary, "join", who, "--"])
    if without_team:
        prefix.extend(["env", "-u", "BLUSH_TEAM_HOME"])
    p = subprocess.run([*prefix, binary, "--json", *map(str, args)], cwd=cwd or project, env=env,
                       input=b"", capture_output=True, timeout=20)
    if error:
        assert p.returncode == 1 and not p.stdout and json.loads(p.stderr)["error"] == error, p
        return json.loads(p.stderr)
    assert p.returncode == code and not p.stderr, p
    return json.loads(p.stdout)


def submit(name):
    # Same program, task key, job number and paths in both cells.
    return blush("task", "check", "--", "bash", "-c", """
        echo "$BLUSH_CELL" >> line.txt
        echo "private-$BLUSH_CELL"
        printf 'failed-%s\\000\\377' "$BLUSH_CELL" >&2
        exit 17
    """, cell=name)


@contextmanager
def listening(local, *sources, ms=8000, busy=False):
    args = [binary, "cell", "enter", "lin", "--", binary, "--json", "await", str(ms), *sources]
    with subprocess.Popen(args, cwd=project, env=environment, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as reader:
        try:
            # The team watch arms first. When the local store is locked
            # the second queue cannot exist yet.
            yield registered(reader, home if busy else local, readers=1 if busy else 2)
        finally:
            if reader.poll() is None:
                reader.kill()


def wait_in_cell():
    gate = root / "gate"
    os.mkfifo(gate)
    local = Path(run(binary, "cell", "enter", "lin", "--", "printenv", "BLUSH_HOME").decode().strip())
    program = """
import os, sys
with open(sys.argv[1], 'rb', buffering=0) as gate:
    with open(sys.argv[2], 'ab') as log:
        log.write(b'+')
    os.write(1, b'R')
    while gate.read(1):
        os.write(2, b'#')
sys.exit(23)
"""
    effects = root / "effects"
    task = ("--timeout-ms", "30000", "task", "probe", "--", sys.executable, "-c", program, gate, effects)
    with os.fdopen(os.open(gate, os.O_RDWR), "wb", buffering=0) as pipe:
        job = blush(*task, cell="lin")["id"]
        assert blush("output", "--wait", 8000, job, "out", cell="lin")["base64"] == "Ug=="
        sources = ["team:answer", "task:probe:err:0", "mail:answer", "task:probe"]
        with listening(local, *sources) as lost, listening(local, *sources) as second:
            lost.kill()
            lost.wait()
            pipe.write(b"+")
            first = finish(second)
        assert first["source"] == sources[1] and first["output"]["base64"] == "Iw=="
        assert blush(*task, cell="lin")["duplicate"]
        assert blush("await", 0, *sources, cell="lin") == first
        with listening(local, *first["next"]) as reader:
            blush("team", "send", "@lin", "answer", "1", cell="Lin")
            team = finish(reader)
        assert team["source"] == "team:answer" and team["pending"]
        with listening(local, *team["next"], "team:other") as reader:
            blush("send", "@lin", "answer", "2", cell="lin")
            assert finish(reader)["source"] == "mail:answer"
        assert blush("await", 0, *sources, cell="lin") == team | {"next": sources[1:]}
        assert blush("await", 0, "mail:answer", "team", cell="lin")["source"] == "mail:answer"
        assert blush("await", 0, "team", "mail", cell="lin")["source"] == "team"
        # Losing team routing would silently ack the local "answer" instead.
        token = blush("home", "--scope", cell="lin")["scope"]
        guarded = ("--native", "-c", "b home --expect $1 && team ack answer", token)
        blush(*guarded, cell="lin", without_team=True, error="scope_mismatch")
        fallback = blush("team", "read", "answer", cell="lin", without_team=True)
        assert fallback["pending"] and fallback["message"]["body"] == 2
        assert blush(*guarded, cell="lin") == dict(id="answer", duplicate=False)
        assert not blush("await", 0, "team:answer", "mail", cell="lin")["pending"]
        assert blush("read", "answer", cell="lin")["pending"]
        assert blush("await", 0, "team:answer", who="lin")["message"] == "answer"
        blush("await", 0, "team:answer", "task:other", cell="lin", error="request_not_found")
        pending = ["task:probe:err:1", "team:waiting"]
        with (local / ".mail-v1.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            assert not blush("await", 1000, "team:answer", cell="lin")["pending"]
            with listening(local, *pending, ms=300, busy=True) as reader:
                assert finish(reader, 1)["error"] == "store_busy"
            with listening(local, "team:late", *pending, ms=500, busy=True) as reader:
                # Stop the reader between the two observations. A team
                # writer must proceed while the local lock is held. When
                # resumed past its deadline, the reader owes a final check.
                reader.send_signal(signal.SIGSTOP)
                assert os.WIFSTOPPED(os.waitpid(reader.pid, os.WUNTRACED)[1])
                blush("team", "send", "@lin", "late", "42", cell="Lin")
                fcntl.flock(lock, fcntl.LOCK_UN)
                time.sleep(.55)
                reader.send_signal(signal.SIGCONT)
                late = finish(reader)
                assert late["source"] == "team:late" and late["next"] == pending
        assert blush("await", 20, *pending, cell="lin", code=124)["next"] == pending
        for store in (home / "mail-v1", local / "mail-v1"):
            with listening(local, *pending) as reader:
                moved = store.rename(root / "moved")
                try:
                    assert finish(reader, 1)["error"] == "watch_unavailable"
                    assert not store.exists()
                finally:
                    moved.rename(store)
    assert blush("await", 8000, "team:waiting", "task:probe", cell="lin")["code"] == 23
    assert effects.read_bytes() == b"+"


with tempfile.TemporaryDirectory(prefix="blush cells ") as directory:
    root = Path(directory).resolve()
    project, home = root / "repo $(false)", root / "state dir"
    project.mkdir()
    environment = dict(HOME=str(root), PATH=os.environ["PATH"], BLUSH_HOME=str(home),
                       GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    git("init", "-q")
    (project / ".gitattributes").write_text("* text=auto eol=lf\n")
    (project / "line.txt").write_text("base\n")
    (project / "a file").write_text("original\n")
    (project / "sub").mkdir()
    (project / "sub/old").write_text("remove me\n")
    git("add", ".")
    git("commit", "-qm", "first")
    git("commit", "-qm", "second", "--allow-empty")
    git("checkout", "--detach", "-q")
    head = git("rev-parse", "HEAD").decode().strip()

    for bad in ("", "a/b", "..", ".", "-x", "@../out"):
        blush("cell", "new", bad, error="invalid_cell_name" if bad in ("..", ".", "-x") else "invalid_label")
    (project / "private").write_text("uncommitted")
    blush("cell", "new", "clean", error="cell_dirty")
    deliberate = blush("cell", "new", "clean", "--head")
    assert deliberate["head_only"] and not (Path(deliberate["work"]) / "private").exists()
    (project / "private").unlink()
    git("update-index", "--assume-unchanged", "a file")
    blush("cell", "new", "hidden", error="cell_index_incomplete")
    git("update-index", "--no-assume-unchanged", "a file")

    # A kill during setup must release the name. Hold the real base lock
    # to stop the creator after it has taken the per-name reservation.
    parent = home / "cells-v1"
    with (parent / f".base-{head}.lock").open("ab") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        with subprocess.Popen([binary, "cell", "new", "same"], cwd=project, env=environment) as pending:
            try:
                lock = parent / ("." + b"same".hex() + ".lock")
                deadline = time.monotonic() + 8
                while pending.poll() is None and time.monotonic() < deadline:
                    if lock.exists():
                        with lock.open("rb") as reservation:
                            try:
                                fcntl.flock(reservation, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            except BlockingIOError:
                                break
                    time.sleep(.005)
                else:
                    raise AssertionError("cell reservation not observed")
            finally:
                if pending.poll() is None:
                    pending.kill()
    blush("cell", "show", "same", error="cell_not_found")

    with ThreadPoolExecutor(max_workers=2) as pool:
        def create(name):
            return subprocess.run([binary, "--json", "cell", "new", name],
                                  cwd=project / "sub", env=environment, capture_output=True, timeout=20)
        race = list(pool.map(create, ("same", "same")))
        assert sorted(p.returncode for p in race) == [0, 1], race
        assert json.loads(next(p.stderr for p in race if p.returncode))["error"] == "cell_exists"
        members = ("Lin", "lin")
        cells = {name: json.loads(p.stdout) for name, p in zip(members, pool.map(create, members))}
        assert len({c["instance"] for c in cells.values()}) == 2
        for c in cells.values():
            work = Path(c["work"])
            assert c["source"] == str(project) and c["base"] == head
            assert git("rev-list", "--count", "HEAD", cwd=work) == b"1\n"
            assert not git("remote", cwd=work)
            assert not (work / ".git/objects/info/alternates").exists()
            assert all(p.stat().st_nlink == 1 for p in work.rglob("*") if p.is_file())
        jobs = list(pool.map(submit, members))
        assert [job["id"] for job in jobs] == [1, 1]
        for name in members:
            assert blush("task", "check", "wait", cell=name, code=17)["failure_stage"] == 1
            assert submit(name)["duplicate"]
            assert run(binary, "cell", "enter", name, "--", binary, "task", "check", "out") == f"private-{name}\n".encode()
        assert not blush("jobs") and not git("status", "--porcelain")
        send = ("team", "send-stderr", "@lin", "failure", "task:check", "failure")
        replies = list(pool.map(lambda args: blush(*args, cell="Lin"), [send, (*send[:4], 1, 1)]))
        assert sum(not r["duplicate"] for r in replies) == 1
    assert blush("await", 0, "mail:failure", cell="lin", code=124)["state"] == "timeout"
    assert blush("team", "await", 0, "mail:failure", cell="lin")["pending"]
    # A hidden letter and a missing ID get the same advice. Only the recipient can ack.
    direct = blush("read", "failure", cell="lin", error="not_found")
    assert "team read ID" in direct["hint"]
    hidden = blush("team", "read", "failure", cell="lin", who="guest", error="not_found")
    assert hidden == blush("team", "read", "absent", cell="lin", who="guest", error="not_found")
    denied = blush("team", "ack", "failure", cell="Lin", error="not_in_inbox")
    assert denied == blush("team", "ack", "absent", cell="Lin", error="not_in_inbox")
    assert "recipient" in denied["hint"] and "team inbox" in denied["hint"]
    origin = blush("team", "read", "failure", cell="lin")["message"]["stage_stderr"]
    assert origin == dict(job=1, stage=1, cell="Lin", base=head, instance=cells["Lin"]["instance"])
    # Even adopting the same sender label cannot convert a different
    # cell's job 1 into a replay of this message.
    blush("team", "send-stderr", "@lin", "failure", 1, 1, cell="lin", who="Lin", error="id_conflict")
    blush("team", "send-stderr", "@lin", "other", 1, "failure", cell="lin", who="Lin", error="job_not_found")
    blush("team", "await", 0, "job:1", cell="lin", error="team_usage")
    blush("team", "reply", "failure", "confirmed", "true", cell="lin")
    assert not blush("team", "read", "failure", cell="lin")["pending"]
    assert blush(*send, cell="Lin")["duplicate"]
    assert run(binary, "cell", "enter", "lin", "--", binary, "team", "read", "failure", "stderr") == b"failed-Lin\0\xff"
    assert blush("team", "read", "confirmed", cell="Lin")["message"]["reply_to"] == "failure"
    # Two local job 1s and a shared ID. Only the requested bytes cross
    # homes and a retry cannot substitute another stream, stage or cell.
    copied = ("team", "send-output", "@lin", "result", "task:check", "err")
    assert not blush(*copied, cell="Lin")["duplicate"]
    assert blush("team", "await", 0, "mail:result", cell="lin")["pending"]
    message = blush("team", "read", "result", cell="lin")["message"]
    assert message["output"] == dict(job=1, stream="err", cell="Lin", base=head, instance=cells["Lin"]["instance"])
    assert message["stage_stderr"] is None and message["body"]["state"] == "eof"
    assert run(binary, "cell", "enter", "lin", "--", binary, "team", "read", "result", "err") == b"failed-Lin\0\xff"
    blush("team", "read", "result", "stderr", cell="lin", error="no_attachment")
    blush("team", "send-output", "lin", "result", 1, "out", cell="Lin", error="id_conflict")
    blush("team", "send-stderr", "lin", "result", 1, 1, cell="Lin", error="id_conflict")
    blush("team", "send-output", "lin", "result", 1, "err", cell="lin", who="Lin", error="id_conflict")
    blush("team", "ack", "result", cell="lin")
    assert blush("team", "send-output", "lin", "result", 1, "err", cell="Lin")["duplicate"]
    assert not blush("team", "read", "result", cell="lin")["pending"]

    # Both cells have a local job 1. Generate independent team copies
    # concurrently. Only the original source can replay a returned ID.
    with ThreadPoolExecutor(max_workers=4) as pool:
        copies = [(send, "stage_stderr", origin), (copied, "output", message["output"])] * 2
        deliveries = [pool.submit(blush, *args[:3], "+check", *args[4:], cell="Lin") for args, _, _ in copies]
        keys = [future.result()["id"] for future in deliveries]
    assert len(set(keys)) == len(keys) and all(key.startswith("check.m") for key in keys)
    for key, (args, kind, source) in zip(keys, copies):
        assert blush("team", "read", key, cell="lin")["message"][kind] == source
        blush("team", "ack", key, cell="lin")
        assert blush(*args[:3], key, *args[4:], cell="Lin") == dict(id=key, duplicate=True)
        blush(*args[:3], key, 1, args[5] if kind == "output" else 1, cell="lin", who="Lin", error="id_conflict")

    question = blush("--native", "-c", "team send @lin + true", cell="Lin")["id"]
    assert not blush("send", "lin", question, "false", cell="lin")["duplicate"]
    response = ("team", "reply", question, "+checked", "0")
    answer = blush(*response, cell="lin")["id"]
    assert blush("team", "read", answer, cell="Lin")["message"]["reply_to"] == question
    blush("team", "ack", answer, cell="Lin")
    assert blush(*response, cell="lin") == dict(id=answer, duplicate=True)
    assert blush("read", question, cell="lin")["pending"]
    blush("ack", question, cell="lin")

    raw = bytes(range(256)) * 46 + bytes(range(224))
    for size, expected in [(12000, None), (12001, "body_too_large")]:
        program = f"import sys; sys.stdout.buffer.write((bytes(range(256))*47)[:{size}])"
        report = blush("run", "--", sys.executable, "-c", program, cell="Lin")
        blush("team", "send-output", "@lin", f"file{size}", report["id"], "out", cell="Lin", error=expected)
    assert run(binary, "cell", "enter", "lin", "--", binary, "team", "read", "file12000", "out") == raw
    host = blush("task", "check", "--", "sh", "-c", "echo host >&2")["id"]
    blush("task", "check", "wait")
    blush("team", "send-stderr", "@lin", "hosted", host, 1, who="other", error="job_not_found")
    blush("team", "send-stderr", "@lin", "hosted", "task:check", 1)
    assert blush("team", "read", "hosted", cell="lin")["message"]["stage_stderr"] == dict(job=host, stage=1)
    wait_in_cell()

    work = Path(cells["Lin"]["work"])
    (work / "new.bin").write_bytes(bytes(range(256)))
    git("add", "line.txt", "new.bin", cwd=work)
    git("commit", "-qm", "mine", cwd=work)
    (work / "add me").write_text("addition\n")
    git("add", "add me", cwd=work)
    git("update-index", "--skip-worktree", "line.txt", cwd=work)
    git("update-index", "--assume-unchanged", "a file", cwd=work)
    (work / "line.txt").write_text("base\nLin later\n")
    (work / "a file").write_text("after\n")
    # A sparse tree may intentionally leave a tracked file off disk.
    # Neither it nor a permission failure may turn into a deletion.
    line = work / "line.txt"
    line.unlink()
    blush("cell", "show", "Lin", error="cell_index_incomplete")
    assert not run(binary, "cell", "diff", "Lin", code=1)
    blush("cell", "fit", "blocked", "lin", "Lin", error="cell_index_incomplete")
    line.write_text("base\nLin later\n")
    git("update-index", "--no-skip-worktree", "line.txt", cwd=work)
    if os.geteuid():
        (work / "sub").chmod(0)
        try:
            assert not run(binary, "cell", "diff", "Lin", code=1)
            blush("cell", "fit", "blocked", "lin", "Lin", error="cell_review_incomplete")
        finally:
            (work / "sub").chmod(0o755)
        blush("cell", "show", "blocked", error="cell_not_found")
    (work / "sub/old").unlink()
    (work / "note").write_text("not for sharing")
    # The cell's own config and hooks are irrelevant to host review.
    git("config", "core.fsmonitor", "touch ran", cwd=work)
    git("config", "diff.external", "false", cwd=work)
    before = (work / ".git/index").read_bytes()
    moved = project.rename(root / "moved")
    project = root
    report = blush("cell", "show", "Lin")
    assert report["untracked"] == ["note"] and len(report["changed"]) == 5, report
    patch = run(binary, "cell", "diff", "Lin")
    assert not (work / "ran").exists() and (work / ".git/index").read_bytes() == before
    assert b"not for sharing" not in patch and b"GIT binary patch" in patch
    git("apply", "--check", "-", cwd=moved, data=patch)
    assert not git("status", "--porcelain", cwd=moved)
    assert run(binary, "cell", "enter", "lin", "--", "cat", "line.txt") == b"base\nlin\n"
    assert run(binary, "cell", "enter", "Lin", "--", "cat", "line.txt") == b"base\nLin later\n"
    assert [c["name"] for c in blush("cell", "list")["cells"]] == ["Lin", "clean", "lin", "same"]
    for backend in ("box", "vm"):
        run(binary, "cell", backend, "Lin", "--", "/bin/sh", "-c", "touch ran",
            env=dict(environment, PATH=str(root)), code=127)
        # Empty PATH and an absolute host executable make an accidental
        # fallback visible. Recovery must still work without the backend.
        args = ["task", backend, "--wait", "cell", backend, "Lin", "--offline", "--", "/bin/sh", "-c", "touch ran"]
        missing = json.loads(run(binary, "--json", *args, env=dict(environment, PATH=str(root)), code=127))
        assert missing["program"] == "blush-" + backend and missing["outcome"]["reason"] == "launch_error"
        assert json.loads(run(binary, "--json", "task", backend)) == missing
        assert json.loads(run(binary, "--json", *args, code=127)) == dict(missing, duplicate=True)
        assert not (work / "ran").exists() and not (root / "ran").exists()
print("Independent checkouts, interrupted creation, private tasks, scoped handoff and reviewed patches passed.")
