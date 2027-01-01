"""Exercise an agent executor with only argv and a script on stdin."""
import array
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import termios
import time

binary = Path(sys.argv[1]).resolve(strict=True)
flags = ("--json", "--script-errors")


def run(*args, data=b"", code=0):
    result = subprocess.run([binary, *args], cwd=root, env=env, capture_output=True, timeout=10,
                            **({"input": data} if isinstance(data, bytes) else {"stdin": data}))
    assert result.returncode == code, (result.returncode, result.stdout[:200], result.stderr[:200])
    if code == 0:
        assert not result.stderr
    return result


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="agent")
    spec = json.loads(run("--json", "describe", "script").stdout)
    assert "-" in spec["arguments"][0]["hints"] and "script -" in spec["summary"]
    assert not run(*flags, "script", "-").stdout
    with open(os.devnull, "wb") as write_only:
        failed = run(*flags, "script", "-", data=write_only, code=1)
        issue = json.loads(failed.stderr)
        assert "stdin" in issue["hint"] and "readable" in issue["hint"]
        assert not failed.stdout and issue == dict(
            error="io_error", line=None, branch=None, stage=None, job=None, code=1, hint=issue["hint"])
    assert not home.exists()

    # A canonical terminal may silently cut off a long source line.
    # No EOF here. Refuse before reading, including in skipped branches.
    master, slave = os.openpty()
    with os.fdopen(master, "wb", 0) as writer, os.fdopen(slave, "rb", 0) as terminal:
        writer.write(b"queued input\n")
        source = root / "commands"
        source.write_text("touch ran\nlet plan -\ntrue || batch check --jobs 2 $plan\n")
        for args in [(*flags, "script", "-"), ("batch", "check", "-"),
                     ("--native", "-c", "batch check -"), ("--native", "-c", "touch ran && b script -"),
                     ("--native", "-c", "touch ran && b --timeout-ms 1000 batch check -"),
                     (*flags, "script", source)]:
            failed = run(*args, data=terminal, code=1)
            issue = json.loads(failed.stderr)
            assert not failed.stdout and issue["error"] == "terminal_source", (args, issue)
            assert "pipe" in issue["hint"] and "FILE" in issue["hint"]
            if "--script-errors" in args:
                assert issue["line"] == (3 if args[-1] == source else None)
                assert issue["branch"] is issue["job"] is issue["stage"] is None
        assert not home.exists() and not (root / "ran").exists()
        # File scripts still pass the original terminal to foreground jobs.
        source.write_text("head -n 1\n")
        assert run("--private", "script", source, data=terminal).stdout == b"queued input\n"
    assert run("--native", "-c", "b --private script -", data=b"printf piped").stdout == b"piped"

    # The bytes are already in the reader. No line may run before EOF,
    # even when a UTF-8 scalar and the final bad line span writes.
    read, write = os.pipe()
    with os.fdopen(read, "rb", 0) as reader, os.fdopen(write, "wb", 0) as writer:
        with subprocess.Popen([binary, *flags, "script", "-"], cwd=root, env=env, stdin=reader,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                writer.write(b"touch ran\n# \xe9")
                pending = array.array("i", [1])
                deadline = time.monotonic() + 5
                while pending[0]:
                    fcntl.ioctl(read, termios.FIONREAD, pending, True)
                    if time.monotonic() > deadline:
                        raise TimeoutError("script prefix not read")
                    time.sleep(.01)
                assert child.poll() is None and not home.exists() and not (root / "ran").exists()
                writer.write(b"\x9b\xaa\ntrue &&")
                writer.close()
                out, err = child.communicate(timeout=5)
                assert child.returncode == 1 and not out
                assert json.loads(err)["line"] == 3 and json.loads(err)["error"] == "trailing_condition"
            finally:
                if child.poll() is None:
                    child.kill()

    limit = 1 << 20
    for suffix, error in [(b"\xff", "invalid_utf8"), (b"true || printf $2", "missing_argument"),
                          (b"batch check -", "batch_input"),
                          (b"true || interact vi", "terminal_options"),
                          (b"#" + b"x" * limit, "script_too_large")]:
        bad = run(*flags, "script", "-", data=b"touch ran\n" + suffix, code=1)
        issue = json.loads(bad.stderr)
        assert not bad.stdout and issue["error"] == error
        if error in ("invalid_utf8", "script_too_large"):
            assert issue["line"] is None and ("UTF-8" if error == "invalid_utf8" else "1 MiB") in issue["hint"]
    nested = run("script", "-", data=b"touch ran\nb script -", code=1)
    assert not nested.stdout and json.loads(nested.stderr)["error"] == "script_input_error"
    for suffix in (b"interact test", b"true || fg"):
        bad = run("script", "-", data=b"touch ran\n" + suffix, code=1)
        assert not bad.stdout and b"terminal_required" in bad.stderr
    assert not home.exists() and not (root / "ran").exists()
    # An omitted package argument must never leave the next write in
    # the previous package. Check both sides of the failed cd for effects.
    package = root / "api"
    package.mkdir()
    for arg in (b'cd "$1"', b'cd $local', b'true || cd ""', b'cd $1 || touch ran'):
        text = b'cd api\ntouch early\nlet local $1\n' + arg + b'\nprintf completed > summary.txt\n'
        bad = run(*flags, "script", "-", "", data=text, code=1)
        issue = json.loads(bad.stderr)
        assert not bad.stdout and issue["error"] == "empty_directory" and issue["line"] == 4
        assert issue["branch"] is issue["job"] is issue["stage"] is None and "cd ." in issue["hint"]
        assert not home.exists() and not list(package.iterdir())
    for args in [("cd", ""), ("--private", "cd", ""), ("--native", "-c", 'cd "" && touch ran')]:
        bad = run(*args, code=1)
        assert not bad.stdout and json.loads(bad.stderr)["error"] == "empty_directory"
    assert not home.exists() and not (root / "ran").exists()
    (root / " ").mkdir()
    run("--private", "script", "-", " ", "", data=b'cd $1\ncd .\nprintf "<%s>" $2 > result\n')
    assert (root / " " / "result").read_bytes() == b"<>"
    exact = b"printf yes\n#".ljust(limit, b"x")
    assert run("--private", "script", "-", data=exact).stdout == b"yes"

    # Rewinding a script provided by a regular file must never reveal its
    # source to the child. Reject unsupported modes before consuming input.
    (root / "rewind.py").write_text("""import os
try:
    os.lseek(0, 0, 0)
except OSError:
    pass
assert os.read(0, 1) == b''
print('empty')
""")
    source = root / "input"
    source.write_text("python3 rewind.py\n# script-secret\n")
    with source.open("rb") as file:
        run(*flags, "--id", "whole", "script", "-", data=file, code=1)
        assert file.tell() == 0
        assert run("--private", "script", "-", data=file).stdout == b"empty\n"
        assert file.tell() == source.stat().st_size
    (root / "-").write_text("cat\n")
    assert run("--private", "script", "./-", data=b"file input").stdout == b"file input"
    (root / "payload").write_bytes(b"redirected")
    assert run("--private", "script", "-", data=b"cat < payload | cat").stdout == b"redirected"
    private = run(*flags, "--private", "script", "-", data=b"true | false", code=1)
    assert json.loads(private.stderr) == dict(error="script_failed", line=1, branch=1, stage=2,
                                              job=None, code=1, hint=None)
    assert "id" not in json.loads(private.stdout)
    assert not home.exists()

    # One argv-only request. The third check fails, so no fourth job is
    # admitted. A later process can resolve the precise failing stage.
    payload = "data-secret '$1; touch ran | cat & @lin"
    program = b"printf %s $1\ncat\ntrue | sh -c 'echo broken >&2; exit 17' | cat\ntouch ran\n"
    result = run(*flags, "script", "-", payload, data=program, code=17)
    assert b"data-secret" not in result.stdout + result.stderr
    first, second, failed = map(json.loads, result.stdout.splitlines())
    assert failed["failure_stage"] == 2
    assert json.loads(result.stderr) == dict(error="script_failed", line=3, branch=1, stage=2,
                                              job=failed["id"], code=17, hint=None)
    assert run("output", str(first["id"])).stdout == payload.encode()
    assert run("output", str(second["id"])).stdout == b""
    assert run("stderr", str(failed["id"]), str(failed["failure_stage"])).stdout == b"broken\n"
    assert len(json.loads(run("--json", "jobs").stdout)) == 3 and not (root / "ran").exists()

print("Stdin scripts, EOF isolation, preflight, literal arguments and failure coordinates passed.")
