"""Exercise argument binding from parsing through real child processes."""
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
    assert p.returncode == code, (args[:2], p.returncode, p.stdout[:200], p.stderr[:200])
    return p.stdout or p.stderr


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="dev", BLUSH_PROBE="inherited")
    script = root / "build.blush"

    # Compare the inspected argv with exactly what arrives through the pipe.
    values = ["", "雪 | touch injected &\n'\" $(touch injected) * $1", "%1.out", "@lin", "--json"]
    line = r"""printf '%s\0' $1 "$2" x$2/y '$1' \$2 "\$3" $3 $4 $5 | cat"""
    expected = [*values[:2], "x" + values[1] + "/y", "$1", "$2", "$3", *values[2:]]
    parsed = json.loads(run("--json", "parse", line, *values))
    assert parsed["line"]["stages"] == [["printf", r"%s\0", *expected], ["cat"]]
    assert all(word["kind"] == "Literal" for word in parsed["line"]["words"][0])
    assert run("--private", "--native", "-c", line, *values) == b"".join(s.encode() + b"\0" for s in expected)
    assert run("--private", "run", "--", "printf", "%s", "$1") == b"$1"

    # A comment must not revive a disabled branch, including one in a
    # script. Expanded hashes are data. Failed syntax must not enter argv
    # history or let an earlier effect run during script preflight.
    commented = r"""printf '<%s>' a#b '#' \# $1 # disabled && touch ran"""
    assert run("--private", "--native", "-c", commented, "#") == b"<a#b><#><#><#>"
    script.write_text(commented + "\n")
    assert run("--private", "script", script.name, "#") == b"<a#b><#><#><#>"
    for separator in ("\n", "\r", "\r\n"):
        rejected = run("--native", "-c", "touch ran # note" + separator + "false", code=1)
        assert json.loads(rejected)["error"] == "unsupported_syntax" and not (root / "ran").exists()
    for prefix in ("--private", "--json --private", "true && --private"):
        problem = json.loads(run("--native", "-c", prefix + " run -- printf CANARY", code=1))
        assert problem["error"] == "native_option" and "CANARY" not in str(problem) and not home.exists()
    for prefix in ("b", "blush"):
        script.write_text(f"touch ran\ntrue || {prefix} --json -c 'touch CANARY'\n")
        problem = json.loads(run("script", script.name, code=1))
        assert problem["error"] == "bash_options" and problem["line"] == 2
        assert "blush --json --native -c LINE" in problem["hint"] and "CANARY" not in str(problem), problem
        assert not home.exists() and not (root / "ran").exists() and not (root / "CANARY").exists()
    for invalid in ["TOKEN='do not record' true", "export TOKEN=private", "true | # disabled",
                    "true && # disabled", "printf x > # disabled", "echo ok || set -e",
                    "history -s private", "command bash -c 'echo private'", "time bash -c true",
                    "b --private bash -c true", "b --id req task name -- echo",
                    "b --timeout-ms 5 peers", "b --native", "blush --json interact -- true", "b --json cell diff demo"]:
        script.write_text("touch ran\n" + invalid + "\n")
        assert json.loads(run("script", script.name, code=1))["error"]
        assert not home.exists() and not (root / "ran").exists()

    # The timeout bridge and native commands must agree on syntax even
    # in a skipped branch. Only the key, cell name and guest args are data.
    for prefix in ("", "b --json --timeout-ms 500 "):
        line = prefix + "task $1 --wait cell vm $2 --offline -- echo $3 $4 $5"
        parsed = json.loads(run("--json", "parse", line, "--wait", "tests", "--", "--offline", values[1]))
        assert parsed["diagnostic"] is None
        assert parsed["line"]["stages"][0][-4:] == ["echo", "--", "--offline", values[1]]
        for tail, value, error in [
            ("$1 vm tests -- echo", "cell", "dynamic_command"),
            ("--wait $1 box tests -- echo", "cell", "dynamic_command"),
            ("cell $1 tests -- echo", "box", "dynamic_command"),
            ("cell vm tests $1 -- echo", "--offline", "dynamic_command"),
            ("--wait cell box tests --offline $1 echo", "--", "dynamic_command"),
            ("cell vm tests -- e$1", "cho", "dynamic_command"),
            ("--wait cell box tests --offline -- $1", "CANARY", "dynamic_command"),
            ("cell", "", "task_usage"),
            ("cell CANARY tests -- echo", "", "task_usage"),
            ("cell box tests --offline --offline -- echo", "", "task_usage"),
            ("--wait cell vm tests --", "", "task_usage"),
            ("cell vm $1 -- echo", "-CANARY", "invalid_cell_name"),
            ("cell box tests -- ''", "", "invalid_command"),
        ]:
            script.write_text(f"touch ran\ntrue || {prefix}task key {tail}\n")
            problem = json.loads(run("script", script.name, value, code=1))
            assert problem["error"] == error and "CANARY" not in str(problem), (tail, problem)
            assert not home.exists() and not (root / "ran").exists()

    # A shell-local name shadows an inherited value only in substitutions.
    source = "雪 | touch injected &.c"
    (root / source).write_text("""
#include <stdio.h>
#include <stdlib.h>
int main(void) { puts(getenv("BLUSH_PROBE")); }
""")
    script.write_text("""let source $1
let BLUSH_PROBE $2
let label "built $BLUSH_PROBE"
clang -std=c11 ./$source -o probe
./probe
env BLUSH_PROBE=$label ./probe
./probe
""")
    output = run("--private", "script", script.name, source, values[1])
    assert output == f"inherited\nbuilt {values[1]}\ninherited\n".encode()
    assert not (root / "injected").exists()

    # The budget counts UTF-8 bytes across all lines, including bindings.
    chunk = "é" * (1 << 15)
    script.write_text("touch ran\n" + "".join(f"let v{i} $1\n" for i in range(16)))
    assert json.loads(run("script", script.name, chunk, code=1))["error"] == "binding_limit"
    assert not home.exists() and not (root / "ran").exists()
    full = "let v $1\n" * 16
    script.write_text(full + "printf ok\n")
    assert run("--private", "script", script.name, chunk) == b"ok"
    script.write_text("touch ran\n" + full + "let extra $2\n")
    error = run("--private", "script", script.name, chunk, "x", code=1)
    assert json.loads(error)["error"] == "expansion_limit" and not (root / "ran").exists()
    script.write_text("touch ran\nprintf %s $1$1\n")
    assert json.loads(run("script", script.name, chunk, code=1))["error"] == "argument_too_long"
    assert not home.exists() and not (root / "ran").exists()

    # Discovery and preflight must reject the same invalid substitution.
    for bad, value, error in [
        ("printf $2", "only", "missing_argument"),
        ("let x $BLUSH_PROBE", "x", "undefined_variable"),
        ("let bad-name x", "x", "invalid_variable"),
        ("let name", "x", "usage"),
        ("let $1 x", "name", "dynamic_command"),
        ('"$1" ran', "touch", "dynamic_command"),
        ("printf x | c$1", "at", "dynamic_command"),
        ("$1 | cat", "%1.out", "dynamic_command"),
        ("%1.out | $1", "@lin", "dynamic_command"),
        ("records $1", "count", "dynamic_command"),
        ('complete $1 "git s"', "--local", "dynamic_command"),
        ("home $1 0", "--since", "dynamic_command"),
        ("interact -- $1", "true", "dynamic_command"),
        ("b run -- $1", "true", "dynamic_command"),
        ("b $1 'touch ran'", "-c", "dynamic_command"),
        ("blush $1 -c 'touch ran'", "--native", "dynamic_command"),
        ("b --native $1 'touch ran'", "-c", "dynamic_command"),
        ("blush -l $1 'touch ran'", "-c", "dynamic_command"),
        ("b --id -c --native $1 'touch ran'", "-c", "dynamic_command"),
        ("blush --id k $1 -- echo hello", "run", "dynamic_command"),
        ("b --id --id $1 -- touch ran", "start", "dynamic_command"),
        ("blush --id --timeout-ms $1 -- touch ran", "run", "dynamic_command"),
        ("b --private run $1 true", "--", "dynamic_command"),
        ("b --timeout-ms 50 task key -- $1", "true", "dynamic_command"),
        ("task key $1 -- true", "--wait", "dynamic_command"),
        ("task key --wait $1 true", "--", "dynamic_command"),
        ("task key --wait -- $1", "true", "dynamic_command"),
        ("b --timeout-ms 500 task key $1 -- true", "--wait", "dynamic_command"),
        ("b --timeout-ms 500 task key --wait $1 true", "--", "dynamic_command"),
        ("b --timeout-ms 500 task key --wait -- $1", "true", "dynamic_command"),
        ("records where id $1", "not-json", "invalid_json"),
    ]:
        issue = json.loads(run("--json", "parse", bad, value, code=1))["diagnostic"]
        assert issue["error"] == error, (bad, issue)
        script.write_text(f"touch ran\n{bad}\n")
        result = json.loads(run("script", script.name, value, code=1))
        assert result["error"] == error and not (root / "ran").exists(), (bad, result)
    assert not home.exists()
    for flag, command, error in [
        ("--private", "echo $1 &", "private_background"),
        ("--private", "jobs", "private_job_only"),
        ("--private", "%1.out", "private_job_only"),
        ("--json", "interact vi", "terminal_options"),
    ]:
        script.write_text(f"touch ran\n{command}\n")
        assert json.loads(run(flag, "script", script.name, "test", code=1))["error"] == error
        assert not (root / "ran").exists() and not home.exists()
    script.write_text("let scratch $1\n")
    assert not run("script", script.name, values[1])
    assert json.loads(run("--native", "-c", "printf %s $scratch", code=1))["error"] == "undefined_variable"
    assert json.loads(run("--json", "jobs")) == []

    keyed = ["--json", "--id", "bind", "--native", "-c", "printf %s $1"]
    first = json.loads(run(*keyed, values[1]))
    retry = json.loads(run(*keyed[:-1], "printf %s $2", "unused", values[1]))
    assert retry["duplicate"] and retry["id"] == first["id"]
    assert run("--native", "-c", f"%{first['id']}.out") == values[1].encode()
    assert json.loads(run(*keyed, "changed", code=1))["error"] == "request_conflict"

    # The nested selector is literal. Everything after the source belongs to
    # the selected interpreter, even a flag or a value containing shell syntax.
    env = dict(env, HOME=directory, BASH_ENV=os.devnull)
    code = 'shopt -q login_shell && printf login; printf "<%s><%s>" "$0" "$1"'
    expected = f"<--native><{values[1]}>".encode()
    for selector in ("-c", "-lc", "-l -c"):
        line = f"b {selector} '{code}' --native $1"
        marker = b"" if selector == "-c" else b"login"
        assert run("--native", "-c", line, values[1]) == marker + expected
    line = """blush --json --id -c --native -c 'printf "<%s><%s>" "$1" "$2"' --native $1"""
    report = json.loads(run("--native", "-c", line, values[1]))
    assert json.loads(run("--json", "inspect", "--id", "-c"))["id"] == report["id"]
    retry = json.loads(run("--native", "-c", line.replace("--id -c", "--id $2"), values[1], "-c"))
    assert retry["duplicate"] and retry["id"] == report["id"]
    assert run("--native", "-c", report["out"]["ref"]) == expected
    assert not (root / "injected").exists()

print("Argument binding, build environment, preflight, private execution and retries passed.")
