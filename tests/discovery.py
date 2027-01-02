"""An agent and a human should see the same operations without running them."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

binary = str(Path(sys.argv[1]).resolve())


def call(*args, code=0, plain=False):
    child = subprocess.run([binary, *([] if plain else ["--json"]), *args],
                           cwd=root, env=env, capture_output=True, timeout=5)
    assert child.returncode == code, (args, child.stdout[:500], child.stderr[:500])
    if plain:
        return child.stdout
    return json.loads(child.stdout or child.stderr)


def values(line, local=False):
    result = call("complete", *(["--local"] if local else []), line)
    assert result["schema_version"] == 1 and result["end"] == len(line.encode())
    return [item["value"] for item in result["items"]]


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="reader",
               PATH=directory + ":" + os.environ["PATH"])
    (root / "git").write_text("#!/bin/sh\ntouch invoked\n")
    (root / "git").chmod(0o755)
    intro = call()
    assert intro == call("--help") and intro["version"] == call("--version")["version"]
    assert "plaintext" in intro["storage"] and "--private" in intro["options"]
    assert "inspect --id KEY" in intro["identity"]
    catalog = call("describe")
    assert intro == call("describe", "commands") == call("help", "commands")
    assert intro == call("--private", "--native", "-c", "describe commands")
    assert values("help comm") == values("describe comm") == ["commands"]
    assert "commands" not in intro["commands"] and not values("comm")
    guide = call("help", "commands", plain=True).decode()
    assert guide == call("--private", "--native", "-c", "help commands", plain=True).decode()
    assert "skills blush-triage" in guide and "help result" in guide and "b --json inspect" in guide
    for entry in catalog:
        spelling = ("b " if entry["kind"] == "cli" else "") + entry["name"]
        assert f"  {spelling}  " in guide.split("home --resume")[0].replace("\n", "  "), spelling
    mail = call("describe", "mail")
    assert mail == call("--private", "--native", "-c", "help mail") == call("help", "mail")
    assert mail["kind"] == "topic" and "mail" not in intro["commands"]
    assert values("help ma") == values("describe ma") == ["mail"]
    tools = call("describe", "tools")
    assert tools == call("--private", "--native", "-c", "help tools")
    assert tools["kind"] == "topic" and tools["example"] in call("--help", plain=True).decode()
    assert values("help too") == values("describe too") == ["tools"]
    assert not values("ma") and not values("b ma")
    mcp = call("describe", "mcp")
    assert "mcp" in intro["commands"] and "mcp servers" in intro["discovery"]
    assert mcp["kind"] == "filter" and mcp["options"] == ["--json"]
    actions = mcp["arguments"][0]["choices"]
    assert actions == ["servers", "tools", "schema", "call", "add", "rm"]
    assert b"mcp servers" in call("help", "tools", plain=True)
    overview = call("--help", plain=True)
    assert b"NAME TOOL --property VALUE" in overview
    guide = call("help", "mcp", plain=True)
    for action in actions:
        command = f"blush mcp {action}".encode()
        assert command in overview and command in guide
    for term in (b"BLUSH_MCP_CONFIG", b"notes --help", b"notes search --help", b"inputSchema"):
        assert term in guide
    assert values("help mc") == values("describe mc") == values("cat | mc") == ["mcp"]
    for prefix in ["mcp ", "b mcp ", "cat | mcp "]:
        assert values(prefix) == ["--json", *actions]
        assert values(prefix + "--json ") == actions
        assert values(prefix + "sc") == ["schema"]
        for tail in ("tools ", "schema notes ", "call notes search ", "rm notes "):
            assert not values(prefix + tail, local=True)
    assert values("mcp --he") == ["--help"]
    assert values("mcp add notes --t") == ["--transport", "--timeout-ms"]
    assert not values("mcp add notes -- serve --t")
    native = call("describe", "--native")
    bash = call("describe", "-c")
    assert native == call("help", "--native") and bash == call("help", "-c")
    assert any("--native -c LINE" in form for form in native["forms"])
    assert any("-c CODE" in form and "NAME" in form for form in bash["forms"])
    assert "Bash" in bash["summary"] and "--rows" not in bash["output"]
    for prefix in ("b ", "blush "):
        assert "-c" in values(prefix)
        for flags in ("--json ", "--json --rows "):
            options = values(prefix + flags)
            assert "--native" in options and "-c" not in options
            assert values(prefix + flags + "--native ") == ["-c"]
        assert values(prefix + "--native ") == ["-c"]
    for entry in catalog:
        if entry["kind"] == "cli":
            assert entry["example"].startswith("blush " + entry["name"])
            assert "b " + entry["name"] in entry["summary"] and "native prompt" in entry["summary"]
    # Exact help aliases work before a home exists. Source inspection keeps
    # the supplied spelling, including offsets after the CLI prefix.
    for name in ("inbox", "jobs", "web", "mcp", "exit", "fg", "run", "scripts", "grant"):
        spec = call("help", name)
        assert call(name, "--help") == call("--private", "--native", "-c", f"b {name} --help") == spec
        assert json.loads(call("--native", "-c", f"b --json {name} --help", plain=True)) == spec
        source = f"b {name} --help"
        parsed = call("parse", source)["line"]
        assert parsed["stages"] == [[name, "--help"]]
        assert parsed["words"][0][1]["start"] == source.index("--help")
    assert call("--native", "-c", "inbox --help || exit --help") == call("describe", "inbox")
    assert call("--native", "-c", "help --h || help inbox") == call("describe", "inbox")
    assert call("--native", "-c", "inbox $1", "--help", code=1)["command"] == "inbox"
    assert call("--native", "-c", "b run $1", "--help", code=1)["command"] == "run"
    assert call("--id", "test", "inbox", "--help", code=1)["error"] == "job_options_only"
    assert call("--rows", "wait", "--help", code=1)["error"] == "rows_require_json_job"
    assert values("inbox --h") == values("true && b --json run --he") == ["--help"]
    assert set(values("jobs --h")) == {"--help", "--history"}
    for command in ("output", "stderr", "b run"):
        assert not values(command + " --help ", local=True)
    assert not values("run --he") and not values("read --he")
    assert not home.exists()
    # Discover before opening a home or choosing an executable to run.
    link = call("describe", "inspect")["result"]
    schema = call(*link["describe"])
    assert schema == call("--private", "--native", "-c", "help result") == call("help", "result")
    assert schema["x-blush-result-version"] == link["version"] == 1 and schema["$ref"] == link["schema"]
    assert {"--scope", "--expect", "--wait", "--since", "--storage", "--resume", "--cursor"} <= set(values("home --"))
    assert call("complete", "home --expect ")["expected"] == "token"
    assert call("complete", "home --since ")["expected"] == "cursor"
    assert not values("home --expect ")
    assert "result" in values("describe res") and b"failure_stage" in call("help", "result", plain=True)
    assert not home.exists()
    for entry in catalog:
        if "result" not in entry:
            continue
        info = entry["result"]
        assert info["version"] == link["version"] and info["describe"] == link["describe"]
        refs = [info["schema"], *info.get("actions", {}).values()]
        if "with_private" in info:
            refs.append(info["with_private"])
        assert all(ref in {"#/$defs/" + key for key in schema["$defs"]} for ref in refs)
    for name in ("run", "start", "inspect", "wait", "task", "cancel"):
        assert call("describe", name)["result"]["schema"] == link["schema"]
    assert call("describe", "run")["result"]["with_private"] == "#/$defs/outcome"
    assert call("describe", "task")["result"]["actions"] == dict(out="#/$defs/window", err="#/$defs/window")
    task = call("describe", "task")
    assert "cell" in task["arguments"][1]["choices"]
    assert "task KEY [--wait] cell vm|box NAME [--offline] -- PROGRAM [ARG...]" in task["forms"]
    assert "--json task KEY --wait cell vm|box NAME [--offline] -- PROGRAM [ARG...]" in tools["forms"]
    for topic in ("task", "cell", "tools"):
        assert b"task guest.1 --wait cell vm tests --offline -- make test" in call("help", topic, plain=True)
    assert call("describe", "await")["result"]["schema"] == "#/$defs/wake"
    assert call("describe", "output")["result"]["schema"] == "#/$defs/window"
    assert intro["commands"] == [s["name"] for s in catalog if s["kind"] != "external"]
    published = Path(__file__).resolve().parents[1] / "site" / "catalog.json"
    assert schema == json.loads(published.with_name("result.v1.json").read_text(encoding="utf-8")), \
        "Refresh with ./blush --json describe result | python3 -m json.tool --indent 2 > site/result.v1.json"
    assert catalog == json.loads(published.read_text(encoding="utf-8")), (
        "Refresh the docs with ./blush --json describe | python3 -m json.tool --indent 2 > site/catalog.json"
    )
    records = call("describe", "records")
    operations = {op["operation"]: op for op in records["operations"]}
    assert list(operations) == records["arguments"][0]["choices"]
    for prefix in ["records ", "help records ", "describe records "]:
        choices = call("complete", prefix)["items"]
        assert [(c["value"], c["summary"]) for c in choices] == [
            (name, op["summary"]) for name, op in operations.items()]
    assert not values("help git ") and not values("describe records count ")
    for name, op in operations.items():
        assert call("describe", "records", name) == call("--native", "-c", "help records " + name) == op
        assert call("--private", "records", "--help", name) == op
        assert call("--native", "-c", "records --help " + name) == op
        text = call("help", "records", name, plain=True)
        for key in ("summary", "input", "output", "example", "shell_example"):
            assert op[key].encode() in text
        assert all(error.encode() in text for error in op["errors"])
    for op in ("git-status", "paths0"):
        assert {"redirected_source", "failed_source"} <= set(operations[op]["errors"])
    for form in [("records", "--help"), ("help", "records"), ("describe", "records")]:
        assert call("--timeout-ms", "50", *form, "where") == operations["where"]
        assert call("--id", "test", *form, "where", code=1)["error"] == "job_options_only"
    assert call("--timeout-ms", "50", "records", "count", code=1)["error"] == "job_options_only"
    # A lookup works with no home or search path and leaves stdin untouched.
    for args in (["describe", "records", "where"], ["--native", "-c", "help records where"],
                 ["records", "--help", "where"]):
        with tempfile.TemporaryFile() as source:
            source.write(b'{"x":1}\n')
            source.seek(0)
            data = subprocess.check_output([binary, "--private", "--json", *args], cwd=root,
                                           env={}, stdin=source, timeout=5)
            assert source.tell() == 0 and json.loads(data) == operations["where"]
    assert call("help", "paths0", code=1)["error"] == "unknown_command"
    assert call("describe", "records", "bad", code=1)["error"] == "unknown_operation"
    assert call("parse", "help records wh", code=1)["diagnostic"]["incomplete"]
    assert call("parse", "describe records bad", code=1)["diagnostic"] == dict(
        error="unknown_operation", start=17, end=20, incomplete=False)
    for line in ("send lin ++ true", "team reply review ++ true", "team send-output lin ++ 1 out"):
        at = line.index("++")
        assert call("parse", line, code=1)["diagnostic"] == dict(
            error="invalid_mail_topic", start=at, end=at + 2, incomplete=False)
    assert call("records", "--help") == records
    (root / "blush").symlink_to(binary)
    for name, rows in {"each": [1, 2], "get": ["a b"], "at": [7],
                       "match": [{"outcome": {"code": 1}}], "count": [2]}.items():
        data = subprocess.check_output(["sh", "-ec", operations[name]["shell_example"]],
                                       cwd=root, env=env, stdin=subprocess.DEVNULL, timeout=5)
        assert list(map(json.loads, data.splitlines())) == rows
    assert not home.exists()
    assert call("describe", "refs") == call("help", "%41.err") == call("help", "@lin")
    assert "blush %JOB.err" in call("describe", "refs")["forms"]
    assert call("describe", "refs") == call("help", "%tests.err")
    assert "duplicate=true" in call("describe", "refs")["output"]
    assert b"--id ci42.note --native -c" in call("help", "--id", plain=True)
    assert "& %tests" in call("describe", "script")["summary"]
    line = "printf 雪 & %tests"
    job = call("parse", line)["line"]
    assert job["job_binding"] == dict(name="tests", start=len(line.encode()) - 6, end=len(line.encode()))
    assert job["background"] and job["stages"] == [["printf", "雪"]]
    keyed = line + ' --id "$1.tests"'
    parsed = call("parse", keyed, "run34")["line"]
    request = parsed["request"]
    assert parsed["stages"] == job["stages"] and parsed["job_binding"] == job["job_binding"]
    assert job["request"] is None and request["key"] == "run34.tests"
    assert request["start"] == keyed.encode().index(b"--id")
    start, end = (request["word"][field] for field in ("start", "end"))
    assert keyed.encode()[start:end] == b'"$1.tests"'
    assert "make test & %tests --id $1.tests" in call("describe", "script")["summary"]
    assert values("help --i") == ["--id"]
    assert call("help", "--id") == call("describe", "--id")
    assert "& %name --id KEY" in call("help", "--id")["summary"]
    assert "Inspection reports duplicate=false" in call("describe", "--id")["output"]
    assert values(line + " ") == values(line + " --i") == ["--id"]
    assert not values("cat < input & %copy ")
    assert call("complete", line + " --id ")["expected"] == "key"
    for key in ["$run.tests", '"$run.tests"']:
        assert call("complete", line + " --id " + key)["expected"] == "key"
    for invalid in ["jobs", "true && false", "%2.err | @x"]:
        assert call("complete", invalid + " & %test --i", code=1)["error"] == "no_completion"
    assert not values(line + " --id ", local=True)
    for prefix in ["", "b ", "blush ", "b --json "]:
        assert {"cell", "team", "task", "tasks"} <= set(values(prefix))
        assert values(prefix + "task test ") == call("describe", "task")["arguments"][1]["choices"]
        assert not values(prefix + "task ", local=True)
    assert values("b --json --rows task test ") == ["--wait", "wait"]
    assert values("b --json --rows task test w") == ["wait"]
    for prefix in ("task test ", "b --json --rows task test "):
        assert values(prefix + "--w") == ["--wait"]
        assert values(prefix + "--wait ") == ["--", "cell"]
        assert values(prefix + "--wait -") == ["--"]
        assert values(prefix + "--wait c") == ["cell"]
        assert call("parse", prefix + "--wait -- printf 42")["diagnostic"] is None
    for prefix in ("task test ", "blush --json task test --wait ", "b --json --rows task test --wait "):
        assert values(prefix + "ce") == ["cell"]
        assert values(prefix + "cell ") == ["vm", "box"]
        for backend in ("vm", "box"):
            assert values(prefix + "cell " + backend[0]) == [backend]
            cell = prefix + "cell " + backend + " "
            assert call("complete", cell)["expected"] == "cell"
            assert values(cell + "tests --o") == ["--offline"]
            assert values(cell + "tests --offline ") == ["--"]
            guest = cell + "tests --offline -- "
            assert call("complete", guest)["expected"] == "program"
            assert not values(guest + "git ", local=True)  # Never offer local files in a guest.
            assert call("parse", guest + "git status")["diagnostic"] is None
            issue = call("parse", guest, code=1)["diagnostic"]
            assert issue["error"] == "task_usage" and issue["incomplete"]
    for prefix in ("", "b --json --rows "):
        issue = call("parse", prefix + "task test --wait --", code=1)["diagnostic"]
        assert issue["error"] == "task_usage" and issue["incomplete"]
    bad = "task test --wait echo wrong"
    error = call("parse", bad, code=1)["diagnostic"]
    assert bad[error["start"]:error["end"]] == "echo"
    assert call("complete", "--local", bad + " ", code=1)["error"] == "no_completion"
    # A rejected guest request must never suggest running the program on the host.
    guest = "task secret.key cell vm secret.cell --offline -- echo secret.arg"
    for args in (("--private", *guest.split()), ("--private", "--native", "-c", guest),
                 ("--native", "-c", "b --private " + guest)):
        issue = call(*args, code=1)
        assert issue["error"] == "private_job_only" and "secret" not in str(issue)
        assert "guest" in issue["hint"] and "run --" not in issue["hint"]
    for rejected in ("b --private " + guest + " | wc", "b --timeout-ms 10 " + guest + " > result"):
        issue = call("--native", "-c", rejected, code=1)
        assert issue["error"] == "guest_standalone" and "secret" not in str(issue)
        assert "privacy" in issue["hint"] and "task KEY --" not in issue["hint"]
    host = call("--private", "task", "test", "--", "echo", code=1)
    assert "blush --private run -- PROGRAM" in host["hint"]
    for args in (("task", "secret.key", "cell", "box"),
                 ("--native", "-c", "task test cell secret.backend tests -- echo"),
                 ("--native", "-c", "b --timeout-ms 1000 task test --wait cell vm tests --secret -- echo")):
        issue = call(*args, code=1)
        assert issue["error"] == "task_usage" and issue["command"] == "task" and "secret" not in str(issue)
        assert "cell vm|box NAME [--offline] -- PROGRAM" in issue["hint"] and "KEY -- PROGRAM" not in issue["hint"]
    command = "b --json --rows --timeout-ms 1000 task check --wait -- printf 42"
    assert call("parse", command)["diagnostic"] is None
    assert "--help" in values("b --json ") and "--help" not in values("b --json --rows ")
    for prefix in ("b --h", "blush --json --he", "true && b --json --hel"):
        edit = call("complete", prefix)
        assert [item["value"] for item in edit["items"]] == ["--help"]
        assert call("parse", prefix[:edit["start"]] + "--help")["diagnostic"] is None
    # An empty stage and a partially typed stage must agree about the source.
    for source in ("describe", "b --json describe", "true || help mail", "blush --json jobs",
                   "inspect 1", "jobs | records where", "b --help"):
        for suffix in ("|", " | ", " | rec"):
            assert call("complete", source + suffix, code=1)["error"] == "no_completion"
    for source in ("jobs", "b jobs --history", "task check out", "%1.err", "%build.out",
                   "'describe'", "true && 'jobs'", "printf x | records count"):
        assert "records" in values(source + " | ")
        assert values(source + " | rec") == ["records"]
    assert "git" in values("'jobs' | ") and values("jobs | ") == ["records"]
    assert set(values("b --json cell ")) == {"new", "fit", "check", "offer", "list", "show"}
    assert values("cell check candidate tests ") == ["--"]
    assert call("complete", "cell offer candidate tests ")["expected"] == "branch"
    assert values("true && b cell new tests --h") == ["--head"]
    assert values("cell vm tests --o") == ["--offline"]
    assert values("cell box tests --offline ") == ["--"]
    assert values("blush team send-output @lin evidence task:ci ") == ["out", "err"]
    assert values("team send-stderr @lin evidence task:ci f") == ["failure"]
    assert values("team read evidence ") == values("read evidence ")
    assert call("complete", "team send ")["expected"] == "peer"
    assert call("complete", "cell fit combined tests ")["expected"] == "cell"
    assert not home.exists()
    for suffix in [" $1 key", " '--id' key", " --id bad/key", " --id ok --id again", " --id key | cat"]:
        assert call("parse", line + suffix, "--id", code=1)["diagnostic"]
    uses = call("parse", "wait --any 100 %tests %lint")["line"]
    assert uses["job_refs"] == [dict(argument=3, name="tests"), dict(argument=4, name="lint")]
    assert uses["words"][0][3]["kind"] == "Job"
    assert call("parse", "%tests.err | cat")["line"]["words"][0][0]["kind"] == "Saved"
    assert call("parse", "'%tests.err'")["line"]["words"][0][0]["kind"] == "Literal"
    let = call("describe", "let")
    assert values("let --") == let["options"] == ["--any", "--id"]
    assert values("let --a") == ["--any"] and values("let --i") == ["--id"]
    assert [arg["name"] for arg in let["arguments_with_option"]] == ["%name", "timeout_ms", "job"]
    lookup, = let["option_forms"]
    assert lookup["option"] == "--id" and [arg["name"] for arg in lookup["arguments"]] == ["%name", "key"]
    assert b"let --id %NAME KEY" in call("help", "let", plain=True)
    for command in ["script", "inspect", "--id"]:
        assert "let --id" in call("describe", command)["summary"]
    assert call("complete", "let --id ")["expected"] == "%name"
    assert call("complete", "let --id %test ")["expected"] == "key"
    assert call("complete", "let --id %test ci42.tests ")["expected"] == "end of command"
    lookup = call("parse", "let --id %test $1.tests", "ci42")["line"]
    assert lookup["job_binding"] == dict(name="test", start=9, end=14)
    assert lookup["stages"][0][-1] == "ci42.tests" and lookup["request"] is None
    assert not lookup["background"] and not lookup["job_refs"]
    assert call("complete", "let --any ")["expected"] == "%name"
    assert call("complete", "let --any %pick ")["expected"] == "timeout_ms"
    assert call("complete", "let --any %pick 10 ")["expected"] == "job"
    assert values("let --any %pick 10 %x %y --ex") == ["--except"]
    assert not values("let --any %pick 10 %x --ex")
    assert not values("let --any %pick 10 42 %042 --except ")
    assert values("let --any %pick 10 %x %y --except ") == ["%x", "%y"]
    assert not values("let --any %pick 10 %x %y --except %y ")
    assert not values("let --any %pick 10 1 %x --except 2 ")
    assert values("let --any %pick 10 1 2 %x --except 3 3 ") == ["%1", "%2"]
    assert call("complete", "let --any %pick 10 %x --except " + "%y " * 20)["expected"] == "end of command"
    selection = call("parse", "let --any %pick 0 %x %y --except %previous")["line"]
    assert selection["job_binding"]["name"] == "pick" and not selection["background"]
    assert selection["job_refs"] == [dict(argument=i, name=n) for i, n in [(4, "x"), (5, "y"), (7, "previous")]]
    line = "let --any %pick 0 1 2 --except 333 1"
    bad = call("parse", line, code=1)["diagnostic"]
    assert bad["error"] == "invalid_exclusion" and line[bad["start"]:bad["end"]] == "333"
    assert values("help ref") == ["refs"] and "refs" not in values("ref")
    problem = call("--native", "-c", "%41.err | tail | @lin", code=1)
    assert problem["error"] == "invalid_reference" and "out.ref" in problem["hint"]
    assert call("--private", "--native", "-c", "%1.out | cat", code=1)["error"] == "private_job_only"
    script_help = call("describe", "script")
    assert "--script-errors" in intro["options"] and "--script-errors" in script_help["summary"]
    assert "let src $1" in script_help["input"] and "$src" in script_help["input"]
    assert "err.ref" in call("describe", "inspect")["output"]
    diagnostic = call("describe", "stderr")
    assert "launch_error" in diagnostic["summary"] and diagnostic["options"] == ["--id"]
    assert [arg["name"] for arg in diagnostic["arguments_with_option"]] == ["key", "stage"]
    assert diagnostic["arguments_with_option"][1] == diagnostic["arguments"][1]
    assert b"stderr task:translate failure" in call("help", "stderr", plain=True)
    assert values("stderr %build f") == values("stderr --id --id f") == values("stderr task:build f") == ["failure"]
    assert call("parse", "stderr task:$1 2", "build")["line"]["job_refs"] == []
    for command in ["inspect", "wait", "cancel", "output", "invocation"]:
        assert call("parse", command + " task:build", code=1)["diagnostic"]["error"] == "invalid_number"
    assert values("stderr --i") == ["--id"] and not values("stderr --id ", local=True)
    assert diagnostic["arguments"][1]["hints"] == ["failure"]
    assert call("describe", "send-stderr")["arguments"][-2:] == diagnostic["arguments"]
    assert values("send-stderr lin report %build ") == values("send-stderr lin report task:build f") == ["failure"]
    assert call("parse", "send-stderr lin report %build failure")["line"]["job_refs"] == [dict(argument=3, name="build")]
    assert b"task:KEY STAGE|failure" in call("help", "team", plain=True)
    assert call("parse", "stderr $1 key failure", "--id", code=1)["diagnostic"]["error"] == "dynamic_command"
    assert call("parse", "stderr --id $1 failure", "--id")["line"]["job_refs"] == []
    assert call("parse", "stderr %build failure")["line"]["job_refs"] == [dict(argument=1, name="build")]
    assert values("%41.") == ["%41.out", "%41.err"]
    assert values("%41.o") == values("%0041.o") == ["%41.out"]
    assert not values("%") and not values("%1.s") and not values(f"%{2**64}.")
    for name in ["git", "output", "reply"]:
        spec = call("describe", name)
        assert spec == call("help", name)
        assert spec["example"].encode() in call("help", name, plain=True)
    assert call("--native", "-c", "help git") == call("describe", "git")
    assert values("git st") == ["status"]
    assert "git-status" in call("describe", "git")["summary"]
    git_rows = "git status --porcelain=v1 -z | records git-status | records "
    assert values(git_rows + "where ") == ["status", "path", "original_path"]
    assert values(git_rows + "where status '\"??\"' | records get p") == ["path"]
    assert values(git_rows + "at /o") == ["/original_path"]
    assert values(git_rows + "get path | records p") == ["paths0"]
    assert not values("jobs | records p")
    assert "paths0" in call("describe", "records")["output"]
    assert not values(git_rows + "get path | records get ")
    assert not values("git status | records get ")
    assert not values("'records' git-status | records get ")
    assert not (root / "invoked").exists()
    assert values("output %1 e") == ["err"]
    output = call("describe", "output")
    assert values("output %1 ") == output["arguments"][1]["choices"]
    assert values("output --w") == output["options"] == ["--wait"]
    waiting = output["arguments_with_option"]
    assert [arg["name"] for arg in waiting] == ["timeout_ms", "job", "stream", "offset", "limit"]
    assert [arg["required"] for arg in waiting] == [True, True, False, False, False]
    assert not waiting[3]["hints"] and output["arguments"][2]["hints"] == ["tail"]
    assert b"output --wait TIMEOUT_MS JOB [out|err [OFFSET [LIMIT]]]" in call("help", "output", plain=True)
    assert call("complete", "output --wait ")["expected"] == "timeout_ms"
    assert call("complete", "output --wait 10 ")["expected"] == "job"
    assert values("output --wait 10 %1 ") == values("output %1 ")
    assert values("output %1 out ") == ["tail"] and not values("output --wait 10 %1 out ")
    assert values("output %1.e") == ["%1.err"]
    assert values("output %1.err ") == ["tail"]
    assert call("complete", "output --wait 10 %1.err 99 ")["expected"] == "limit"
    for line in ["output %1.err out", "output --wait 1 %1.err tail", "output %1.out 42 5 6"]:
        assert call("parse", line, code=1)["diagnostic"]
    assert call("complete", "output --wait 0 1 out 0 ")["expected"] == "limit"
    assert call("complete", "output --wait 0 1 out 0 1 ")["expected"] == "end of command"
    assert call("parse", "output $1 1 %1", "--wait", code=1)["diagnostic"]["error"] == "dynamic_command"
    assert call("parse", "output --wait $1 $2 $3 $4 $5", "0", "%1", "err", "4", "2")["diagnostic"] is None
    wait = call("describe", "wait")
    assert values("wait --a") == wait["options"] == ["--any"]
    assert [(arg["name"], arg["variadic"]) for arg in wait["arguments_with_option"]] == [
        ("timeout_ms", False), ("job", True)]
    assert b"wait --any TIMEOUT_MS JOB..." in call("help", "wait", plain=True)
    assert call("complete", "wait --any ")["expected"] == "timeout_ms"
    full = "wait --any 123 " + "%1 " * 20
    assert call("complete", full)["expected"] == "end of command"
    assert call("parse", full)["diagnostic"] is None
    assert call("parse", full + "2", code=1)["diagnostic"]["start"] == len(full)
    assert call("parse", "wait $1 1 2", "--any", code=1)["diagnostic"]["error"] == "dynamic_command"
    assert call("parse", "wait --any 0", code=1)["diagnostic"]["incomplete"]
    assert call("--private", "wait", "--any", "0", "1", code=1)["error"] == "private_job_only"
    assert set(values("jo")) == {"jobs", "join"}
    assert values("jobs ") == values("jobs --hi") == ["--history"]
    assert call("complete", "jobs --history ")["expected"] == "before"
    assert call("describe", "jobs")["arguments_with_option"][0]["name"] == "before"
    assert "history.next" in call("describe", "jobs")["output"]
    assert "--rows" in intro["options"]
    for name in ["run", "--native", "jobs", "inspect", "wait"]:
        output_help = call("describe", name)["output"]
        assert "--rows" in output_help
        assert all(term in output_help for term in ("16 KiB", "out.rows_state=failed", "out.rows=null", "out.ref"))
        assert b"out.rows_state" in call("help", name, plain=True)
    assert "records at /jobs" in call("complete", "jobs --history | ")["items"][0]["summary"]
    assert b"history.more" in call("help", "jobs", plain=True)
    assert call("parse", "jobs --history $1", "%41")["diagnostic"] is None
    assert call("--private", "jobs", "--history", code=1)["error"] == "private_job_only"
    assert values("'ex'") == [] and values("'git' st") == []
    assert call("complete", "complete --local ")["expected"] == "line"
    for name in ["unknown", "", "git status", "../git"]:
        assert call("describe", name, code=1)["error"] == "unknown_command"
    assert not (root / "invoked").exists()
    (root / "-R").touch()
    assert values("rm -", local=True) == ["./-R"]
    path = "a'b | touch injected & 雪"
    (root / path).write_text("safe")
    (root / "a\x1b[2J").touch()
    assert not values("cat a")
    replacement, = values("cat a", local=True)
    assert call("parse", "cat " + replacement)["line"]["stages"] == [["cat", path]]
    assert values("git add one two a", local=True) == [replacement]
    inspect = call("describe", "inspect")
    assert values("inspect ", local=True) == values("inspect --i") == inspect["options"] == ["--id"]
    assert inspect["arguments_with_option"][0]["name"] == call("complete", "inspect --id ")["expected"] == "key"
    assert not values("inspect --id ", local=True) and not home.exists()
    invocation = call("describe", "invocation")
    assert "invocation JOB" in inspect["summary"] and "trusted home" in invocation["summary"]
    assert invocation["options"] == values("invocation --i") == ["--id"]
    assert invocation["arguments"] == inspect["arguments"]
    assert invocation["arguments_with_option"] == inspect["arguments_with_option"]
    assert call("complete", "invocation --id ")["expected"] == "key"
    assert not values("invocation --id ", local=True) and not home.exists()
    assert call("parse", "invocation %build")["line"]["job_refs"] == [dict(argument=1, name="build")]
    assert call("parse", "invocation --id $1", "--id")["line"]["job_refs"] == []
    assert call("parse", "invocation $1 key", "--id", code=1)["diagnostic"]["error"] == "dynamic_command"
    assert not values("let --id %pick ", local=True) and not home.exists()
    cd = call("describe", "cd")["summary"]
    assert all(name in cd for name in ("empty_directory", "directory_replaced", "no_working_directory"))
    assert call("complete", "cd ")["expected"] == "directory"
    assert call("parse", 'cd "$1"', "", code=1)["diagnostic"] == dict(
        error="empty_directory", start=3, end=7, incomplete=False)
    assert call("parse", "inspect --id $1", "--id")["diagnostic"] is None
    assert call("parse", "inspect $1 3", "--id", code=1)["diagnostic"]["error"] == "dynamic_command"
    assert call("parse", "inspect --id $1", "a/b", code=1)["diagnostic"]["error"] == "invalid_label"
    assert call("--private", "inspect", "--id", "build", code=1)["error"] == "private_job_only"
    home.mkdir(mode=0o700)
    (home / "mail-v1").mkdir()
    assert not values("%", local=True) and not list((home / "mail-v1").iterdir())
    for n in range(30):
        (root / f"many-{n:02}").touch()
    page = call("complete", "--local", "cat many-")
    assert page["more"] and len(page["items"]) == 24
    for invalid in ["%1.err | @lin " + "x" * 16400, "%1.err | @lin '" + '"' * 8400 + "'",
                    "jobs --history -1", "jobs --history 18446744073709551616", "jobs --history 1 2",
                    "inspect --id", "inspect --id a b", "true || inspect --id bad/key",
                    "invocation --id", "invocation 1 extra", "true || invocation --id bad/key",
                    "invocation 1 | cat", "invocation %unknown", "invocation 1 > leak",
                    "cd ''", 'true || cd ""', 'let dir ""\ncd $dir',
                    "help records bad", "describe records count extra", "false && help git paths0",
                    "true || describe records wh", "cat | records --help", "records --help bad",
                    "jobs --help | records each", "inbox --help &", "inbox --help extra", "inbox '--help'",
                    "wait --any", "wait --any 0", "wait --any -1 2", "wait --any 0 1 2 %bad",
                    "echo hi | @lin", "%1.err | @lin one two", "exit", "send @@lin id 1", "send @ id 1", "read id typo",
                    "send lin id nope", "output 1 invalid", "output 1 out 0 0", "wait 1 2"]:
        script = root / "broken.blush"
        script.write_text(f"touch ran\n{invalid}\n")
        call("script", script.name, code=1)
        assert not (root / "ran").exists(), invalid
    for line in ["true || send lin test $1", "false && reply parent test $1"]:
        script.write_text(f"touch ran\n{line}\n")
        assert call("script", script.name, r'{"\udfff":1}', code=1)["error"] == "invalid_json"
        assert not (root / "ran").exists()
    assert call("jobs") == []
    script.write_text("exit --help\nlet --help && inbox --help\n")
    assert call("script", script.name, plain=True) == b"".join(
        call("help", verb, plain=True) for verb in ["exit", "let", "inbox"])
    assert call("jobs") == []
    assert call("--native", "-c", "cat " + replacement, plain=True) == b"safe"
    assert not (root / "injected").exists()
    job = call("jobs")[0]["id"]
    assert values("jobs --history %", local=True) == values("inspect %", local=True) == [f"%{job}"]
    assert values("output --wait 0 %", local=True) == values("output %", local=True) == [f"%{job}"]
    assert values("wait --any 10 7 %", local=True) == [f"%{job}"]
    assert not values("wait --any 10 7 %")
    assert not values("output --wait 0 %")
    assert values(f"%{job}.e", local=True) == [f"%{job}.err"]
    assert values(f"\\%{job}.e", local=True) == []
    assert values(f"%{job}.e") == [f"%{job}.err"]
    call("send", "reader", "review", "null")
    assert values("reply re", local=True) == ["review"]
    assert not values("reply re") and call("home")["pending"] == ["review"]
    assert len(call("jobs")) == 1
    assert not (root / "invoked").exists()
    # A real message ID can be spelled --help. Neither transport may silently
    # replace an acknowledgment with a successful help request.
    call("send", "reader", "--help", "true")
    call("send", "reader", "--hello", "true")
    assert set(values("reply --he", local=True)) == {"--help", "--hello"}
    assert values("reply --help ") == values("reply review ")
    assert call("--native", "-c", "read --help")["message"]["id"] == "--help"
    assert call("ack", "--help")["id"] == "--help"
    assert call("--native", "-c", "ack --hello")["id"] == "--hello"
    assert call("home")["pending"] == ["review"]

    # Local keys come from the current identity, including requests made
    # with --id. No filename or local inbox entry is a team operand.
    call("--id", "ci.test", "run", "--", "true")
    assert not values("task ci.") and not values("await 5 task:ci.")
    assert not call("--private", "complete", "--local", "task ci.")["items"]
    assert values("b --json task ci.", local=True) == values("tasks ci", local=True) == ["ci.test"]
    assert values("await 5 task:ci.", local=True) == ["task:ci.test"]
    assert not values("stderr task:ci.")
    assert values("stderr task:ci.", local=True) == values("send-stderr @lin report task:ci.", local=True) == ["task:ci.test"]
    line = "printf 雪 && blush team send-output @lin report task:ci."
    result = call("complete", "--local", line)
    assert result["start"] == line.encode().index(b"task:") and result["argument"] == 4
    assert [item["value"] for item in result["items"]] == ["task:ci.test"]
    for line in ["team read re", "team send a", "cell show a", "task ci.test wait ", "true & %x --id ci"]:
        assert not values(line, local=True), line
    env["BLUSH_AS"] = "reader0"
    assert not values("task ", local=True)
    assert not values("team send-stderr @lin report task:ci.", local=True)
    assert not values("stderr task:ci.", local=True)

    # These names still run executables on PATH when typed without a prefix.
    (root / "check.py").write_text("print(42)")
    for name in ("start", "run", "mail"):
        (root / name).symlink_to(sys.executable)
        assert call("--native", "-c", f"{name} -- check.py", plain=True) == b"42\n"

print("Safe command discovery, local completion and whole-script preflight passed.")
