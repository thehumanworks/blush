"""Read real failures beyond the retained prefix without hiding a byte gap."""
import base64
import json
import os
import resource
import signal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from results import validator


def call(*words, code=0, raw=False):
    result = subprocess.run([binary, *([] if raw else ["--json"]), *map(str, words)],
                            env=env, timeout=12, capture_output=True)
    assert result.returncode == code, (words, result.returncode, result.stderr[:100])
    if raw:
        return result.stdout
    return json.loads(result.stdout or result.stderr)


binary = str(Path(sys.argv[1]).resolve())
prefix, capacity = 8 << 20, 65536
fixture = """
import sys
total = int(sys.argv[1])
for fd, suffix in [(sys.stdout.buffer, b'passed'), (sys.stderr.buffer, b'last failure')]:
    pattern = bytes(range(251))
    block = pattern * 307
    remaining = total - len(suffix)
    while remaining:
        n = min(len(block), remaining)
        fd.write(block[:n])
        remaining -= n
    fd.write(suffix)
sys.exit(17)
"""
with TemporaryDirectory() as home:
    env = dict(os.environ, BLUSH_HOME=home)
    validate = validator(call("describe", "result"))
    for extra in (0, 1, capacity, capacity + 1, 7 * capacity + 123):
        size = prefix + extra
        job = validate(call("run", "--", sys.executable, "-c", fixture, size, code=17))["id"]
        slot = call("home", "--storage")["slots"][-1]
        assert slot["id"] == job
        for stream, end in [("out", b"passed"), ("err", b"last failure")]:
            assert slot[stream] == (dict(state="eof", prefix_bytes=size, tail_bytes=None)
                                    if extra <= capacity else
                                    dict(state="gap", prefix_bytes=prefix, tail_bytes=capacity))
            expected = (bytes(range(251)) * (size // 251 + 1))[:size - len(end)] + end
            args = ("output", job, stream)
            data = call(*args, "tail", 4096)
            assert data["offset"] == size - 4096 and data["next"] == size
            assert data["total"] == size and data["state"] == "eof"
            assert base64.b64decode(data["base64"]) == expected[-4096:]
            assert call(*args, "tail", capacity, raw=True) == expected[-capacity:]
            if extra <= capacity:
                assert data["tail_offset"] is None and data["retained"] == size
                assert call("--native", "-c", f"%{job}.{stream} | tail -c 25", raw=True) == expected[-25:]
                continue
            first = validate(call(*args, prefix - 10, 4096), "window")
            assert base64.b64decode(first["base64"]) == expected[prefix - 10:prefix]
            assert first["state"] == "gap" and first["next"] == prefix
            blocked = validate(call("await", 0, f"job:{job}:{stream}:{prefix-10}", "mail"), "wake")
            assert blocked["output"] == first and blocked["next"] == ["mail"]
            hole = call(*args, prefix)
            assert hole["state"] == "gap" and hole["base64"] == ""
            start = hole["tail_offset"]
            assert start == size - capacity
            again = call(*args, start, 1301)
            assert again["state"] == "more" and again["next"] == start + 1301
            assert base64.b64decode(again["base64"]) == expected[start:start + 1301]
            assert call("--native", "-c", f"%{job}.{stream} | cat", code=1)["error"] == "incomplete_stream"
            # A pre-upgrade prefix-only capture has no sidecar.
            (Path(home) / f"run-{job}" / f"{stream}.tail").unlink()
            legacy = call(*args, "tail")
            assert legacy["state"] == "gap" and legacy["tail_offset"] is None and not legacy["base64"]

    # A partially written chunk still counts as read. Restrict only this
    # isolated supervisor and its child. Use a fresh home for the small WAL.
    env["BLUSH_HOME"] = home + "/limited"

    def limit_file():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (77234, 77234))

    result = subprocess.run([binary, "--json", "run", "--", "head", "-c", "1000000", "/dev/zero"],
                            env=env, capture_output=True, timeout=10, preexec_fn=limit_file)
    assert result.returncode == 125, (result.stdout, result.stderr)
    report = json.loads(result.stdout)
    assert report["outcome"]["stdout_bytes"] > 77234
    lost = call("output", report["id"], "out", "tail", 4)
    assert lost["state"] == "gap" and not lost["base64"]
    assert call("--native", "-c", f"%{report['id']}.out | @lin check")["capture"]["state"] == "gap"

print("Prefix and tail retention, explicit gaps and legacy captures passed.")
