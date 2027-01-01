"""Read complete JSON Lines on demand without changing job identity or saved output."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from results import validator

binary = Path(sys.argv[1]).resolve(strict=True)


def record(*args, code=0):
    proc = subprocess.run([binary, "--json", *map(str, args)], cwd=root, stdin=subprocess.DEVNULL,
                          env=dict(os.environ, HOME=str(root), BLUSH_HOME=str(root / "state"), BLUSH_AS="reader"),
                          capture_output=True, timeout=30)
    assert proc.returncode == code and not proc.stderr, (args, proc.returncode, proc.stdout[-200:], proc.stderr)
    assert b"secret" not in proc.stdout, proc
    return json.loads(proc.stdout)


def check(*args, rows=None, state="complete", code=0):
    report = validate(record("--rows", *args, code=code))
    job = report["id"]
    stream = "live" if state == "live" else "eof"
    assert report["out"] == dict(ref=f"%{job}.out", state=stream, rows_state=state, rows=rows), report
    assert report["err"] == dict(ref=f"%{job}.err", state=stream), report
    return report


def output(job):
    return base64.b64decode(record("output", job)["base64"], validate=True)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    validate = validator(record("describe", "result"))
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(root / "state"), BLUSH_AS="reader")
    for args in [
        ["--native", "-c", "touch ran"], ["--json"], ["--json", "--private", "--native", "-c", "touch ran"],
        ["--json", "start", "--", "touch", "ran"], ["--json", "cancel", "1"],
        ["--json", "script", "missing"], ["--json", "jobs"], ["--json", "send", "a", "b", "1"],
        *[["--json", "--native", "-c", line] for line in [
            "", "touch ran &", "touch ran && true", "send a b 1", "jobs", "%1.out", "%1.out | @a",
        ]],
    ]:
        bad = subprocess.run([binary, "--rows", *args], cwd=root, env=env, capture_output=True, timeout=5)
        assert bad.returncode == 1 and not bad.stdout and json.loads(bad.stderr)["error"] == "rows_require_json_job", bad
    assert not list(root.iterdir())
    payload = '{"text":"雪\\nline","items":[true,0]}\r\nnull\n"ok"\n[1,2]\nfalse'
    values = [json.loads(line) for line in payload.splitlines()]
    request = ("--id", "once", "run", "--", "sh", "-c",
               'echo x >> starts; echo stderr-secret >&2; printf %s "$1"', "arg-secret", payload)
    plain = record(*request)
    job = plain["id"]
    assert plain["out"] == dict(ref=f"%{job}.out", state="eof")
    retry = check(*request, rows=values)
    assert retry == dict(plain, duplicate=True, out=retry["out"])
    assert check("inspect", f"%{job}", rows=values) == check("wait", job, rows=values) == dict(retry, duplicate=False)
    assert output(job) == payload.encode() and (root / "starts").read_text() == "x\n"

    # A retry can also drop --rows. The original snapshot excludes its own job.
    query = ("--id", "ids", "--native", "-c", "jobs --history | records at /jobs | records each | records get id")
    ids = check(*query, rows=[job])
    assert ids["jobs_snapshot"] and ids["history"] == dict(before=None, next=None, more=False)
    assert record(*query) == dict(ids, duplicate=True, out=dict(ref=f"%{ids['id']}.out", state="eof"))
    # An agent can reconnect from a different installation of Blush.
    other = root / "other shell"
    shutil.copy(binary, other)
    retried = subprocess.check_output([other, "--json", "--rows", *query], env=env, cwd=root,
                                      stdin=subprocess.DEVNULL, timeout=10)
    assert json.loads(retried) == dict(ids, duplicate=True)
    check("--native", "-c", f"%{ids['id']}.out | records count", rows=[1])
    check("--native", "-c", "true", rows=[])

    # The cap counts bytes, including the final newline, even for one valid value.
    value = "é" * 8191
    full = json.dumps(value, ensure_ascii=False).encode()
    assert len(full) == 16384
    data = root / "input"
    data.write_bytes(full)
    check("run", "--", "cat", data, rows=[value])
    data.write_bytes(full + b"\n")
    check("run", "--", "cat", data, state="too_large")
    for tail, state in [(b"\xff\n", "invalid_utf8"), (b"{} []\n", "invalid_json"), (b"\n", "invalid_json"),
                        (br'{"\uD800":1,"\ud801":2}', "invalid_json")]:
        data.write_bytes(b'"prefix-secret"\n' + tail)
        bad = check("--native", "-c", "cat input", state=state)
        assert output(bad["id"]) == data.read_bytes()
    check("run", "--", "printf", "%s", r'["\ud83D\uDE4F","\\ud800","\uFFFD"]', rows=[["🙏", r"\ud800", "�"]])

    redirected = check("--native", "-c", "echo 42 > saved-secret", state="redirected")
    assert redirected["stdout_redirected"] and (root / "saved-secret").read_bytes() == b"42\n"
    failure = check("--native", "-c", "echo '{}' | records get missing-secret | records count", state="failed", code=1)
    assert [s["value"] for s in failure["outcome"]["stages"]] == [0, 1, 0]
    jobs = record("jobs")
    assert check("inspect", failure["id"], state="failed") == failure
    assert check("wait", failure["id"], state="failed", code=1) == failure
    assert check("wait", "--any", 0, failure["id"], state="failed", code=1) == failure
    assert output(failure["id"]) == b"0\n"
    assert record("jobs") == jobs

    # A valid, visible prefix cannot stand in for the finished result.
    sleeper = ("--", "sh", "-c", "echo 1; exec sleep 15")
    check("--timeout-ms", 150, "run", *sleeper, state="failed", code=124)
    live = record("--timeout-ms", 30000, "start", *sleeper)["id"]
    try:
        assert record("output", "--wait", 5000, live, "out")["next"] == 2
        check("inspect", live, state="live")
    finally:
        record("cancel", live)
        check("wait", live, state="failed", code=130)

print("Opt-in rows, retry identity, byte limits and incomplete results passed.")
