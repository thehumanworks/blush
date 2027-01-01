"""Recover individual script launches after losing the submitting shell."""
from contextlib import ExitStack
import errno
import fcntl
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
worker = 'import fcntl, sys; gate = open("gate"); fcntl.flock(gate, fcntl.LOCK_SH); print(sys.argv[1])'


def run(*args, data=b"", cwd=None, error=None):
    p = subprocess.run([binary, "--json", *args], cwd=cwd or root, env=env,
                       input=data, capture_output=True, timeout=12)
    if error:
        assert p.returncode == 1 and not p.stdout, p
        problem = json.loads(p.stderr)
        assert problem["error"] == error, p
        return problem
    assert p.returncode == 0 and not p.stderr, p
    return json.loads(p.stdout)


def submit(prefix, blocked=True):
    p = children.enter_context(subprocess.Popen(
        [binary, "--json", "--script-errors", "script", source, prefix, worker],
        cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    children.callback(p.kill)
    # Readiness signals publication without consuming any receipt. The
    # first job cannot finish while the parent holds the exclusive lock.
    if blocked:
        assert select.select([p.stdout], [], [], 8)[0] and p.poll() is None, p.args
    return p


def check(process, prefix, duplicate):
    out, err = process.communicate(timeout=12)
    assert process.returncode == 17, (out, err)
    tests, done, lint, first, second, extra, joined, failed = map(json.loads, out.splitlines())
    assert tests["duplicate"] is duplicate and tests["id"] == done["id"]
    assert done == first == run("inspect", "--id", prefix + ".tests", cwd=other)
    assert lint["id"] == failed["id"] and failed == second == run("inspect", "--id", prefix + ".lint", cwd=other)
    assert failed["source"] == done["out"]["ref"] and failed["failure_stage"] == 2
    assert json.loads(err) == dict(error="script_failed", line=9, branch=1,
                                   job=failed["id"], stage=2, code=17, hint=None)
    assert not extra["duplicate"] and extra["id"] == joined["id"] and extra["id"] not in fresh
    fresh.add(extra["id"])
    if prefix == a:
        assert tests["id"] == live["id"]
    return lint["duplicate"]


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder")
    # A lossy conversion could execute a different file and claim its key.
    raw, literal = b"./secret-\xff", "./secret-\ufffd"
    for name, marker in [(literal, "literal"), (os.fsdecode(raw), "raw")]:
        path = root / name
        try:
            path.write_text(f"#!/bin/sh\necho {marker} >> effects\nprintf '\\377\\000'\n")
        except OSError as exc:
            # Some filesystems reject the raw name. The decoy still matters.
            if name == literal or exc.errno not in (errno.EILSEQ, errno.EINVAL):
                raise
        else:
            path.chmod(0o700)
    for args in [("task", "key", "--wait", "--", raw), ("task", "key", "--", literal, raw),
                 ("--id", "key", "run", "--", literal, raw), ("start", "--", raw),
                 ("--native", "-c", "touch effects && printf %s $1", raw), ("batch", "set", raw),
                 ("cell", "check", "example", "key", "--", raw)]:
        problem = run(*args, error="invalid_utf8")
        assert "secret" not in str(problem)
    run("script", "-", raw, data=b"touch effects\nprintf %s $1\n", error="invalid_utf8")
    run("batch", "set", "-", data=b'[{"key":"ok","argv":["touch","effects"]},'
        b'{"key":"bad","argv":["\xff"]}]', error="invalid_utf8")
    assert not home.exists() and not (root / "effects").exists()
    accepted = run("task", "key", "--wait", "--", literal)
    assert not accepted["duplicate"] and (root / "effects").read_text() == "literal\n"
    assert run("invocation", "--id", "key")["stages"] == [[literal]]
    copied = run("--native", "-c", f"{accepted['out']['ref']} | cat")
    assert (home / f"run-{copied['id']}" / "out").read_bytes() == b"\xff\0"


with tempfile.TemporaryDirectory() as directory, ExitStack() as children:
    root = Path(directory)
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(root / "state"), BLUSH_AS="builder")
    # Reject the entire script before an earlier job can create any files.
    for line, error in [
        ("true & %task --id", "missing_request_key"),
        ("true & %task --id ok extra", "misplaced_background"),
        ("true & %task --id $2", "missing_argument"),
        ("true & %task --id ''", "invalid_label"),
        ("true & %task --id bad/key", "invalid_label"),
        ("true & %task --id 雪", "invalid_label"),
        ("true & %task --id " + "a" * 97, "invalid_label"),
        ("true & %task --id $1", "invalid_label"),
        ("cat < missing & %task --id read", "keyed_file_input"),
        ("true & %task --id ok\ntrue & %task --id next", "duplicate_job_name"),
    ]:
        issue = run("--script-errors", "script", "-", "ok & %other\ntouch injected", error=error,
                    data=f"touch ran > wrote\n{line}\n".encode())
        assert issue["line"] == 2 + line.count("\n") and issue["branch"] is issue["job"] is None
        assert not list(root.iterdir())
    data = b"touch ran\ntrue & %task --id check\n"
    run("--private", "script", "-", data=data, error="private_background")
    for flags in [(), ("--script-errors",)]:
        problem = run(*flags, "--id", "global", "script", "-", data=data, error="script_request_id")
        assert "%tests --id $1.tests" in problem["hint"]
    run("--native", "-c", "true & %task --id check", error="job_name_scope")
    assert not list(root.iterdir())

    other = root / "other directory"
    other.mkdir()
    source = root / "checks.blush"
    source.write_text("""let key $1
python3 -c $2 $1 | tee -a ./$1.starts & %tests --id $1.tests
wait %tests
%tests.out | cat | sh -c 'cat; exit 17' >> $1.report & %lint --id "$key.lint"
let --any %first 5000 %tests %lint
let --any %second 5000 %tests %lint --except %first
true & %fresh
wait %fresh
wait %second
""")
    a, b = "--A_1", "b" * 90  # The second tests key is exactly 96 bytes.
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        lost = submit(a)
        independent = submit(b)
        lost.kill()
        assert lost.wait(timeout=5) == -signal.SIGKILL
        lost.stdout.close()
        live = run("inspect", "--id", a + ".tests", cwd=other)
        assert live["phase"] in ("Queued", "Running")
        run("inspect", "--id", a + ".lint", cwd=other, error="request_not_found")
        retries = [submit(a), submit(a)]

    # Both retries joined the same first job. Only one can admit the
    # missing second job. The other caller uses the same two local names.
    fresh = set()
    assert sorted(check(p, a, True) for p in retries) == [False, True]
    assert check(independent, b, False) is False
    assert check(submit(b, blocked=False), b, True) is True

    run("script", source, a, worker, cwd=other, error="request_conflict")
    run("script", "-", a, data=b"touch changed & %renamed --id $1.tests\n", error="request_conflict")
    assert not (root / "changed").exists() and len(run("jobs")) == 8
    for prefix in (a, b):
        assert (root / f"{prefix}.starts").read_text() == prefix + "\n"
        assert (root / f"{prefix}.report").read_text() == prefix + "\n"

print("Keyed launches, lost receipts, concurrent replay, selection and preflight passed.")
