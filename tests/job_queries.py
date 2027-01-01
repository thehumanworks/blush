"""Query a bounded snapshot of jobs through native records stages."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

binary = str(Path(sys.argv[1]).resolve(strict=True))
query = "jobs | records each | records where code 1 | records get id"


def run(*args, code=0, stdin=subprocess.DEVNULL, reject=False):
    proc = subprocess.run([binary, *map(str, args)], cwd=root, env=env, stdin=stdin,
                          capture_output=True, timeout=10)
    assert proc.returncode == (1 if reject else code), (args, proc.returncode, proc.stdout[-200:], proc.stderr)
    if reject:
        assert not proc.stdout and json.loads(proc.stderr)["error"], (args, proc)
    else:
        assert not proc.stderr, (args, proc)
    return proc.stdout


def record(*args, **opts):
    return json.loads(run("--json", *args, **opts))


def at_prompt(expected):
    master, slave = os.openpty()

    def command(line=""):
        if line:
            os.write(master, line.encode() + b"\r")
        data = b""
        deadline = time.monotonic() + 5
        while "❯ ".encode() not in data.partition(b"\x1b[?2004h")[2]:
            assert select.select([master], [], [], max(0, deadline - time.monotonic()))[0], data[-500:]
            data += os.read(master, 8192)
        return data.partition(b"\x1b[?2004l")[2].partition(b"\x1b[?2004h")[0].strip()

    try:
        with subprocess.Popen([binary, "--native"], cwd=root, env=env, pass_fds=(slave,),
                              preexec_fn=lambda: os.login_tty(slave)) as shell:
            try:
                command()
                assert b"%" + expected in command("jobs")
                assert command(query) == expected
                assert command(query.replace("jobs", "jobs --history | records at /jobs")) == expected
                os.write(master, b"\x04")
                data = b""
                while b"\r\n" not in data.partition(b"\x1b[?2004l")[2]:
                    assert select.select([master], [], [], 5)[0], data[-500:]
                    chunk = os.read(master, 8192)
                    assert chunk, data[-500:]
                    data += chunk
                assert shell.wait(timeout=5) == 0
            finally:
                shell.kill()
    finally:
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS="builder",
               TERM="xterm", PATH=directory + ":" + os.environ["PATH"])
    script = root / "check.blush"
    for name in ("jobs", "records"):
        tool = root / name
        tool.write_text("#!/bin/sh\ntouch ran\nprintf '[]\\n'\n")
        tool.chmod(0o755)

    # Invalid commands, even in skipped branches, fail before any script effects.
    for bad in ["jobs | cat", "jobs | records | cat", "jobs | 'records' each",
                "jobs | records &", "jobs --history | records &", "jobs | records < other",
                "jobs --history 1 2 | records", "jobs --history | cat", "jobs --history -1 | records",
                "jobs --history 18446744073709551616 | records", "jobs --history | records < other",
                "jobs | @lin", "jobs | records where code bad", "cat | jobs | records",
                "home | records", "inspect 1 | records", "jobs | records | ack msg"]:
        assert record("parse", bad, code=1)["diagnostic"], bad
        script.write_text(f"touch ran\n{bad}\n")
        run("script", script, reject=True)
    script.write_text(f"touch ran\ntrue || {query}\n")
    run("--private", "script", script, reject=True)
    run("--private", "--native", "-c", query, reject=True)
    run("--private", "--native", "-c", "jobs --history | records", reject=True)
    script.write_text("touch ran\nfalse && jobs --history $1 | records\n")
    run("script", script, "1 | touch ran", reject=True)
    run("--json", "--native", "-c", "jobs $1 | records", "--history", reject=True)
    assert not (root / "ran").exists() and not home.exists()

    assert record("parse", query)["diagnostic"] is None
    assert query.encode() in run("help", "jobs")
    assert "records each" in record("describe", "jobs")["summary"]
    for prefix in ("jobs | ", "jobs | rec", "jobs | records each | ",
                   "jobs --history | ", "jobs --history %12 | records at /jobs | "):
        assert [item["value"] for item in record("complete", prefix)["items"]] == ["records"]
    run("--json", "complete", "--local", "jobs | ./", reject=True)
    assert not home.exists()
    assert run("--native", "-c", "jobs | records") == b"[]\n"
    failed = record("--native", "-c", "sh -c 'echo output-secret; exit 1' arg-secret", code=1)
    assert not failed["jobs_snapshot"]
    expected = str(failed["id"]).encode()
    before = run("--json", "jobs")
    assert json.loads(before) == record("--native", "-c", "jobs") and len(json.loads(before)) == 2
    snapshot = run("--native", "-c", "jobs | records")
    assert snapshot == before and b"secret" not in snapshot
    at_prompt(expected)

    # Neither an open writer nor queued bytes may block or feed a query.
    request = ("--id", "failures", "--native", "-c", query)
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb") as source:
        with os.fdopen(writer, "wb", buffering=0) as producer:
            producer.write(b"unrelated\n")
            assert run("--native", "-c", query, stdin=source) == expected + b"\n"
            before = record("jobs")
            first = record(*request, stdin=source)
        assert source.read() == b"unrelated\n"
    assert not first["duplicate"] and first["pipeline"] == [
        {"stage": i, "program": "records"} for i in (1, 2, 3)]
    assert first["outcome"]["stages"] == [{"kind": "exit", "value": 0}] * 3
    assert first["jobs_snapshot"] and first["source"] is None
    new, *previous = record("jobs")
    assert new["id"] == first["id"] and previous == before
    assert record("inspect", first["id"]) == first
    assert run("--native", "-c", first["out"]["ref"]) == expected + b"\n"

    later = record("--native", "-c", "false", code=1)
    checkpoint = record("home", "--cursor")
    retry = record(*request)
    assert retry == dict(first, duplicate=True)
    assert run("output", first["id"]) == expected + b"\n"
    for changed in [query.replace("code 1", "code 0"), query.removeprefix("jobs | ")]:
        run(*request[:-1], changed, reject=True)
    assert record("home", "--cursor") == checkpoint

    # A literal executable with the same argv as the first filter must
    # never opt into reading workspace state or alias the query.
    single = record("--id", "single", "--native", "-c", "jobs | records count")
    literal = ("run", "--", "/proc/self/exe" if sys.platform == "linux" else binary, "--private", "records", "count")
    run("--id", "single", *literal, reject=True)
    plain = record(*literal)
    assert single["jobs_snapshot"] and not plain["jobs_snapshot"]
    assert run("output", plain["id"]) == b"0\n"

    script.write_text("let code $1\n" + query.replace("code 1", "code $code") + " > ids\n")
    assert not run("script", script, "1")
    assert (root / "ids").read_bytes().splitlines() == [str(later["id"]).encode(), expected]
    failure = record("--native", "-c", "jobs | records each | records get missing-secret | records count", code=1)
    assert "secret" not in json.dumps(failure)
    assert [s["value"] for s in failure["outcome"]["stages"]] == [0, 1, 0]
    assert json.loads(run("stderr", failure["id"], 2))["line"] == 1
    script.write_text("# stage numbers count executable filters\njobs | records each | records get missing\n")
    error = subprocess.run([binary, "--json", "--script-errors", "script", script], cwd=root, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
    assert error.returncode == 1 and json.loads(error.stderr)["stage"] == 2, error

    # Admission pushes the oldest result off the dashboard, but not out of this snapshot.
    script.write_text("true\n" * 16)
    run("script", script)
    window = record("jobs")
    assert len(window) == 16 and json.loads(run("--native", "-c", "jobs | records")) == window

    # A consumer that never drains stdout cannot pin the worker or store.
    reader, writer = os.pipe()
    with os.fdopen(reader, "rb") as source, os.fdopen(writer, "wb", buffering=0) as sink:
        os.set_blocking(writer, False)
        while sink.write(b"x" * 4096):
            pass
        os.set_blocking(writer, True)
        timed = subprocess.run([binary, "--timeout-ms", "150", "--native", "-c", "jobs | records"],
                               cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=sink,
                               stderr=subprocess.PIPE, timeout=5)
        assert timed.returncode == 124 and not timed.stderr, timed
        assert record("jobs")[0]["reason"] == "timeout"

    # A retry only returns the original receipt, even after the original
    # output has expired and the dashboard is completely different.
    script.write_text("true\n" * 64)
    run("script", script)
    expired = record(*request)
    assert expired["duplicate"] and expired["id"] == first["id"]
    assert expired["out"]["state"] == "expired"
    assert not (root / "ran").exists()

print("Job snapshots, native filters, preflight, prompt, captures and retries passed.")
