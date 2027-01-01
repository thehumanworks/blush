"""Check the process boundary between ordinary Bash and explicit native lines."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
assert shutil.which("bash"), "The dispatch tests require bash on PATH"


def run(*args, program=binary, data=b"", **changes):
    # In particular, -ic must see the same lack of job control in both runs.
    return subprocess.run([program, *args], input=data, cwd=root, env={**env, **changes},
                          start_new_session=True, capture_output=True, timeout=10)


def compare(*args, **changes):
    direct = run(*args, program="bash", BLUSH=str(binary), **changes)
    actual = run(*args, **changes)
    assert (actual.returncode, actual.stdout, actual.stderr) == (
        direct.returncode, direct.stdout, direct.stderr), (direct, actual)
    return actual


def unavailable(status):
    bad = run("-c", source, PATH=str(root))
    assert bad.returncode == status and b"bash" in bad.stderr.lower(), bad
    assert not bad.stdout and b"secret" not in bad.stderr and not (root / "ran").exists(), bad


with tempfile.TemporaryDirectory(prefix="blush dispatch ") as directory:
    root = Path(directory).resolve()
    store = root / "state"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), BLUSH_HOME=str(store),
               BLUSH="stale", LC_ALL="C", TERM="dumb")
    line = 'printf "%s" "$1"'
    assert compare("-c", line, "tool", "value").stdout == b"value"
    assert compare("-c", "false | true").returncode == 0
    compare("-c")
    compare("-c", "--help")
    compare("-c", "help")
    compare("-c", "printf bad; do")
    raw = b"""printf '%s\\0' '\xfe' "$0" "$@" "$PWD" "$BLUSH" "$X"; cat; echo err >&2; exit 37"""
    result = compare("-c", raw, b"name-\xff", b"\xfd", "", "--native", "-c", "--help", "--id",
                     "a b", "$(touch ran)", data=b"\x00\xffstdin\n", X="a b",
                     BLUSH_SHELL="invalid", BLUSH_HOME="relative", BLUSH_AS="bad/name")
    assert result.returncode == 37 and not (root / "ran").exists(), result
    if sys.platform == "linux":
        raw_path = os.fsencode(root) + b"/blush-\xff"
        shutil.copy(os.fsencode(binary), raw_path)
        assert run("-c", 'printf %s "$BLUSH"', program=raw_path).stdout == raw_path

    # Exec keeps the caller's PID and signal status across the handoff.
    with subprocess.Popen([binary, "-c", 'echo "$$"; kill -TERM "$$"'], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as child:
        output, _ = child.communicate(timeout=10)
        assert output == f"{child.pid}\n".encode() and child.returncode == -signal.SIGTERM

    # The Blood runtime can supply /dev/null for missing descriptors and
    # install its own signal handlers. Compare what survives the second exec.
    for command in ['exec "$1" -c "printf test" 1>&-', 'exec "$1" -c "read x" 0<&-',
                    'trap "" ABRT; exec "$1" -c "trap -p ABRT"']:
        direct, actual = [run("-c", command, "driver", path, program="sh") for path in ("bash", binary)]
        assert (direct.returncode, direct.stdout, direct.stderr) == (
            actual.returncode, actual.stdout, actual.stderr), (direct, actual)

    (root / ".bash_profile").write_text("echo PROFILE\n")
    (root / ".bashrc").write_text("echo RC\n")
    startup = root / "env.sh"
    startup.write_text("echo ENV\n")
    for flags, marker in [(("-c",), b"ENV"), (("-lc",), b"PROFILE"), (("-l", "-c"), b"PROFILE"),
                          (("-ic",), b"RC"), (("-i", "-c"), b"RC")]:
        result = compare(*flags, 'declare -F b; printf "%s" "$0"; exit 23', BASH_ENV=str(startup))
        assert result.returncode == 23 and marker in result.stdout.splitlines(), result

    failed = run("-c", "printf x >> attempts && false", BLUSH_SHELL="native")
    assert failed.returncode == 1 and (root / "attempts").read_bytes() == b"x", failed
    assert not store.exists()

    # Both the source and the interpreter's startup file would have effects.
    startup.write_text("echo started >> ran\n")
    source = "echo source-secret >> ran"
    for options, hint in [
        (["--json"], "--json"), (["--rows"], "--json --rows"), (["--json", "--rows"], "--json --rows"),
        (["--private"], "--private"), (["--id", "key-secret"], "--id KEY"),
        (["--timeout-ms", "5000"], "--timeout-ms MS"), (["--id", "--native"], "--id KEY"),
    ]:
        bad = run(*options, "-c", source, BASH_ENV=str(startup))
        assert bad.returncode and not bad.stdout and b"secret" not in bad.stderr, bad
        assert f"blush {hint} --native -c LINE".encode() in bad.stderr, bad
        assert not (root / "ran").exists() and not store.exists(), bad
    for selector in [("-lc",), ("-ic",), ("-l", "-c"), ("-i", "-c")]:
        bad = run("--json", *selector, source, BASH_ENV=str(startup))
        assert bad.returncode and b"--native -c" in bad.stderr and b"secret" not in bad.stderr, bad
    bad = run("--private", "--script-errors", "-c", source, BASH_ENV=str(startup))
    assert bad.returncode and b"privacy" in bad.stderr and b"secret" not in bad.stderr, bad
    assert not store.exists() and not (root / "ran").exists()
    duration = run("--timeout-ms", "-c", source)
    assert duration.returncode and b"positive" in duration.stderr, duration
    assert run("--native", "-c").returncode and not (root / "ran").exists()

    # Neither /bin/sh fallback on ENOEXEC nor re-exec of ourselves is valid.
    bash = root / "bash"
    unavailable(127)
    bash.write_text("echo fallback >> ran\n")
    bash.chmod(0o755)
    unavailable(126)
    bash.unlink()
    bash.symlink_to(binary)
    unavailable(126)
    assert not store.exists()

    # Stdin is data for -c. Bare nonterminal input doesn't select a language.
    data = b"echo stdin >> ran\n"
    bare = run(data=data)
    assert bare.returncode == 0 and bare.stdout == run("--help").stdout and bare.stdout, bare
    for option in ("-s", "-l", "-i", "--login"):
        bad = run(option, data=data)
        assert bad.returncode and b"blush bash" in bad.stderr, bad
    script = root / "input.sh"
    script.write_bytes(data)
    assert run(script).returncode and not (root / "ran").exists()

    assert run("--native", "-c", line, "tool", "value", BLUSH_SHELL="bash").stdout == b"tool"
    failed = run("--json", "--id", "-c", "--native", "-c", "false | true")
    assert failed.returncode == 1, failed
    receipt = json.loads(failed.stdout)
    assert receipt["failure_stage"] == 1 and receipt["outcome"]["code"] == 1
    assert json.loads(run("--json", "inspect", "--id", "-c").stdout) == receipt
    saved = run("task", "test", "--wait", "--", "bash", "-c", line, "tool", "--native")
    assert saved.returncode == 0 and run("task", "test", "out").stdout == b"--native", saved

print("Bash dispatch, startup, literal arguments, conflicts and native receipts passed.")
