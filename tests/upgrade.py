"""Swap in a distinct build while a detached supervisor owns the old job."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

old, new = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
assert old.read_bytes() != new.read_bytes()
installer = Path(__file__).resolve().parents[1] / "scripts/install"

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

    def call(*args, binary=target, who="builder", code=0):
        p = subprocess.run([binary, "--json", *map(str, args)], cwd=root,
                           env=dict(env, BLUSH_AS=who), capture_output=True, stdin=subprocess.DEVNULL, timeout=10)
        assert p.returncode == code, (args, p.returncode, p.stdout[:250], p.stderr[:250])
        return json.loads(p.stdout)

    install(old)
    old_version = call("--version")["version"]
    worker = """
from pathlib import Path
import sys, time
with open("effects", "a") as log:
    log.write("once\\n")
deadline = time.monotonic() + 30
while not Path("finish").exists():
    assert time.monotonic() < deadline
    time.sleep(.02)
print('{"stage":"compile","code":17}', file=sys.stderr)
sys.exit(17)
"""
    request = ["--id", "release-test", "start", "--", sys.executable, "-c", worker]
    call("send", "reader", "before", '{"status":"building"}')
    job = call(*request)["id"]
    try:
        deadline = time.monotonic() + 10
        while not (root / "effects").exists():
            assert time.monotonic() < deadline
            time.sleep(.02)
        install("--replace", new)
        version = call("--version")["version"]
        assert call("inspect", job)["phase"] == "Running"
        receipt = call(*request)
        assert receipt["duplicate"] and receipt["id"] == job
        assert call("read", "before", who="reader")["pending"]
        call("reply", "before", "after", '{"status":"watching"}', who="reader")
    finally:
        (root / "finish").touch()
    result = call("wait", job, code=17)
    assert result["outcome"]["stages"] == [dict(kind="exit", value=17)]
    for binary in [target, old]:
        assert call(*request, binary=binary)["id"] == job
        assert call("read", "after", binary=binary)["message"]["body"] == {"status": "watching"}
        viewed = call("inspect", job, binary=binary)["outcome"]
        # The old worker never published per-stage counts. Both versions
        # agree on all common fields. Missing evidence stays explicit.
        viewed.setdefault("stage_stderr_bytes", [])
        assert viewed == result["outcome"] and not viewed["stage_stderr_bytes"]
    assert call("stderr", job, 1)["total"] == result["outcome"]["stderr_bytes"]
    query = call("-c", f"%{job}.err | records get stage")
    assert query["outcome"]["code"] == 0
    assert call("output", query["id"])["base64"] == "ImNvbXBpbGUiCg=="
    install("--remove")
    assert not target.exists() and call("inspect", job, binary=new)["outcome"] == result["outcome"]
    assert (root / "effects").read_text() == "once\n"
    print(f"Live upgrade {old_version} to {version} passed with two distinct builds and one launch.")
