"""Decode a real Git worktree and hand off the saved porcelain for independent review."""
import base64
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
status = "git status --porcelain=v1 -z --untracked-files=all --renames"
decode = " | records git-status"


def git(*args, code=0):
    p = subprocess.run(["git", *args], cwd=repo, env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=12)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    return p.stdout


def run(*args, data=None, who="dev", code=0):
    p = subprocess.run([binary, *map(str, args)], cwd=repo, env=dict(env, BLUSH_AS=who),
                       input=data, stdin=subprocess.DEVNULL if data is None else None,
                       capture_output=True, timeout=12)
    assert p.returncode == code and not p.stderr, (args, p.returncode, p.stdout[:200], p.stderr)
    return p.stdout


def report(*args, **options):
    return json.loads(run("--json", *args, **options))


def row(status, path, original_path=None):
    return dict(status=status, path=path, original_path=original_path)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    repo = root / "repo"
    repo.mkdir()
    config = root / "gitconfig"
    config.write_text("[user]\nname = Test\nemail = test@example.invalid\n")
    env = dict(HOME=str(root), PATH=str(root) + os.pathsep + os.environ["PATH"],
               BLUSH_HOME=str(root / "state"), GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=str(config), GIT_CEILING_DIRECTORIES=str(root))

    # Some filesystems reject non-UTF-8 names. Supply their original bytes directly.
    data = b"R  new\xff\0old\xfe\0C  copy\0source\x80\0"
    lines = run("records", "git-status", data=data).splitlines()
    assert list(map(json.loads, lines)) == [
        row("R ", {"base64": "bmV3/w=="}, {"base64": "b2xk/g=="}),
        row("C ", "copy", {"base64": "c291cmNlgA=="}),
    ]
    assert run("--private", "--native", "-c", "records git-status | records get path | records paths0",
               data=data) == b"new\xff\0copy\0"
    # Intent-to-add after a staged removal can set both columns.
    data = b"DA changed\0DR dest\0src\0DC copy\0?? original\0"
    assert list(map(json.loads, run("records", "git-status", data=data).splitlines())) == [
        row("DA", "changed"), row("DR", "dest", "src"), row("DC", "copy", "?? original"),
    ]

    git("init", "-b", "main")
    old, new = "old -> name\n", 'new "雪"\\name '
    untracked = "nested/雪 $(touch injected)\t[*?] | %1.out &\n"
    for name in ["conflict", "deleted", "edited", "mixed", old]:
        (repo / name).write_text(name + "\n")
    (repo / ".gitignore").write_text("ignored\n")
    git("add", ".")
    git("commit", "-m", "base")
    assert run("--private", "--native", "-c", status + decode) == b""

    git("checkout", "-b", "topic")
    (repo / "conflict").write_text("topic\n")
    git("commit", "-am", "topic")
    git("checkout", "main")
    (repo / "conflict").write_text("main\n")
    git("commit", "-am", "main")
    git("merge", "topic", code=1)
    git("mv", old, new)
    (repo / "added").touch()
    (repo / "mixed").write_text("index\n")
    git("add", "added", "mixed")
    (repo / "mixed").write_text("worktree\n")
    (repo / "edited").write_text("changed\n")
    (repo / "deleted").unlink()
    (repo / "nested").mkdir()
    selected = ["--help", ":(exclude)*", untracked]
    for name in selected:
        (repo / name).touch()
    paths = [name.encode() for name in selected]
    try:
        (repo / os.fsdecode(b"raw-\xff")).touch()
    except OSError as exc:
        if exc.errno not in (errno.EILSEQ, errno.EINVAL):
            raise
    else:
        selected.append({"base64": "cmF3Lf8="})
        paths.append(b"raw-\xff")
    (repo / "ignored").touch()
    expected = [row("A ", "added"), row("UU", "conflict"), row(" D", "deleted"),
                row(" M", "edited"), row("MM", "mixed"), row("R ", new, old)]
    expected.extend(row("??", path) for path in selected)
    raw = git(*status.split()[1:])
    assert run("--private", "--native", "-c", status) == raw
    ignored = run("--private", "--native", "-c", status + " --ignored" + decode)
    assert list(map(json.loads, ignored.splitlines())) == expected + [row("!!", "ignored")]
    assert not (root / "state").exists()

    # Execute the calling-shell examples from the public descriptors. Substitute
    # only the returned numeric receipts. Never put path values into shell text.
    (root / "blush").symlink_to(binary)

    def example(op, ref=None):
        command = report("describe", "records", op)["shell_example"]
        if ref:
            command = command.replace("%41.out" if op == "where" else "%42.out", ref)
        return json.loads(subprocess.check_output(["sh", "-ec", command], cwd=repo, env=env,
                                                  stdin=subprocess.DEVNULL, timeout=10))

    current = example("git-status")
    assert current["out"]["rows_state"] == "complete" and current["out"]["rows"] == expected, current
    saved = report("--native", "-c", status)
    ref = saved["out"]["ref"]
    assert base64.b64decode(report("output", saved["id"])["base64"], validate=True) == raw
    (repo / untracked).unlink()
    assert git(*status.split()[1:]) != raw

    # A failed producer must stay visible even when the last filter writes valid JSON.
    for producer, code, count in [("git -C missing status --porcelain=v1 -z", 128, 0),
                                  (f"sh -c '{status}; exit 17'", 17, len(expected) - 1)]:
        failed = report("--rows", "--native", "-c", producer + decode + " | records count", code=code)
        assert failed["failure_stage"] == 1 and failed["out"]["rows_state"] == "failed", failed
        assert failed["out"]["rows"] is None and run("--native", "-c", failed["out"]["ref"]) == f"{count}\n".encode()
        assert [s["value"] for s in failed["outcome"]["stages"]] == [code, 0, 0]

    # Any attempt to rediscover or rerun Git now would invoke this decoy.
    decoy = root / "git"
    decoy.write_text("#!/bin/sh\n: > \"$HOME/invoked\"\nexit 23\n")
    decoy.chmod(0o755)
    assert "git-status" in report("describe", "records")["arguments"][0]["choices"]
    assert b"git-status" in run("help", "records")
    report("parse", status + decode)
    report("complete", "--local", status + " | records git-")

    assert report("--rows", "--native", "-c", ref + decode)["out"]["rows"] == expected
    sent = report("--native", "-c", ref + " | @lin 'Check untracked files'")
    body = report("read", sent["id"], who="lin")["message"]["body"]
    assert body == dict(job=saved["id"], stream="out", note="Check untracked files")
    source = f"%{body['job']}.{body['stream']}"
    query = source + decode + " | records where status $1 | records get path"
    request = ("--rows", "--id", "review", "--native", "-c", query, '"??"')
    review = report(*request, who="lin")
    assert review["source"] == ref and not review["duplicate"] and review["out"]["rows"] == selected
    assert report(*request, who="lin") == dict(review, duplicate=True)
    assert run("--native", "-c", query + " | records paths0", '"!!"', who="lin") == b""

    # Return the saved selection to dev. Neither checkout change should affect its bytes.
    reply = report("--native", "-c", review["out"]["ref"] + " | @dev 'Selected paths'", who="lin")
    (repo / "--help").unlink()
    body = report("read", reply["id"])["message"]["body"]
    assert body["job"] == review["id"] and body["stream"] == "out"
    export = f"%{body['job']}.{body['stream']} | records paths0"
    assert run("--native", "-c", export) == b"".join(path + b"\0" for path in paths)
    assert run("--native", "-c", ref) == raw and not (root / "invoked").exists()
    decoy.unlink()
    filtered = example("where", current["out"]["ref"])
    assert list(map(json.loads, run("--native", "-c", filtered["out"]["ref"]).splitlines())) == selected
    attributes = example("paths0", filtered["out"]["ref"])
    assert run("--native", "-c", attributes["out"]["ref"]) == b"".join(
        path + b"\0diff\0unspecified\0" for path in paths)
    assert run("--native", "-c", export + " | git check-attr -z --stdin blush-test") == b"".join(
        path + b"\0blush-test\0unspecified\0" for path in paths)
    assert not (repo / "injected").exists()

print("Git status paths, failures, byte capture, saved selection and peer retries passed.")
