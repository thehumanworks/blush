"""Opt-in host task check. Pass Blush and an absolute blush-vm or blush-box."""

import base64
from contextlib import ExitStack
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


def call(*args, code=0, bash=False):
    prefix = ["join", "host", "--", "bash", "-c", 'b --json "$@"', "check"] if bash else ["--json"]
    p = subprocess.run([client, *prefix, *args], cwd=source, env=env, input=b"",
                       capture_output=True, timeout=60)
    assert p.returncode == code, p
    if code == 1:
        assert not p.stdout and json.loads(p.stderr)["error"] == "request_conflict", p
        return
    assert not p.stderr, p
    return json.loads(p.stdout)


launcher = Path(sys.argv[2])
assert launcher.is_absolute() and launcher.name in ("blush-vm", "blush-box") and os.access(launcher, os.X_OK)
backend = launcher.name.split("-")[1]
with tempfile.TemporaryDirectory(prefix="blush tasks ") as directory:
    root = Path(directory).resolve()
    client, tools, source, state = root / "client", root / "bin", root / "repo", root / "state"
    shutil.copy2(sys.argv[1], client)
    tools.mkdir()
    for name in ("b", "blush", "cell"):
        decoy = tools / name
        decoy.write_text(f"#!/bin/sh\nprintf {name}\n")
        decoy.chmod(0o755)
    env = dict(PATH=f"{tools}:{launcher.parent}:{os.environ['PATH']}", HOME=str(root),
               BLUSH_HOME=str(state), BLUSH_AS="host", GIT_CONFIG_NOSYSTEM="1")
    source.mkdir()
    (source / "probe.py").write_text(r"""
import os
import socket
import sys
assert os.getcwd() == "/work" and os.environ["HOME"] == "/home/cell"
assert socket.gethostname() == sys.argv[1] and sys.argv[2:] == ["", "$(false)"]
assert [name for _, name in socket.if_nameindex()] == ["lo"]
assert os.path.isfile("edited")
with open("effect", "ab") as log:
    log.write(b"+")
sys.stderr.buffer.write(b"failed\x00\xff")
sys.exit(23)
""")
    for args in (["init", "-q"], ["add", "probe.py"], ["commit", "-qm", "fixture"]):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
                       cwd=source, env=env, check=True, timeout=15)
    work = Path(call("cell", "new", "lab")["work"])
    other = Path(call("cell", "new", "swap")["work"])
    target = ["cell", backend, "lab"]
    program = ["--", "python3", "probe.py", launcher.name, "", "$(false)"]
    launch = [*target, "--offline", *program]

    # Hold all slots so these clients really exit before the worker starts.
    deadline = ["--timeout-ms", "30000"]
    moved = Path(call("cell", "new", "moved")["work"])
    damaged = Path(call("cell", "new", "damaged")["work"])
    with ExitStack() as slots:
        for i in range(4):
            lock = slots.enter_context((state / f".slot-{i}.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        first = call(*deadline, "--native", "-c", shlex.join(["task", "build", *launch]))
        assert not first["duplicate"] and first["phase"] == "Queued"
        retry = call(*deadline, "task", "build", *launch, bash=True)
        assert retry["duplicate"] and retry["id"] == first["id"]
        call(*deadline, "task", "build", *target, *program, code=1)
        call(*deadline, "task", "build", *launch, "extra", code=1)
        (work / "edited").touch()  # In-place edits must still reach the guest.

        def submit(name, code=0):
            return call(*deadline, "task", name, "cell", backend, name, "--offline",
                        "--", "touch", "unexpected", code=code)

        queued = {name: submit(name) for name in ("moved", "swap", "damaged")}
        assert all(job["phase"] == "Queued" for job in queued.values())
        original = moved.rename(root / "original")
        shutil.copytree(original, moved)
        # Removing both directories can recycle *both* inode numbers.
        backup = shutil.copytree(other, root / "backup")
        shutil.rmtree(other)
        other.mkdir()
        shutil.copytree(backup / ".git", other / ".git")
        shutil.copy2(backup / "probe.py", other)
        submit("moved", code=1)
        submit("swap", code=1)
        metadata = damaged.parent / "cell.json"
        record = json.loads(metadata.read_bytes())
        record["instance"] = int(record["instance"])
        metadata.write_text(json.dumps(record))

    done = call(*deadline, "task", "build", "--wait", *launch, code=23)
    assert done["duplicate"] and done["id"] == first["id"] and done["owner"] == "host"
    assert done["pipeline"] == [dict(stage=1, program=launcher.name)] and done["failure_stage"] == 1
    assert done["outcome"]["stages"] == [dict(kind="exit", value=23)]
    assert (work / "effect").read_bytes() == b"+" and not (source / "effect").exists()
    work.rename(root / "gone")
    assert call("task", "build") == dict(done, duplicate=False)
    assert base64.b64decode(call("task", "build", "err")["base64"]) == b"failed\x00\xff"

    for name, receipt in queued.items():
        refused = call("task", name, "wait", code=125)
        assert refused["id"] == receipt["id"] and refused["outcome"]["stages"] == [dict(kind="exit", value=125)]
        assert b"selected cell changed before launch" in base64.b64decode(call("task", name, "err")["base64"])
    assert not any((p / "unexpected").exists() for p in (original, moved, other, damaged, source))
    for name in ("b", "cell", "blush"):
        call("task", name, "--wait", "--", name)
        assert base64.b64decode(call("task", name, "out")["base64"]) == name.encode()

print(f"{launcher.name} offline launch, host receipt, retries and checkout replacement passed")
