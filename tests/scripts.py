"""Review a file from a nested checkout and run only the bytes we reviewed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, error=None, data=b""):
    p = subprocess.run([binary, *map(str, args)], cwd=caller, env=env, input=data,
                       capture_output=True, timeout=10)
    if error:
        assert p.returncode == 1 and not p.stdout and json.loads(p.stderr)["error"] == error, p
        assert b"secret" not in p.stderr
        return json.loads(p.stderr)
    assert p.returncode == 0 and not p.stderr, p
    return p.stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    caller, work, home = root / "src" / "client", root / "build dir", root / "state"
    caller.mkdir(parents=True)
    work.mkdir()
    env = dict(os.environ, HOME=str(root), BLUSH_HOME=str(home), BLUSH_AS="builder")
    source = root / "check file.blush"
    file = "../../check file.blush"
    cwd = ("--cwd", "../../build dir")
    show = ("--json", "scripts", "show")
    run = ("--json", "scripts", "run")

    # Both paths are relative to the caller. A bad --cwd must be
    # distinguishable from a missing or unreadable source, before effects.
    source.write_bytes(b"touch early\n")
    assert "--cwd" in call(*show, file, "--cwd", "", error="empty_directory")["hint"]
    missing = call(*show, "secret.blush", *cwd, error="script_not_found")
    assert "FILE" in missing["hint"] and "caller" in missing["hint"]
    for path, error in [("secret dir", "directory_unavailable"), (file, "not_directory")]:
        failed = call("--json", "--script-errors", "scripts", "run", file, "--expect", "a" * 64,
                      "--cwd", path, error=error)
        assert failed["line"] is None and "--cwd" in failed["hint"] and "caller" in failed["hint"]
    if os.geteuid() != 0:
        # Inspecting a directory does not guarantee we can enter it.
        pin = json.loads(call(*show, file))["digest"]
        try:
            work.chmod(0o600)
            failure = call("--private", "--json", "--script-errors", "scripts", "run", file,
                           "--expect", pin, *cwd, error="directory_unavailable")
            assert failure["line"] is None and "--cwd" in failure["hint"]
        finally:
            work.chmod(0o700)
        assert not list(work.iterdir())
    bad = call(*show, file + "/secret", error="io_error")
    assert "directory" in bad["hint"] and "FILE" in bad["hint"]
    source.write_bytes(b"touch early\n#" + b"x" * (1 << 20))
    assert "1 MiB" in call("--json", "script", file, error="io_error")["hint"]
    assert "1 MiB" in call(*show, file, error="script_too_large")["hint"]
    assert not (caller / "early").exists() and not home.exists()

    source.write_bytes(b"")
    empty = json.loads(call(*show, file))
    assert empty["cwd"] == str(caller)
    assert empty["digest"] == "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"
    source.write_bytes(b"touch early\ntrue &&")
    invalid = json.loads(call(*show, file))
    call(*run, file, "--expect", invalid["digest"], error="trailing_condition")
    assert not (caller / "early").exists()

    text = "# 雪\x1b[31m\r\nprintf false > $1\r\nprintf %s $2 > report\r\ncat\r\n"
    source.write_bytes(text.encode())
    review = json.loads(call(*show, file, *cwd))
    digest = review["digest"]
    assert (review["path"], review["cwd"]) == (str(source), str(work))
    assert review["source"] == text and review["bytes"] == len(text.encode())
    preview = call("scripts", "show", file, *cwd)
    assert b"\x1b" not in preview and digest.encode() in preview and b"printf" in preview
    link = caller / "scripts"
    link.symlink_to(source)
    os.mkfifo(caller / "pipe")
    for name in [link.name, "pipe"]:
        call(*show, name, error="script_not_regular")
        call(*run, name, "--expect", digest, error="script_not_regular")

    # A same-size replacement differs only in whitespace. No work may start.
    args = (*cwd, "--", source, "--cwd a b | *")
    call(*run, file, *args, error="scripts_usage")
    call(*run, file, "--expect", digest[:-1], *args, error="invalid_digest")
    replacement = root / "new"
    replacement.write_bytes(text.replace("# ", "#\t").encode())
    replacement.replace(source)
    call(*run, file, "--expect", digest, *args, error="script_changed")
    assert not home.exists() and not list(work.iterdir())

    # The first command overwrites its own file. Remaining commands still run
    # from the reviewed bytes, with literal arguments and the caller's stdin.
    source.write_bytes(text.encode())
    out = call(*run, file, "--expect", digest, *args, data=b"file input")
    assert b"check file.blush" not in out and b"--cwd a b" not in out
    overwrite, report, copy = map(json.loads, out.splitlines())
    assert overwrite["stdout_redirected"] and source.read_bytes() == b"false"
    assert (work / "report").read_bytes() == b"--cwd a b | *"
    assert json.loads(call("--json", "invocation", report["id"]))["cwd"] == str(work)
    assert call("output", copy["id"], "out") == b"file input"

    # The original script command still follows links and takes literal flags.
    source.write_bytes(b"printf %s $1")
    assert call("--private", "script", link.name, "--expect") == b"--expect"
    assert call("--private", "script", link.name, *cwd) == b"--cwd"

print("Script review, replacement, preflight, execution and compatibility passed.")
