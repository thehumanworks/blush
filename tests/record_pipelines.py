"""Run real tools, inspect their records and prove data stays on the data pipe."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())


def run(*args, code=0, data=b"", error=None):
    p = subprocess.run([binary, *args], cwd=root, env=env, input=data,
                       capture_output=True, timeout=12)
    assert p.returncode == (1 if error else code), (args, p.returncode, p.stdout[:200], p.stderr[:200])
    if error:
        assert not p.stdout and json.loads(p.stderr)["error"] == error, p
    return p.stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), PATH=directory + ":" + os.environ["PATH"])
    decoy = root / "records"
    decoy.write_text("#!/bin/sh\nprintf external\n")
    decoy.chmod(0o755)
    # Invalid operations must stop the whole script before its first effect.
    for bad in ["records bad", "records get", "records count extra", "records where x not-json",
                "records each extra | cat", "records where x | cat",
                "records git-status extra", "jobs | records git-status", "records paths0 extra",
                "jobs | records each | records paths0"]:
        script = root / "bad.blush"
        prefix = "" if bad.startswith("jobs") else "cat log | "
        script.write_text("touch ran\n" + prefix + bad + "\n")
        run("--private", "script", script.name, code=1)
        assert not (root / "ran").exists()
        info = json.loads(run("--json", "parse", bad, code=1))
        assert info["diagnostic"]["incomplete"] == (bad == "records get"), info
        if bad.startswith("jobs"):
            assert info["diagnostic"]["error"] == "expected_json_filter"
    cursor = json.loads(run("--json", "parse", "records where key ", code=1))
    assert cursor["diagnostic"]["start"] == len("records where key ")
    for line in ["records count ", "records each ", "records get x ", "records where x 1 "]:
        assert json.loads(run("--json", "complete", line))["expected"] == "end of command"
    assert json.loads(run("--json", "complete", "cat f | records w"))["items"][0]["value"] == "where"
    assert not json.loads(run("--json", "complete", "jobs | records git-"))["items"]
    assert json.loads(run("--json", "complete", "records git-status "))["expected"] == "end of command"
    assert run("--private", "--native", "-c", "'records' count") == b"external"
    assert run("--private", "--native", "-c", "records count", data=b"42\n") == b"1\n"
    assert not home.exists()

    # A compiler emits a Unicode filename and literal shell text via the build reporter.
    name = "雪 | touch injected &.c"
    (root / name).write_text("int broken = ;\n")
    (root / "build.py").write_text(
        "import json, subprocess, sys\n"
        "for path in sys.argv[1:]:\n"
        "    child = subprocess.run(['clang', '-fsyntax-only', './' + path], capture_output=True)\n"
        "    print(json.dumps({'path': path, 'code': child.returncode}, ensure_ascii=False))\n"
    )
    (root / "valid.c").write_text("int ok;\n")
    build = "python3 build.py valid.c '" + name + "'"
    filters = "records where code 1 | records get path"
    assert json.loads(run("--native", "-c", build + " | " + filters)) == name
    report = json.loads(run("--json", "--native", "-c", build))
    saved = f"%{report['id']}.out | {filters}"
    assert json.loads(run("--native", "-c", saved)) == name
    assert run("--native", "-c", saved + " | records count") == b"1\n"
    keyed = ["--json", "--id", "select", "--native", "-c", saved]
    first = json.loads(run(*keyed))
    again = json.loads(run(*keyed))
    assert first["program"] == "records" and again["duplicate"] and first["id"] == again["id"]
    run(*keyed[:-1], saved.replace("code 1", "code 0"), code=1)
    assert not (root / "injected").exists()

    bad = json.loads(run("--json", "--native", "-c", "echo malformed | records | records count", code=1))
    assert [s["value"] for s in bad["outcome"]["stages"]] == [0, 1, 0]
    assert json.loads(run("--native", "-c", f"%{bad['id']}.err")) == {"error": "invalid_json", "line": 1}
    jobs = run("--json", "jobs")
    ids = run("--private", "--native", "-c", "records each | records where code 1 | records get id", data=jobs)
    assert ids.splitlines() == [str(bad["id"]).encode()], ids

    # A saved producer's failure is outside the new pipeline. Never turn
    # its valid-looking prefix (or redirected stdout) into a clean report.
    raw = b"?? staged\0"
    failed = json.loads(run("--json", "--native", "-c", "sh -c 'cat; exit 17'", data=raw, code=17))
    redirected = json.loads(run("--json", "--native", "-c", "cat > redirected", data=raw))
    assert run("--native", "-c", failed["out"]["ref"] + " | cat") == raw
    for job, message in [(failed, "failed_source"), (redirected, "redirected_source")]:
        for prefix in ["", "cat | "]:
            query = job["out"]["ref"] + " | " + prefix + "records git-status | records count"
            run("--json", "--rows", "--id", "unused", "--native", "-c", query, error=message)
            query = job["out"]["ref"] + " | " + prefix + "records paths0 | touch leaked"
            run("--json", "--id", "unused", "--native", "-c", query, error=message)
    assert not (root / "leaked").exists()
    run("--json", "inspect", "--id", "unused", error="request_not_found")
    partial = json.loads(run("--json", "--rows", "--native", "-c", "cat | records git-status",
                             data=raw + b"R  incomplete\0", code=1))
    assert partial["failure_stage"] == 2 and partial["out"]["rows_state"] == "failed"
    assert partial["out"]["rows"] is None
    ref = partial["out"]["ref"]
    run("--json", "--rows", "--native", "-c", ref + " | records count", error="failed_source")
    assert json.loads(run("--native", "-c", ref + " | cat"))["path"] == "staged"
    assert run("--native", "-c", ref + " | 'records' count") == b"external"
    assert run("--native", "-c", partial["err"]["ref"] + " | records get line") == b"2\n"
    accepted = json.loads(run("--json", "--native", "-c", "cat", data=raw))
    capture = home / f"run-{accepted['id']}/out"
    query = accepted["out"]["ref"] + " | records git-status"
    key = ["--json", "--rows", "--id", "saved-status", "--native", "-c", query]
    result = json.loads(run(*key))
    capture.write_bytes(raw[:-2])
    run("--json", "--native", "-c", query, error="incomplete_stream")
    assert json.loads(run(*key)) == dict(result, duplicate=True)

    # Only the producer knows whether EOF followed a successful exit.
    failed = json.loads(run("--json", "--native", "-c", "sh -c 'cat; exit 17' | records paths0",
                            data=b'"kept"\n', code=17))
    assert failed["failure_stage"] == 1
    assert run("--native", "-c", failed["out"]["ref"] + " | cat") == b"kept\0"
    run("--json", "--native", "-c", failed["out"]["ref"] + " | records count", error="failed_source")
    paths = json.loads(run("--json", "--rows", "--native", "-c", "cat | records paths0", data=b'"ok"\n'))
    assert paths["out"]["rows_state"] == "invalid_json" and paths["out"]["rows"] is None
    assert run("--native", "-c", paths["out"]["ref"] + " | cat") == b"ok\0"

    # A foreground filter sees a supervisor pipe even if the shell echoes
    # its output to a terminal. Check direct and supervised output.
    master, slave = os.openpty()
    try:
        control = br'"\u001b[2J"'
        for args, data in [(["records", "paths0"], control), (["--native", "-c", "cat | records paths0"], control),
                           (["--native", "-c", "touch ran && 'cat' | records paths0"], control),
                           (["script", "-"], b"touch ran\ncat | records paths0\n")]:
            p = subprocess.run([binary, *args], cwd=root, env=env, input=data,
                               stdout=slave, stderr=subprocess.PIPE, timeout=5)
            assert p.returncode == 1 and b"binary_terminal" in p.stderr, p
            assert not (root / "ran").exists()
            assert not select.select([master], [], [], 0)[0]
        subprocess.run([binary, "--native", "-c", "cat | records paths0 > names"], cwd=root, env=env,
                       input=control, stdout=slave, stderr=subprocess.PIPE, timeout=5, check=True)
        assert (root / "names").read_bytes() == b"\x1b[2J\0"
    finally:
        os.close(master)
        os.close(slave)

print("Build records, saved pipelines, discovery, preflight, retry and stage status passed.")
