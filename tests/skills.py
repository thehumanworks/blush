"""A standalone binary can teach a workflow without loading tools or opening a home."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def run(*args, code=0, who=None):
    env = isolated if who is None else dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS=who)
    child = subprocess.run([binary, *map(str, args)], cwd=root, env=env,
                           input=b"", capture_output=True, timeout=10)
    assert child.returncode == code, (args, child.returncode, child.stderr[:300])
    if code and not child.stdout:
        return json.loads(child.stderr)["error"]
    assert not child.stderr, (args, child.stderr[:300])
    return child.stdout


def record(*args, **kwargs):
    return json.loads(run("--json", *args, **kwargs))


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    binary = root / "blush"
    shutil.copyfile(sys.argv[1], binary)
    binary.chmod(0o755)
    home = root / "state"
    isolated = dict(PATH=directory, BLUSH_AS="bad identity", BLUSH_HOME=str(home), TERM="xterm")
    decoy = root / "skills"
    decoy.write_text("#!/bin/sh\n: > executed\n")
    decoy.chmod(0o755)
    for folder in [root, root / ".agents" / "skills" / "blush-triage"]:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text("Project content must never be a built-in skill.\n")

    intro = record("--help")
    assert "skills" in intro["commands"] and b"skills" in run("--help")
    spec = record("describe", "skills")
    index = record("skills")
    assert index["source"] == "builtin" and index["schema_version"] == 1
    assert index["version"] == intro["version"] and not spec["effects"]
    assert record("--private", "--native", "-c", "skills") == index
    choices = record("complete", "skills ")["items"]
    assert [item["value"] for item in choices] == spec["arguments"][0]["choices"]
    assert [(item["value"], item["summary"]) for item in choices] == [
        (skill["name"], skill["description"]) for skill in index["skills"]]
    assert {"blush-triage", "blush-follow", "blush-cells", "blush-mcp"} <= {item["value"] for item in choices}

    for skill in index["skills"]:
        assert set(skill) == {"name", "description"}
        name = skill["name"]
        assert name.encode() in run("skills")
        doc = record("skills", name)
        for key in ("version", "schema_version", "source"):
            assert doc[key] == index[key]
        assert doc["name"] == name and doc["description"] == skill["description"]
        raw = run("skills", name)
        assert b"inspect --id" in raw
        if name == "blush-follow":
            assert b"%tests --id $1.tests" in raw and b"let --id %tests $1.tests" in raw
        elif name == "blush-mcp":
            for action in ("servers", "tools", "schema", "call"):
                assert f"blush mcp {action}".encode() in raw
            assert b"inputSchema" in raw and b"plaintext" in raw
        elif name == "blush-cells":
            assert b'"$BLUSH"' in raw and b"b --json inspect --id check" in raw
        elif name == "blush-triage":
            assert b"stderr --id KEY failure" in raw and b"stderr JOB failure" in raw
            assert b"directory_unavailable" in raw and b"invocation JOB" in raw
            assert b"directory_replaced" in raw and b"no_working_directory" in raw
        assert raw == doc["markdown"].encode() == run("--private", "--native", "-c", "skills $1", name)
        assert raw.endswith(b"\n") and b"\x1b" not in raw and b"Project content" not in raw
        # The portable file uses YAML plain names and JSON-quoted descriptions.
        header, body = raw.decode().removeprefix("---\n").split("\n---\n\n", 1)
        key, desc = header.splitlines()
        assert key == "name: " + name and json.loads(desc.removeprefix("description: ")) == skill["description"]
        assert body.startswith("# ") and "--json" in body

    script = root / "unknown.blush"
    script.write_text("skills\ntrue || skills $1\n")
    for unknown in ["../SKILL.md", "blush-tr", "blush-triage | echo", ""]:
        assert run("skills", unknown, code=1) == "unknown_skill"
        assert run("script", script, unknown, code=1) == "unknown_skill"
    assert run("skills", "blush-follow", "extra", code=1) == "usage"
    assert not home.exists() and not (root / "executed").exists()

    # Rehearse a real handoff using the skill's contract. Stage 1's
    # diagnostic stays out of the message and a retried send has one ID.
    cmd = "sh -c 'echo unrelated >&2; echo x >> launches' | sh -c 'echo failure >&2; exit 17' | cat"
    build = record("--id", "ci.test", "--native", "-c", cmd, who="builder", code=17)
    report = record("inspect", build["id"], who="reviewer")
    combined = record("--native", "-c", report["err"]["ref"], who="reviewer")
    assert sorted(base64.b64decode(combined["base64"]).splitlines()) == [b"failure", b"unrelated"]
    number = report["failure_stage"]
    assert number == build["failure_stage"] == 2
    stage = record("stderr", build["id"], "failure", who="reviewer")
    assert record("stderr", "--id", "ci.test", "failure", who="builder") == stage
    raw = base64.b64decode(stage["base64"], validate=True)
    assert not stage["truncated"] and stage["offset"] == 0 and stage["total"] == len(raw)
    assert raw == b"failure\n"
    send = ("send-stderr", "builder", "stage-2", stage["id"], stage["stage"])
    receipt = record(*send, who="reviewer")
    assert receipt["duplicate"] is False
    assert record(*send, who="reviewer") == dict(receipt, duplicate=True)
    delivered = record("read", receipt["id"], who="builder")["message"]
    assert delivered["body"] == stage and delivered["stage_stderr"] == dict(job=build["id"], stage=2)
    assert (root / "launches").read_text() == "x\n"

    # Every call rejoins. Both local checks pass, but together they exceed the budget.
    project = root / "project"
    project.mkdir()
    env = dict(HOME=directory, BLUSH_HOME=str(root / "team"), PATH=os.environ["PATH"],
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    for name in ("build", "review"):
        (project / name).write_text("1\n")
    (project / "check").write_text(
        'sum=$(($(cat build) + $(cat review)))\n'
        'printf "%s\\000%s\\n" "$BLUSH_CELL" "$sum"\ntest "$sum" -le 3\n')
    for args in (["init", "-q", "--template="], ["add", "."],
                 ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=project, env=env, check=True, timeout=10)

    def joined(*args, cell=None, code=0):
        entry = ["cell", "enter", cell] if cell else ["join", "lead"]
        cmd = [binary, *entry, "--", "bash", "-c", 'b "$@"', "b", *args]
        p = subprocess.run(cmd, cwd=project, env=env, input=b"", capture_output=True, timeout=15)
        assert p.returncode == code and not p.stderr, (cmd, p)
        return p.stdout

    def b(*args, **kwargs):
        return json.loads(joined("--json", *args, **kwargs))

    cells = {name: b("cell", "new", name) for name in ("build", "review")}
    jobs = {}
    for name, cell in cells.items():
        (Path(cell["work"]) / name).write_text("2\n")
        jobs[name] = b("task", "check", "--wait", "--", "sh", "check", cell=name)["id"]
        assert b("inspect", "--id", "check", cell=name)["id"] == jobs[name]
        assert b("task", "check", "wait", cell=name)["outcome"]["code"] == 0

    assert jobs["build"] == jobs["review"]
    b("team", "send-output", "@review", "result.1", "task:check", "out", cell="build")
    assert not b("inbox", cell="review")["messages"]
    assert b("await", "0", "team:result.1", cell="review")["source"] == "team:result.1"
    message = b("team", "read", "result.1", cell="review")["message"]
    origin = cells["build"]
    assert message["sender"] == "build"
    assert message["output"] == dict(cell="build", base=origin["base"], instance=origin["instance"],
                                     job=jobs["build"], stream="out")
    body = message["body"]
    data = base64.b64decode(body["base64"], validate=True)
    assert body["state"] == "eof" and body["offset"] == 0 and body["total"] == len(data)
    assert data == b"build\x003\n"
    b("team", "ack", "result.1", cell="review")
    fit = b("cell", "fit", "candidate", "build", "review")["fit"]
    assert b("cell", "show", "candidate")["cell"]["fit"] == fit
    assert joined("cell", "enter", "candidate", "--", "sh", "check", code=1) == b"candidate\x004\n"
    # A passing editable copy must not authorize offering the failing fit.
    edited = Path(b("cell", "show", "candidate")["cell"]["work"])
    (edited / "review").write_text("1\n")
    assert joined("cell", "enter", "candidate", "--", "sh", "check") == b"candidate\x003\n"
    b("cell", "check", "candidate", "verify.1", "--", "sh", "check")
    failed = b("task", "verify.1", "wait", code=1)
    receipt = b("cell", "check", "candidate", "verify.1")
    assert receipt["job"] == failed and receipt["input"]["tree"] == fit["tree"] and not receipt["passed"]

print("Single-binary skill discovery, portable export, handoff and cell fit passed.")
