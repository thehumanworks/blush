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
    assert {"blush-triage", "blush-follow", "blush-mcp"} <= {s["name"] for s in skills}
    for skill in skills:
        assert run("skills", skill["name"]).startswith(b"---\n")
    # Only the extracted executable is installed. A plain -c must fail
    # without Bash even when the source is a valid native command.
    line = "/bin/blush --version"
    missing = subprocess.run([*command, "-c", line], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert missing.returncode == 127 and not missing.stdout and b"Bash unavailable" in missing.stderr, missing
    assert run("--private", "--native", "-c", line) == run("--version")
    # A native session needs neither Bash nor curl to expose server names,
    # list transports or explain how a server command is used.
    config = work / ".config/blush/mcp.json"
    config.parent.mkdir(mode=0o700, parents=True)
    config.write_text(json.dumps({"mcpServers": {"notes": {"url": "https://example.invalid/mcp"}}}))
    config.chmod(0o600)
    assert json.loads(run("mcp", "servers")) == {"servers": [{"name": "notes", "transport": "http"}]}
    assert b"notes tools" in run("--private", "--native", "-c", "notes --help")
    http = subprocess.run([*command, "mcp", "tools", "notes"], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=5)
    assert http.returncode == 1 and json.loads(http.stderr)["error"] == "mcp_curl_missing", http
    config.unlink()
    assert not (work / "state").exists()

    # A private outer shell keeps the PID namespace alive. A new launcher
    # exits before the following line can send the events that wake its job.
    # Use the executable path for each child. Bare blush would invoke
    # the native bridge, which rejects inheriting the outer --private.
    (work / "launch.blush").write_text("""/bin/blush --json start -- blush --json home --wait 2 4000
/bin/blush --json inspect 1
/bin/blush --json send local ready null
/bin/blush --json send local finish null
/bin/blush --json wait 1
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

print("Missing Bash and curl, MCP commands, skills, private execution, detached work and retries passed without /nix.")
