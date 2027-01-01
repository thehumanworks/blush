"""Exercise an extracted binary in a Linux mount namespace without a Nix store."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
loader = Path((Path(os.environ["NIX_CC"]) / "nix-support/dynamic-linker").read_text().strip())
libc = loader.with_name("libc.so.6")

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    command = [
        "bwrap", "--unshare-all", "--die-with-parent", "--clearenv",
        "--ro-bind", loader.resolve(), "/lib64/ld-linux-x86-64.so.2",
        "--ro-bind", libc.resolve(), "/lib64/libc.so.6",
        "--ro-bind", binary, "/bin/blush", "--proc", "/proc", "--dev", "/dev",
        "--bind", work, "/work", "--chdir", "/work", "--setenv", "HOME", "/work",
        "--setenv", "BLUSH_HOME", "/work/state", "--setenv", "LD_LIBRARY_PATH", "/lib64",
        "--setenv", "PATH", "/bin", "/bin/blush",
    ]

    def run(*args, code=0):
        result = subprocess.run([*command, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        assert result.returncode == code and not result.stderr, (args, result)
        return result.stdout

    skills = json.loads(run("--json", "skills"))["skills"]
    assert {"blush-triage", "blush-follow"} <= {s["name"] for s in skills}
    for skill in skills:
        assert run("skills", skill["name"]).startswith(b"---\n")
    assert run("--private", "--native", "-c", "blush --version") == run("--version")
    assert not (work / "state").exists()

    # A private outer shell keeps the PID namespace alive. A new launcher
    # exits before the following line can send the events that wake its job.
    (work / "launch.blush").write_text("""blush --json start -- blush --json home --wait 2 4000
blush --json inspect 1
blush --json send local ready null
blush --json send local finish null
blush --json wait 1
""")
    launch, active, _, _, done = map(json.loads, run("--private", "script", "launch.blush").splitlines())
    assert launch["id"] == active["id"] == done["id"] == 1 and active["phase"] in ("Queued", "Running")
    assert done["outcome"]["code"] == 0
    assert json.loads(run("output", "1"))["events"]

    failed = json.loads(run("--json", "run", "--", "blush", "skills", "missing", code=1))
    query = ("--json", "--rows", "--id", "scan", "--native", "-c",
             "jobs | records each | records where code 1 | records get id")
    first = json.loads(run(*query))
    assert not first["duplicate"] and first["out"]["rows"] == [failed["id"]]
    assert json.loads(run(*query)) == dict(first, duplicate=True)

print("Skills, private execution, detached work and retries passed without /nix.")
