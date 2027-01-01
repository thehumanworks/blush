"""Exercise short-circuiting, inspection and preflight with real pipelines."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())


def run(*args, code=0):
    p = subprocess.run([binary, *args], cwd=root, env=env, input=b"",
                       capture_output=True, timeout=12)
    assert p.returncode == code, (args, p.returncode, p.stdout[:200], p.stderr[:200])
    return p.stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="dev")
    script = root / "check.blush"

    # Spans refer to the original UTF-8 line, even after expansion and a pipe.
    value = "x && touch ran || false"
    line = "printf 雪&&printf %s $1 | cat||git st"
    raw = line.encode()
    parsed = json.loads(run("--json", "parse", line, value))
    second, third = parsed["following"]
    assert parsed["line"]["stages"] == [["printf", "雪"]]
    assert second["line"]["stages"] == [["printf", "%s", value], ["cat"]]
    for branch, op, kind in [(second, b"&&", "And"), (third, b"||", "Or")]:
        at = raw.index(op)
        assert branch["operator"] == {"kind": kind, "start": at, "end": at + 2}
    word = second["line"]["words"][0][2]
    assert raw[word["start"]:word["end"]] == b"$1"
    result = json.loads(run("--json", "complete", line))
    assert parsed["completion"]["start"] == result["start"] == raw.index(b"st")
    assert result["end"] == len(raw) and [i["value"] for i in result["items"]] == ["status"]
    bad = line + "&&echo $missing"
    issue = json.loads(run("--json", "parse", bad, value, code=1))["diagnostic"]
    assert issue["error"] == "undefined_variable"
    assert bad.encode()[issue["start"]:issue["end"]] == b"$missing"
    assert not home.exists()
    for prefix in ["true && ex", "true || le"]:
        assert not json.loads(run("--json", "complete", prefix))["items"]

    specs = run("--json", "--native", "-c", "help jobs && describe jobs || touch ran")
    assert [json.loads(row)["name"] for row in specs.splitlines()] == ["jobs", "jobs"]
    assert not home.exists() and not (root / "ran").exists()

    # No prefix may run, even if the invalid command would have been skipped.
    for bad in ["touch ran || cat >", "touch ran || echo $missing", "touch ran || jobs | cat",
                "touch ran || let x ok", "let x ok && touch ran", "touch ran && true &",
                "touch ran & || true", "touch ran || && true", "touch ran &&", "|| touch ran"]:
        run("--native", "-c", bad, code=1)
        script.write_text(f"touch ran\n{bad}\n")
        run("script", script.name, code=1)
        assert not (root / "ran").exists(), bad
    run("--private", "--native", "-c", "touch ran || jobs", code=1)
    run("--id", "build", "--native", "-c", "touch ran && true", code=1)
    assert not (root / "ran").exists()

    # Equal precedence means that the final && sees the first success.
    assert run("--private", "--native", "-c", "cd nowhere || printf missing") == b"missing"
    run("--private", "--native", "-c", "sh -c 'exit 125' || touch ran", code=125)
    assert run("--private", "--native", "-c", "true || touch ran && printf yes") == b"yes"
    assert run("--private", "--native", "-c", "false && touch ran || printf recovered") == b"recovered"
    assert run("--private", "--native", "-c", "cat < absent || printf ok > log && cat < log") == b"ok"
    run("--private", "--native", "-c", "sh -c 'exit 19' && touch ran", code=19)
    run("--private", "--native", "-c", "sh -c 'exit 130' || touch ran", code=130)
    literal = r"""printf '<%s>' '&&' "||" \&\& \|\|&&printf '<%s>' "$1" """
    assert run("--private", "--native", "-c", literal, value) == f"<&&><||><&&><||><{value}>".encode()
    assert not (root / "ran").exists()

    # A failed build must skip the tests without truncating the last report.
    project = root / "project"
    project.mkdir()
    module = project / "model.py"
    module.write_text("answer = 42\n")
    (project / "test.py").write_text("import model\nassert model.answer == 42\nprint('passed')\n")
    script.write_text("let source $1\ncd project && python3 -m py_compile $source"
                      " && python3 test.py | cat > report\ncat report\n")
    assert run("--private", "script", script.name, module.name) == b"passed\n"
    module.write_text("answer =\n")
    assert not run("--private", "script", script.name, module.name, code=1)
    assert (project / "report").read_bytes() == b"passed\n"
    assert not home.exists()

    # Each executed pipeline has exactly one report and one durable job.
    line = "printf x | sh -c 'cat; exit 17' | cat && touch ran || ./missing || printf ok | cat"
    reports = [json.loads(row) for row in run("--json", "--native", "-c", line).splitlines()]
    failed, missing, recovered = reports
    assert [r["outcome"]["code"] for r in reports] == [17, 127, 0]
    assert [s["value"] for s in failed["outcome"]["stages"]] == [0, 17, 0]
    assert missing["outcome"]["reason"] == "launch_error"
    assert run("output", str(recovered["id"])) == b"ok"
    assert run("--native", "-c", "%9999999 || cd .") == b""
    jobs = json.loads(run("--json", "jobs"))
    assert [j["id"] for j in jobs] == [r["id"] for r in reversed(reports)]
    assert not (root / "ran").exists()

print("Conditional pipelines, inspection, preflight, build scripts and job records passed.")
