"""Check opt-in script diagnostics against real job receipts and side effects."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve(strict=True))


def run(*args, code=0):
    p = subprocess.run([binary, *args], cwd=root, env=env, input=b"",
                       capture_output=True, timeout=12)
    assert p.returncode == code, (args, p.returncode, p.stdout[:200], p.stderr[:200])
    return p


def check(text, *args, code=0, line=None, branch=None, stage=None, error="script_failed", private=False,
          guidance=()):
    if text is not None:
        source.write_text(text)
    flags = ["--private"] if private else []
    p = run("--json", "--script-errors", *flags, "script", source.name, *args, code=code)
    rows = [json.loads(row) for row in p.stdout.splitlines()]
    assert b"secret" not in p.stdout + p.stderr
    if code:
        job = rows[-1]["id"] if error == "script_failed" and not private else None
        expected = dict(error=error, line=line, branch=branch, code=code, job=job, stage=stage, hint=None)
        if guidance:
            hint = json.loads(p.stderr)["hint"]
            assert hint and all(token in hint.lower() for token in guidance), (text, hint)
            expected["hint"] = hint
        assert len(p.stderr.splitlines()) == 1 and json.loads(p.stderr) == expected, (p.stderr, expected)
    else:
        assert not p.stderr, p.stderr
    return rows


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="dev")
    source = root / "source-secret.blush"
    assert not check(None, code=1, error="io_error", guidance=("script", "caller", "absolute path"))
    source.write_text("touch ran\n")
    for args in [("script", source.name), ("--json", "--native", "-c", "touch ran"),
                 ("--json", "scripts", "show", source.name)]:
        p = run("--script-errors", *args, code=1)
        issue = json.loads(p.stderr)
        assert not p.stdout and issue["error"] == "script_errors_require_json_script"
        assert "--json --script-errors" in issue["hint"] and "scripts show" in issue["hint"]
        assert b"secret" not in p.stderr

    # A bad mode in a skipped branch is still a preflight failure.
    source.write_text("touch ran\ntrue || home --expect $1\n")
    refused = run("--json", "--script-errors", "--timeout-ms", "2000", "script", source.name,
                  "s1." + "0" * 32, code=1)
    problem = json.loads(refused.stderr)
    assert not refused.stdout and problem["line"] == 2 and problem["error"] == "job_options_only"
    assert not home.exists() and not (root / "ran").exists()

    # A native CLI child cannot inherit flags on the outer invocation.
    # Its own verb can also appear as a key or a value in the draft.
    draft = "echo 'secret red' && touch marker"
    for flags in [("--json",), ("--id", "secret"), ("--timeout-ms", "25"), ("--private",)]:
        p = run(*flags, "--native", "-c", 'b --json parse "$1"', draft, code=1)
        assert not p.stdout and b"secret" not in p.stderr
        problem = json.loads(p.stderr)
        assert problem["error"] == ("private_job_only" if flags[0] == "--private" else "terminal_options")
        assert problem["command"] == "parse" and flags[0] in problem["hint"]
        assert "blush --private --json parse LINE" in problem["hint"]
    for launch in ("b --id secret run -- touch marker", "b start -- touch marker"):
        assert not check("touch ran\n" + launch, private=True, code=1, line=2, error="private_job_only",
                         guidance=("foreground", "request keys", "stop"))
    tree = run("--private", "--json", "parse", draft)
    native = run("--native", "-c", 'b parse "$1"', draft)
    assert not native.stderr and not tree.stderr and tree.stdout == native.stdout
    parsed = json.loads(tree.stdout)
    assert parsed["line"]["stages"] == [["echo", "secret red"]]
    assert parsed["following"][0]["line"]["stages"] == [["touch", "marker"]]
    assert not (root / "marker").exists() and not home.exists()

    # Insertion after the last pipe could make the earlier redirect live.
    # The syntax error must point into the user's UTF-8 source and stop both.
    for before, after, error, words in [
        ("", "| cat", "empty_stage", ("command", "operator")),
        ("printf 雪 | ", "| cat", "empty_stage", ("command", "operator")),
        ("printf 雪 ", "| # secret", "trailing_pipe", ("after |", "same line")),
        ("printf 雪 ", "&& # secret", "trailing_condition", ("after", "&&", "||")),
        ("printf 雪 ", "'secret", "unterminated_single_quote", ("close", "single quote")),
        ("printf 雪 ", '"secret', "unterminated_double_quote", ("close", "double quote")),
        ("printf 雪 ", "\\", "dangling_escape", ("backslash", "escape")),
        ('printf "雪', "\\", "dangling_escape", ("backslash", "double quote")),
        ("printf 雪 ", "& next", "misplaced_background", ("prompt", "script", "%name")),
        ("printf 雪 & %work --id key ", "next", "misplaced_background", ("--id", "after the key")),
        ("true || jobs ", "& next", "misplaced_background", ("outside", "&&", "||")),
        ("printf 雪 && true ", "&", "conditional_background", ("&", "foreground")),
    ]:
        prefix = "printf $1 > stamp && " + before
        draft = prefix + after
        source.write_text("touch ran\n" + draft + "\n")
        p = run("script", source.name, "value-secret", code=1)
        issue = json.loads(p.stderr)
        assert not p.stdout and b"secret" not in p.stderr and not home.exists()
        assert issue == dict(error=error, byte=len(prefix.encode()), line=2, hint=issue["hint"]), issue
        assert all(word in issue["hint"].lower() for word in words), issue
        assert not (root / "ran").exists() and not (root / "stamp").exists()

    # Even an invalid branch that would be skipped must prevent all effects.
    for bad, error, *guidance in [
        ("true &&", "trailing_condition", "after", "&&", "||"),
        ("let bad-name $1", "invalid_variable", "let", "ascii", "digit"),
        ("true || printf $missing", "undefined_variable", "let", "bash -c"),
        ("true || interact vi", "terminal_options", "--json", "--timeout-ms"),
        ("true || b --json parse $value", "terminal_options", "--json", "parse line"),
        ("true || b --id parse run -- touch ran", "terminal_options", "b run", "request keys"),
        ("true || b --version", "terminal_options", "blush --private --json --version"),
        ("true || describe | records get secret", "standalone_builtin", "describe name", "b describe | b records each"),
        ("true || b --json describe | records get secret", "native_prefix", "b describe | b records each"),
        ("true || b --json jobs | records each", "native_prefix", "--json", "jobs | records each"),
        ("true || b --json jobs --history | records each", "native_prefix", "records at /jobs", "--history"),
        ("true || b --json join $value &", "native_prefix", "remove --json", "&", "foreground"),
        ("true || b --json task check out &", "native_prefix", "remove", "&", "foreground"),
        ("true || team await 10 job:1:bad:0", "invalid_stream", "team await", "mail"),
        ("true || wait %1 | cat", "standalone_builtin", "wait job", "pipe", ".out"),
        ("true || jobs &", "standalone_builtin", "jobs", "&", "foreground"),
        ("true || let key $value", "standalone_builtin", "let name value", "||", "line"),
        ("true || echo hi | cd .", "standalone_builtin", "cd dir", "pipe"),
        ("true || wait --any 1 2 3 $value", "invalid_number", "wait --any", "job"),
        ("true || wait --any 0 " + "1 " * 21, "usage", "wait --any", "20"),
        ("true || output 1 $value", "invalid_stream", "output", "out or err"),
        ("true || b --id", "native_prefix", "missing", "key"),
        ("true || b start --", "usage", "missing", "program"),
        ("true || b --id inspect run echo", "usage", "run --", "program"),
    ]:
        text = "touch ran\n  # comment\n\nlet value $1\n" + bad
        assert not check(text, "arg-secret", code=1, line=5, error=error, guidance=guidance)
    assert not home.exists() and not (root / "ran").exists()
    source.write_text("touch ran\n%1.err | cat | @peer\n")
    problem = json.loads(run("--json", "--script-errors", "script", source.name, code=1).stderr)
    assert problem["error"] == "invalid_reference" and problem["line"] == 2 and "out.ref" in problem["hint"]
    assert not home.exists() and not (root / "ran").exists()

    assert [r["code"] for r in check("true\ntrue | cat\n", private=True)] == [0, 0]
    private, = check("sh -c 'exit 7' | sh -c 'exit 17' | cat\n", private=True,
                     code=17, line=1, branch=1, stage=2)
    assert private["code"] == 17 and "id" not in private and not home.exists()

    # Both skipped branches count in the source. Neither gets a receipt.
    first, failed = check("# build\n\nlet value $1\ncd .\ntrue || touch ran && printf %s $value | "
                          "sh -c 'echo x >> starts; cat; exit 17' | cat > $2 && touch ran\ntouch ran\n",
                          "arg-secret", "path-secret", code=17, line=5, branch=3, stage=2)
    assert first["outcome"]["code"] == 0 and failed["stdout_redirected"]
    assert [stage["value"] for stage in failed["outcome"]["stages"]] == [0, 17, 0]
    assert (root / "path-secret").read_text() == "arg-secret"
    waited, = check(f"wait {failed['id']}\n", code=17, line=1, branch=1, stage=2)
    assert check("wait --any 0 $1 $2 && touch ran\n", str(failed["id"]), str(first["id"]),
                 code=17, line=1, branch=1, stage=2) == [waited]
    assert waited["id"] == failed["id"] and (root / "starts").read_text() == "x\n"
    started, stopped = check("task receipt -- sh -c 'exit 23'\ntask receipt wait\n",
                             code=23, line=2, branch=1, stage=1)
    assert started["id"] == stopped["id"] and stopped["failure_stage"] == 1

    derived, = check(f"# 雪\r\n\r\n%{first['id']}.out | sh -c 'exit 7' | cat\r\n",
                     code=7, line=3, branch=1, stage=1)
    assert derived["source"] == first["out"]["ref"]

    missing, = check("true | ./missing $1 | cat\n", "arg-secret", code=127, line=1, branch=1, stage=2)
    assert missing["outcome"]["reason"] == "launch_error"
    unopened, = check("cat < $1\n", "input-secret", code=1, line=1, branch=1)
    assert unopened["outcome"]["reason"] == "input_error"

    # A builtin failure must not inherit the preceding job or leak a recovered diagnostic.
    assert not check("cd $1\n", "dir-secret", code=1, line=1, branch=1,
                     error="directory_unavailable", guidance=("cd", "absolute"))
    assert not check("cd $1\n", "path-secret", code=1, line=1, branch=1,
                     error="not_directory", guidance=("cd", "directory"))
    prior, = check("false || cd $1 && touch ran\n", "dir-secret", code=1, line=1, branch=2,
                   error="directory_unavailable", guidance=("cd", "absolute"))
    assert prior["outcome"]["code"] == 1
    rows = check("cd $1 || true\nfalse && touch ran || true\ntrue\n", "dir-secret")
    assert [r["outcome"]["code"] for r in rows] == [0, 1, 0, 0]
    assert not (root / "ran").exists()

    # The same spelling after the command is still a filename or an argument.
    (root / "--script-errors").write_text("printf %s $1 > literal\nfalse\n")
    old = run("--json", "script", "--script-errors", "--script-errors", code=1)
    assert not old.stderr and (root / "literal").read_text() == "--script-errors"
    assert [json.loads(row)["outcome"]["code"] for row in old.stdout.splitlines()] == [0, 1]
    source.write_text("cd nowhere || true\n")
    eager = json.loads(run("--json", "script", source.name).stderr)
    assert eager == dict(error="directory_unavailable", hint=eager["hint"])
    assert "cd" in eager["hint"] and "nowhere" not in eager["hint"]

print("Script errors, branch and stage attribution, preflight, privacy and legacy behavior passed.")
