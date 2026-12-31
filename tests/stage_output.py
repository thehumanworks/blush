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


def run(*args, code=0, plain=False):
    proc = subprocess.run([binary, *([] if plain else ["--json"]), *map(str, args)],
                          env=env, cwd=root, stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=12)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout[:200], proc.stderr[:200])
    return proc if plain else json.loads(proc.stdout or proc.stderr)


def check(job, n, data):
    page = run("stderr", f"%{job}", n)
    assert base64.b64decode(page.pop("base64"), validate=True) == data[-limit:]
    assert page == dict(id=job, stage=n, offset=max(0, len(data)-limit), total=len(data),
                        truncated=len(data) > limit)
    assert run("-c", f"stderr %{job} {n}", plain=True).stdout == data[-limit:]


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home))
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
    report = run("--id", "build", "-c", pipeline, code=17)
    job = report["id"]
    result = report["outcome"]
    assert result["stage_stderr_bytes"] == list(map(len, parts))
    assert result["stderr_bytes"] == sum(map(len, parts))
    assert run("-c", f"%{job}.out", plain=True).stdout == b"x" * len(parts)
    merged = run("-c", f"%{job}.err", plain=True).stdout
    assert len(merged) == result["stderr_bytes"] and Counter(merged) == Counter(b"".join(parts))
    assert run("--id", "build", "-c", pipeline, code=17)["duplicate"]
    for i, data in enumerate(parts, 1):
        check(job, i, data)
    sidecar = home / f"run-{job}" / "stages.err"
    assert sidecar.read_bytes() == b"".join(data[-limit:] for data in parts)
    for n in [0, len(parts) + 1, 33]:
        assert run("stderr", job, n, code=1)["error"] == "invalid_stage"
    assert run("jobs")[0]["id"] == job
    # Live echo stays lossless even with limited reader throughput.
    proc = run("--private", "-c", pipeline, code=17, plain=True)
    assert proc.stdout == b"x" * len(parts) and Counter(proc.stderr) == Counter(merged)
    single = run("-c", "python3 noisy.py 0 0")["id"]
    check(single, 1, parts[0])
    assert not (home / f"run-{single}" / "stages.err").exists()
    missing = run("-c", "true | ./missing-stage | cat", code=127)["id"]
    assert run("stderr", missing, 2, code=1)["error"] == "stage_not_started"
    assert b"stage 2:" in run("-c", f"%{missing}.err", plain=True).stdout
    assert run("stderr", missing, 3, code=1)["error"] == "stage_not_started"
    # A stalled stderr consumer must not keep the CLI alive after timeout.
    with subprocess.Popen([binary, "--timeout-ms", "150", "-c", "sh -c 'yes >&2' | sh -c 'yes >&2'"],
                          cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as blocked:
        try:
            assert blocked.wait(timeout=4) == 124
        finally:
            if blocked.poll() is None:
                blocked.kill()
    timed = run("inspect", run("jobs")[0]["id"])["outcome"]
    assert timed["reason"] == "timeout"
    assert sum(timed["stage_stderr_bytes"]) == timed["stderr_bytes"] > 0

    # Do not guess at offsets after a short write. Eviction removes even
    # damaged payloads without removing the old receipt.
    sidecar.write_bytes(sidecar.read_bytes()[:-1])
    assert run("stderr", job, 1, code=1)["error"] == "stage_unavailable"
    (root / "fill.blush").write_text("true\n" * 61)
    run("script", "fill.blush", plain=True)
    assert not sidecar.exists() and run("stderr", job, 1, code=1)["error"] == "expired"
    assert run("inspect", job)["outcome"] == result

    # Simulate failed publication by occupying the name before the adapter
    # writes its sidecar. A matching file length alone is insufficient.
    env["BLUSH_HOME"] = str(root / "other")
    failed = run("-c", "sh -c 'printf original >&2; printf occupied' | cat > other/run-1/stages.err", code=125)
    assert failed["outcome"]["reason"] == "io_error"
    assert run("stderr", 1, 1, code=1)["error"] == "stage_unavailable"

print("Per-stage counts and stderr, aggregate echo, legacy limits and expiration passed.")
