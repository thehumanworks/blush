"""Only two protocol pipes, not a peer name, convey a read grant."""
import base64
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import time

binary = str(Path(sys.argv[1]).resolve())
sandbox = sys.argv[2:] == ["--sandbox"]
assert sandbox or len(sys.argv) == 2


def client_command():
    # The optional Linux release exercise mounts only Python's Nix closure.
    # Neither the owner's home nor the checkout is part of this filesystem.
    python = Path(sys.executable).resolve()
    if not sandbox:
        return [python, "-I", "-c"]
    bwrap = shutil.which("bwrap")
    assert bwrap and str(python).startswith("/nix/store/"), "run in nix develop"
    paths = subprocess.check_output(["nix-store", "--query", "--requisites", python.parents[1]],
                                    text=True, timeout=10).splitlines()
    args = [bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
            "--die-with-parent", "--clearenv", "--dev", "/dev", "--tmpfs", "/tmp"]
    for path in paths:
        args.extend(["--ro-bind", path, path])
    return [*args, python, "-I", "-c"]


def call(*args, data=b"", error=None):
    p = subprocess.run([binary, *map(str, args)], cwd=root, env=env, timeout=10,
                       input=data, capture_output=True)
    assert p.returncode == int(error is not None), (args, p.returncode, p.stderr[:200])
    if error:
        assert not p.stdout and json.loads(p.stderr.splitlines()[-1])["error"] == error, p
    return p.stdout


def launch(ttl=5000):
    proc = subprocess.Popen([binary, *grant, str(ttl)], cwd=root, env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert select.select([proc.stderr], [], [], 5)[0]
    event = json.loads(proc.stderr.readline())
    assert event == dict(event="grant", job=job, stream="out", offset=6, length=5, ttl_ms=ttl)
    return proc


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "owner"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="owner")
    data = b"before\0\xffabcafter"
    job = json.loads(call("--json", "run", "--", "cat", data=data))["id"]
    grant = ["grant", f"%{job}", "out", "6", "5"]
    request = b"read 0 5\n"
    raw = call(*grant, 10000, data=request + b"read 1 2\n")
    assert [json.loads(line) for line in raw.splitlines()] == [
        dict(offset=a, next=b, base64=base64.b64encode(data[6+a:6+b]).decode())
        for a, b in [(0, 5), (1, 3)]
    ]
    # Darwin has no /dev/full. A read-only descriptor also rejects the
    # mandatory audit write before any granted bytes are sent.
    failed_audit = (os.devnull, "rb") if sys.platform == "darwin" else ("/dev/full", "wb")
    with open(*failed_audit) as full:
        denied = subprocess.run([binary, *grant, "5000"], input=request, env=env, cwd=root,
                                stdout=subprocess.PIPE, stderr=full, timeout=5)
        assert denied.returncode == 1 and not denied.stdout
    command = client_command()
    with launch() as broker:
        client = """
import sys, json, base64
print('read 1 4', flush=True)
r = json.loads(sys.stdin.readline())
assert set(r) == {'offset', 'next', 'base64'}
assert base64.b64decode(r['base64']) == bytes([255, 97, 98, 99])
"""
        if sandbox:
            client = ("import os\nassert not os.listdir('/tmp') and not os.path.exists('/home')\n"
                      "assert 'BLUSH_HOME' not in os.environ and os.getcwd() == '/'\n" + client)
        subprocess.run([*command, client], stdin=broker.stdout,
                       stdout=broker.stdin, env={}, cwd=root, check=True, timeout=5)
        assert json.loads(broker.stderr.readline()) == dict(event="read", offset=1, next=5)
        broker.terminate()
        assert broker.wait(timeout=5) < 0 and broker.stdout.read() == b""

    with launch(25) as broker:
        time.sleep(0.07)
        out, audit = broker.communicate(request, timeout=5)
        assert broker.returncode == 1 and not out and json.loads(audit)["error"] == "grant_expired"

    for bad in [b"read 5 1", b"read 0 0", b"read 4 2", b"read 18446744073709551615 1",
                b"read 1 18446744073709551615"]:
        call(*grant, 5000, data=bad + b"\n" + request, error="outside_grant")
    for bad in [b"", b"read 0", b"read -1 1", b"read 1 1 err", b"read %1 2", b"home",
                b"read 1 18446744073709551616", b"read ../err 1", b"read 0 1\xff", b"a" * 129]:
        call(*grant, 5000, data=bad + b"\n" + request, error="invalid_request")
    call("grant", job, "err", 0, 1, 5000, error="range_unavailable")
    call("grant", job, "out", 10, 7, 5000, error="range_unavailable")
    call("grant", job, "out", 0, 65537, 5000, error="invalid_limit")
    call("grant", job, "../out", 0, 1, 5000, error="invalid_stream")
    call("grant", 99999, "out", 0, 1, 5000, error="job_not_found")
    call(*grant, 0, error="invalid_timeout")
    call("--private", *grant, 5000, error="private_job_only")
    # New grants cannot traverse a retention gap or start on missing data.
    prefix = 8 << 20
    size = prefix + 65536 + 123
    large = json.loads(call("--json", "run", "--", "head", "-c", size, "/dev/zero"))["id"]
    call("grant", large, "out", prefix-1, 2, 5000, error="range_unavailable")
    assert json.loads(call("grant", large, "out", size-5, 5, 5000, data=request))["base64"] == "AAAAAAA="
    with launch() as broker:
        (home / f"run-{job}" / "out").unlink()
        call(*grant, 5000, error="stream_unavailable")
        out, audit = broker.communicate(request, timeout=5)
        assert broker.returncode == 0 and base64.b64decode(json.loads(out)["base64"]) == data[6:11]
        assert b"before" not in audit and b"after" not in audit
    assert len(json.loads(call("--json", "jobs"))) == 2

print("Read grants, range checks, expiry, revocation and eviction passed.",
      "Bubblewrap filesystem isolation passed." if sandbox else "Protocol-only client.")
