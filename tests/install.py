"""Install, upgrade and remove a real build under a temporary home."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

installer = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "scripts/install"
binary = Path(sys.argv[1]).resolve()

with tempfile.TemporaryDirectory(prefix="blush install ") as tmp:
    root = Path(tmp)
    prefix = root / "test prefix"
    target = prefix / "bin/blush"
    profile = root / ".profile"
    profile.write_text("# keep\n")
    env = dict(os.environ, HOME=tmp, BLUSH_AS="local", BLUSH_HOME=str(root / "state"),
               PATH=f"{target.parent}:{os.environ['PATH']}")

    def run(*args, ok=True):
        result = subprocess.run(args, env=env, cwd=root, capture_output=True, timeout=10)
        if (result.returncode == 0) != ok or result.returncode < 0:
            raise AssertionError((args, result.returncode, result.stdout, result.stderr))
        return result.stdout

    # A local copy also exercises the default source and user prefix.
    shutil.copy(binary, root / "blush")
    run(installer)
    version = run(root / ".local/bin/blush", "--version")
    assert version.startswith(b"blush ") and not (root / "state").exists()
    skills = json.loads(run(root / ".local/bin/blush", "--json", "skills"))["skills"]
    assert {"blush-triage", "blush-follow"} <= {skill["name"] for skill in skills}
    assert not (root / "state").exists()
    run(installer, "--remove")
    assert not (root / ".local/bin/blush").exists()

    # Use a distinct previous checksum without modifying signed Mach-O
    # bytes. An upgrade must refresh the receipt for removal to succeed.
    if sys.platform == "darwin":
        (root / "blush").write_text('#!/bin/sh\nexec ' + shlex.quote(str(binary)) + ' "$@"\n')
    else:
        with (root / "blush").open("ab") as old:
            old.write(b"previous build")
    install = [installer, "--prefix", prefix]
    run(*install)
    assert run("blush", "--version") == version
    job = json.loads(run("blush", "--json", "run", "--", "printf", "saved"))["id"]
    run("blush", "send", "local", "note", '{"keep":true}')

    def check_state(executable):
        assert run(executable, "output", str(job)) == b"saved"
        message = json.loads(run(executable, "--json", "read", "note"))
        assert message["pending"] and message["message"]["body"] == {"keep": True}

    run(*install, binary, ok=False)
    run(*install, "--replace", root / "missing", ok=False)
    run(*install, "--replace", sys.executable, ok=False)
    assert target.read_bytes() == (root / "blush").read_bytes()
    run(*install, "--replace", binary)
    assert target.read_bytes() == binary.read_bytes()
    check_state("blush")
    result = json.loads(run("blush", "--json", "--rows", "-c", "jobs | records each | records get id"))
    assert result["out"]["rows"] == [job]
    run(*install, "--remove")
    assert not list(target.parent.iterdir())
    check_state(binary)
    assert profile.read_text() == "# keep\n"

    # Neither an unrelated command nor a changed installation is ours to delete.
    target.symlink_to(binary)
    for action in ([], ["--replace"], ["--remove"]):
        run(*install, *action, ok=False)
    assert target.is_symlink()
    target.unlink()
    run(*install, binary)
    target.write_bytes(b"unrelated")
    for action in ("--replace", "--remove"):
        run(*install, action, ok=False)
        assert target.read_bytes() == b"unrelated"
