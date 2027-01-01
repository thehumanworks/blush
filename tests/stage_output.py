"""Each program owns its diagnostics even when another stage is noisy."""
import base64
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())
limit = 16 * 1024


def run(*args, code=0, plain=False, who="builder"):
    proc = subprocess.run([binary, *([] if plain else ["--json"]), *map(str, args)],
                          env=dict(env, BLUSH_AS=who), cwd=root, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=12)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout[:200], proc.stderr[:200])
    if not plain:
        assert not (proc.stdout if code == 1 else proc.stderr), args
    return proc if plain else json.loads(proc.stdout or proc.stderr)


def check(job, n, data, *selector):
    selector = selector or (f"%{job}", n)
    page = run("stderr", *selector)
    assert base64.b64decode(page.pop("base64"), validate=True) == data[-limit:]
    assert page == dict(id=job, stage=n, offset=max(0, len(data)-limit), total=len(data),
                        truncated=len(data) > limit)
    raw = run("--native", "-c", "stderr " + " ".join(map(str, selector)), plain=True)
    assert raw.stdout == data[-limit:] and not raw.stderr


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="builder")
    (root / "noisy.py").write_text("""
import sys
path, code = sys.argv[1:]
sys.stderr.buffer.write(open(path, 'rb').read())
sys.stdout.buffer.write(sys.stdin.buffer.read() + b'x')
sys.exit(int(code))
""")
    # All stderr writers fill their pipes before reading their own stdin.
    parts = [bytes(range(256)) * 719, b"", b"\0" * 477777 + b"failed\xff",
             b"y" * limit, b"z" * (limit + 1)]
    for i, data in enumerate(parts):
        (root / str(i)).write_bytes(data)
    pipeline = " | ".join(f"python3 noisy.py {i} {17 if i == 2 else 0}" for i in range(len(parts)))
    report = run("--id", "build", "--native", "-c", pipeline, code=17)
    job = report["id"]
    result = report["outcome"]
    assert result["stage_stderr_bytes"] == list(map(len, parts))
    assert result["stderr_bytes"] == sum(map(len, parts))
    assert run("--native", "-c", f"%{job}.out", plain=True).stdout == b"x" * len(parts)
    merged = run("--native", "-c", f"%{job}.err", plain=True).stdout
    assert len(merged) == result["stderr_bytes"] and Counter(merged) == Counter(b"".join(parts))
    assert run("--id", "build", "--native", "-c", pipeline, code=17)["duplicate"]
    for i, data in enumerate(parts, 1):
        check(job, i, data)
    assert report["failure_stage"] == 3
    check(job, 3, parts[2], f"%{job}", "failure")
    check(job, 3, parts[2], "--id", "build", "failure")
    check(job, 3, parts[2], "task:build", "failure")
    check(job, 1, parts[0], "--id", "build", 1)
    sidecar = home / f"run-{job}" / "stages.err"
    assert sidecar.read_bytes() == b"".join(data[-limit:] for data in parts)
    for n in [0, len(parts) + 1, 33]:
        assert run("stderr", job, n, code=1)["error"] == "invalid_stage"
    assert run("jobs")[0]["id"] == job
    # Live echo stays lossless even with limited reader throughput.
    proc = run("--private", "--native", "-c", pipeline, code=17, plain=True)
    assert proc.stdout == b"x" * len(parts) and Counter(proc.stderr) == Counter(merged)
    single = run("--native", "-c", "python3 noisy.py 0 0")["id"]
    check(single, 1, parts[0])
    assert run("stderr", single, "failure", code=1)["error"] == "no_failure_stage"
    assert not (home / f"run-{single}" / "stages.err").exists()
    missing = run("--native", "-c", "true | ./missing-stage | cat", code=127)["id"]
    assert run("stderr", missing, 2, code=1)["error"] == "stage_not_started"
    launch = run("stderr", missing, "failure", code=1)
    assert launch["error"] == "stage_not_started" and "combined log" in launch["hint"]
    assert b"stage 2:" in run("--native", "-c", f"%{missing}.err", plain=True).stdout
    assert run("stderr", missing, 3, code=1)["error"] == "stage_not_started"
    # A stalled stderr consumer must not keep the CLI alive after timeout.
    with subprocess.Popen([binary, "--timeout-ms", "150", "--native", "-c", "sh -c 'yes >&2' | sh -c 'yes >&2'"],
                          cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as blocked:
        try:
            assert blocked.wait(timeout=4) == 124
        finally:
            if blocked.poll() is None:
                blocked.kill()
    stopped = run("jobs")[0]["id"]
    timed = run("inspect", stopped)["outcome"]
    assert timed["reason"] == "timeout"
    assert sum(timed["stage_stderr_bytes"]) == timed["stderr_bytes"] > 0
    assert run("stderr", stopped, "failure", code=1)["error"] == "no_failure_stage"

    live = run("--id", "pending", "start", "--", "sleep", "10")["id"]
    try:
        assert run("stderr", "--id", "pending", "failure", code=1)["error"] == "no_failure_stage"
    finally:
        run("cancel", live)
        run("wait", live, code=130)
    assert run("stderr", live, "failure", code=1)["error"] == "no_failure_stage"

    # Recover two failures using only literal script arguments. The second key
    # also names a different job, and the later upstream SIGPIPE is benign.
    first = run("--id", "--rows", "--native", "-c", "sh -c 'printf a >> starts; printf one >&2; exit 7'", code=7)
    key = str(first["id"])
    assert run("stderr", "--id", key, "failure", code=1)["error"] == "request_not_found"
    second = run("--id", key, "--native", "-c", "sh -c 'printf b >> starts; printf wrong >&2; exit 8' | "
                 "sh -c 'printf two >&2; exit 9' | sh -c 'kill -PIPE $$' | "
                 "sh -c 'printf unrelated >&2; printf private'", code=9)
    assert (first["failure_stage"], second["failure_stage"]) == (1, 2)
    assert second["outcome"]["stages"][2] == dict(kind="signal", value=13)
    cursor = run("home", "--cursor")
    script = root / "recover.blush"
    script.write_text("stderr --id $1 failure\nstderr --id $2 failure\n")
    raw = run("script", script, "--rows", key, plain=True)
    assert raw.stdout == b"onetwo" and not raw.stderr
    pages = run("--json", "script", script, "--rows", key, plain=True)
    expected = [run("stderr", report["id"], report["failure_stage"]) for report in (first, second)]
    assert not pages.stderr and list(map(json.loads, pages.stdout.splitlines())) == expected
    script.write_text("let --id %build $1\nstderr %build failure\n")
    named = run("--json", "script", script, key, plain=True)
    assert not named.stderr and list(map(json.loads, named.stdout.splitlines())) == [second, expected[1]]
    assert run("stderr", "--id", key, "failure", who="peer", code=1)["error"] == "request_not_found"
    assert run("home", "--cursor") == cursor and (root / "starts").read_bytes() == b"ab"
    # A numeric key and the earlier failure in the same pipeline must not
    # redirect the selector or turn a different stage into a duplicate.
    assert run("stderr", f"task:{key}", "failure") == expected[1]
    send = ("send-stderr", "peer", "report", f"task:{key}", "failure")
    assert run(*send) == dict(id="report", duplicate=False)
    assert run("read", "report", "stderr", who="peer") == expected[1]
    assert run("send-stderr", "peer", "report", second["id"], 2)["duplicate"]
    assert not run("send-stderr", "peer", "earlier", second["id"], 1)["duplicate"]
    assert run("send-stderr", "peer", "earlier", second["id"], "failure", code=1)["error"] == "id_conflict"

    # Do not guess at offsets after a short write. Eviction removes even
    # damaged payloads without removing the old receipt.
    forward = ("send-stderr", "peer", "large", job, "failure")
    assert run(*forward, code=1)["error"] == "stage_truncated"
    short = sidecar.read_bytes()[:-1]
    sidecar.unlink()
    assert run("stderr", job, "failure", code=1)["error"] == "stage_unavailable"
    sidecar.write_bytes(short)
    assert run(*forward, code=1)["error"] == "stage_unavailable"
    assert run("stderr", job, 1, code=1)["error"] == "stage_unavailable"
    assert run("stderr", "--id", "build", "failure", code=1)["error"] == "stage_unavailable"
    (root / "fill.blush").write_text("true\n" * (65 - len(run("jobs"))))
    run("script", "fill.blush", plain=True)
    assert not sidecar.exists() and run("stderr", job, 1, code=1)["error"] == "expired"
    assert run("stderr", "--id", "build", "failure", code=1)["error"] == "expired"
    assert run("inspect", job)["outcome"] == result

    # Simulate failed publication by occupying the name before the adapter
    # writes its sidecar. A matching file length alone is insufficient.
    env["BLUSH_HOME"] = str(root / "other")
    failed = run("--native", "-c", "sh -c 'printf original >&2; printf occupied' | cat > other/run-1/stages.err",
                 code=125)
    assert failed["outcome"]["reason"] == "io_error"
    assert run("stderr", 1, 1, code=1)["error"] == "stage_unavailable"
    assert run("stderr", 1, "failure", code=1)["error"] == "no_failure_stage"

print("Per-stage stderr, failure selection by job and key, aggregate echo and expiration passed.")
