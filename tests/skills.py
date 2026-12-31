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
    assert record("--private", "-c", "skills") == index
    choices = record("complete", "skills ")["items"]
    assert [item["value"] for item in choices] == spec["arguments"][0]["choices"]
    assert [(item["value"], item["summary"]) for item in choices] == [
        (skill["name"], skill["description"]) for skill in index["skills"]]
    assert {"blush-triage", "blush-follow"} <= {item["value"] for item in choices}

    for skill in index["skills"]:
        assert set(skill) == {"name", "description"}
        name = skill["name"]
        assert name.encode() in run("skills")
        doc = record("skills", name)
        for key in ("version", "schema_version", "source"):
            assert doc[key] == index[key]
        assert doc["name"] == name and doc["description"] == skill["description"]
        raw = run("skills", name)
        assert b"inspect --id KEY" in raw
        if name == "blush-follow":
            assert b"%tests --id $1.tests" in raw and b"let --id %tests $1.tests" in raw
        else:
            assert b"stderr --id KEY failure" in raw and b"stderr JOB failure" in raw
            assert b"directory_unavailable" in raw and b"invocation JOB" in raw
            assert b"directory_replaced" in raw and b"no_working_directory" in raw
        assert raw == doc["markdown"].encode() == run("--private", "-c", "skills $1", name)
        assert raw.endswith(b"\n") and b"\x1b" not in raw and b"Project content" not in raw
        # The portable file uses YAML plain names and JSON-quoted descriptions.
        header, body = raw.decode().removeprefix("---\n").split("\n---\n\n", 1)
        key, desc = header.splitlines()
        assert key == "name: " + name and json.loads(desc.removeprefix("description: ")) == skill["description"]
        assert body.startswith("# ") and "blush --json" in body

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
    build = record("--id", "ci.test", "-c", cmd, who="builder", code=17)
    report = record("inspect", build["id"], who="reviewer")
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

print("Single-binary skill discovery, portable export and scoped handoff passed.")
