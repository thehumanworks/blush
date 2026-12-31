"""Follow nested JSON from raw records through a saved job handoff."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())


def run(*args, data=b"", stdin=None, who="builder", code=0, error=None, line=None):
    p = subprocess.run([binary, *args], cwd=root, input=data if stdin is None else None,
                       stdin=stdin, capture_output=True, timeout=12,
                       env=dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS=who))
    assert p.returncode == (1 if error else code), (args, p.returncode, p.stdout[:200], p.stderr)
    if error:
        expected = {"error": error}
        if line is not None:
            expected["line"] = line
        assert json.loads(p.stderr) == expected, (args, p.stderr)
    else:
        assert not p.stderr, (args, p.stderr)
    return p.stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    spec = json.loads(run("--json", "describe", "records"))
    assert {"at", "match"} <= set(spec["arguments"][0]["choices"])
    help_text = run("help", "records")
    assert "JSON Pointer" in spec["summary"] and spec["example"].encode() in help_text
    assert b"~1" in help_text and b"~0" in help_text and b"stderr JOB 2" in help_text
    for op in ("at", "match"):
        assert json.loads(run("--json", "complete", "records " + op + " "))["expected"] == "pointer"
    assert json.loads(run("--json", "complete", "records match /a "))["expected"] == "value"
    assert json.loads(run("--json", "complete", "records at /a "))["expected"] == "end of command"
    roots = b'null\n[1]\nfalse\n'
    assert run("records", "at", "", data=roots) == roots
    assert run("records", "match", "", "[1]", data=roots) == b"[1]\n"
    row = b'{"":{"a/b":{"~1":[0,{"~":1,"~":2}]}},"//a~1b/~01/1/~0":3}\n'
    path = "//a~1b/~01/1/~0"
    assert run("records", "at", path, data=row) == b"2\n"
    assert run("records", "match", path, "2", data=row) == row
    assert run("records", "get", path, data=row) == b"3\n"
    assert run("records", "where", path, "3", data=row) == row
    assert not run("records", "match", path, "2.0", data=row)

    # Array index restrictions never apply to object keys.
    for key in ["", "-", "01", "+1", "2", str(2**64 - 1), str(2**64)]:
        obj = json.dumps({key: 1}, separators=(",", ":")).encode() + b"\n"
        data = obj + b"[1,1]\n"
        assert run("records", "at", "/" + key, data=data, error="missing_field", line=2) == b"1\n"
        assert run("records", "match", "/" + key, "1", data=data) == obj
    present = b'{"a":[null]}\n'
    data = present + b'{"a":null}\n{}\n'
    assert run("records", "at", "/a/0", data=data, error="missing_field", line=2) == b"null\n"
    assert run("records", "match", "/a/0", "null", data=data + b"bad\n",
               error="invalid_json", line=4) == present
    deep = b"[" * 32 + b"0" + b"]" * 32
    assert run("records", "at", "/0" * 32, data=deep) == b"0\n"
    assert not run("records", "match", "/0" * 33, "0", data=deep)

    # A malformed argument must be rejected before even one input byte is read.
    with tempfile.TemporaryFile(dir=root) as source:
        source.write(b"bad\n")
        source.seek(0)
        for error, *args in [
            ("invalid_pointer", "at", "a/b"), ("invalid_pointer", "at", "/a/~"),
            ("invalid_pointer", "match", "/bad~2", "1"), ("invalid_json", "match", "/x", "bad"),
            ("invalid_pointer", "at", "/" * 4000 + "~"),
            ("usage", "at"), ("usage", "match", "/x"), ("usage", "at", "/x", "1"),
        ]:
            assert not run("records", *args, stdin=source, error=error)
            assert source.tell() == 0, args

    script = root / "select.blush"
    for stage, args, word, error in [
        ("at '/雪~'", (), "'/雪~'", "invalid_pointer"),
        ("match $1 $2", ("bad", "null"), "$1", "invalid_pointer"),
        ("match $1 $2", ("/x", "bad"), "$2", "invalid_json"),
    ]:
        command = "printf 雪 | records " + stage + " | cat"
        issue = json.loads(run("--json", "parse", command, *args, code=1))["diagnostic"]
        start = command.encode().index(word.encode())
        assert issue == dict(error=error, start=start, end=start + len(word.encode()), incomplete=False), issue
        script.write_text("touch ran\ntrue || " + command + "\n")
        assert not run("script", script.name, *args, error=error)
        assert not (root / "ran").exists()

    key = "雪 | touch injected &"
    value = "$(touch injected)\n'$1' * %1.out"
    script.write_text("let path $1\nprintf %s $3 | records match $path $2 | records at $path\n")
    out = run("--private", "script", script.name, "/" + key, json.dumps(value), json.dumps({key: value}))
    assert json.loads(out) == value and not (root / "injected").exists() and not home.exists()

    # A reviewer can locate the middle stage's failure from the saved reports alone.
    good = run("--json", "-c", "true | cat")
    failed = run("--json", "-c", "printf %s $1 | sh -c 'cat >&2; exit 17' | cat", value, code=17)
    reports = good + failed
    pointer = "/outcome/stages/1/value"
    selected = run("records", "match", pointer, "17", data=reports)
    assert json.loads(selected) == json.loads(failed)
    saved = json.loads(run("--json", "run", "--", "printf", "%s", reports.decode()))
    sent = json.loads(run("--json", "-c", saved["out"]["ref"] + " | @lin"))
    mail = run("--json", "read", sent["id"], who="lin")
    job = json.loads(run("records", "at", "/message/body/job", data=mail, who="lin"))
    pipeline = f"%{job}.out | records match {pointer} 17 | records at /err/ref"
    ref = json.loads(run("-c", pipeline, who="lin"))
    assert ref == json.loads(failed)["err"]["ref"]
    assert run("-c", ref, who="lin") == value.encode() and not (root / "injected").exists()

print("Nested records, pointer diagnostics, script bindings and saved report handoff passed.")
