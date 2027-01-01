"""Exercise retryable jobs with real pipes, files and a terminal."""
import json
import os
import pty
import select
import subprocess
import sys
import tempfile
from pathlib import Path

binary = str(Path(sys.argv[1]).resolve())


def run(*args, code=0, **io):
    if "input" not in io:
        io.setdefault("stdin", subprocess.DEVNULL)
    result = subprocess.run([binary, "--json", *map(str, args)], cwd=root, env=env,
                            capture_output=True, timeout=5, **io)
    assert result.returncode == code, (args, result)
    if code:
        assert not result.stdout
    return json.loads(result.stderr if code else result.stdout)


def reject(*args, **io):
    error = run(*args, code=1, **io)
    assert error == {"error": "keyed_stdin_requires_saved_input"}, error


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="dev")
    marker = root / "effects"
    command = ("--id", "retry", "run", "--", "sh", "-c", "printf x >> effects; cat")
    binary_input = b"\x00\xff\n"
    for data in (b"first", b"changed", binary_input, bytes((8 << 20) + 1)):
        reject(*command, input=data)
    reject("--id", "pipeline", "--native", "-c", "touch effects | cat", input=b"data")
    for path in (["/dev/zero", "/proc/version"] if sys.platform == "linux" else ["/dev/zero"]):
        with open(path, "rb") as stream:
            reject(*command, stdin=stream)

    # An idle writer cannot hold submission open. Even a closed writer with
    # queued data is not EOF, and the check must leave those bytes untouched.
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb") as pipe:
        with os.fdopen(writer, "wb") as producer:
            reject(*command, stdin=pipe)
            producer.write(binary_input)
        reject(*command, stdin=pipe)
        assert pipe.read() == binary_input

    with (root / "input").open("w+b") as stream:
        stream.write(binary_input)
        stream.seek(0)
        reject(*command, stdin=stream)
        assert stream.tell() == 0
        assert not marker.exists() and not list(home.glob("run-*"))
        assert run("jobs") == []
        stream.seek(0, os.SEEK_END)
        first = run(*command, stdin=stream)
    assert not first["duplicate"] and first["outcome"]["stdout_bytes"] == 0
    for io in ({"input": b""}, {"stdin": subprocess.DEVNULL}):
        retry = run(*command, **io)
        assert retry["duplicate"] and retry["id"] == first["id"]
    reject(*command, input=b"new input on a retry")
    assert marker.read_bytes() == b"x" and len(run("jobs")) == 1

    # A terminal is allowed, but keyed cat gets EOF instead of terminal data.
    master, slave = pty.openpty()
    try:
        os.write(master, b"pending\n")
        tty = run("--id", "terminal", "run", "--", "cat", stdin=slave)
        assert tty["outcome"]["stdout_bytes"] == 0
        assert select.select([slave], [], [], 1)[0] and os.read(slave, 100) == b"pending\n"
    finally:
        os.close(master)
        os.close(slave)

    # Unkeyed jobs still stream. Explicit saved input is part of the request
    # and takes precedence over whatever stdin the caller happens to have.
    source = run("run", "--", "cat", input=binary_input)["id"]
    saved = ("--id", "saved", "--native", "-c", f"%{source}.out | cat")
    derived = run(*saved, input=b"ignored")
    assert (home / f"run-{derived['id']}" / "out").read_bytes() == binary_input
    retry = run(*saved, input=b"also ignored")
    assert retry["duplicate"] and retry["id"] == derived["id"]
    changed = run("--id", "saved", "--native", "-c", f"%{source}.err | cat", code=1)
    assert changed["error"] == "request_conflict"
    background = run("--id", "detached", "start", "--", "cat", input=b"ignored")
    assert run("wait", background["id"])["outcome"]["stdout_bytes"] == 0
print("Retryable foreground jobs accept saved input or EOF and never consume live stdin.")
