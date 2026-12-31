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
        assert not failed.stdout and json.loads(failed.stderr) == dict(
            error="io_error", line=None, branch=None, stage=None, job=None, code=1, hint=None)
    assert not home.exists()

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
                          (b"true || interact vi", "terminal_options"),
                          (b"#" + b"x" * limit, "script_too_large")]:
        bad = run(*flags, "script", "-", data=b"touch ran\n" + suffix, code=1)
        assert not bad.stdout and json.loads(bad.stderr)["error"] == error
    for suffix in (b"interact test", b"true || fg"):
        bad = run("script", "-", data=b"touch ran\n" + suffix, code=1)
        assert not bad.stdout and b"terminal_required" in bad.stderr
    assert not home.exists() and not (root / "ran").exists()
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
