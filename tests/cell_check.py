"""Check and offer the frozen fit through separate processes and real Git refs."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, cwd=None, code=0, error=None, discard=False):
    p = subprocess.run([binary, "--json", *args], cwd=cwd or source, env=env, input=b"",
                       stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=30)
    if error:
        assert p.returncode == 1 and not p.stdout and json.loads(p.stderr)["error"] == error, p
        return
    assert p.returncode == code and not p.stderr, p
    if not discard:
        return json.loads(p.stdout)


def terminal(*args, code=0):
    master, slave = os.openpty()
    try:
        p = subprocess.run([binary, *args], cwd=source, env=env, input=b"", stdout=slave, timeout=5)
        assert p.returncode == code
        os.set_blocking(master, False)
        output = bytearray()
        try:
            while chunk := os.read(master, 4096):
                output.extend(chunk)
        except BlockingIOError:
            pass
        return output
    finally:
        os.close(slave)
        os.close(master)


def git(*args, cwd=None):
    return subprocess.check_output(["git", "-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
                                    "-c", "core.hooksPath=/dev/null", *args],
                                   cwd=cwd or source, env=env, text=True, timeout=20).strip()


def checkout():
    return (git("rev-parse", "HEAD"), git("symbolic-ref", "HEAD"), git("diff", "HEAD"),
            (source / ".git/index").read_bytes(), (source / ".git/logs/HEAD").read_bytes())


def offer(key, branch="review/mix", **kwargs):
    return call("cell", "offer", "mix", key, branch, **kwargs)


with tempfile.TemporaryDirectory(prefix="check two ") as directory:
    root = Path(directory).resolve()
    source, effects = root / "source code", root / "effect file"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), BLUSH_HOME=str(root / "state"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
    source.mkdir()
    git("init", "-q", "--template=")
    for name in ("left", "right", "empty"):
        (source / name).touch()
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    for name in ("left", "right"):
        work = Path(call("cell", "new", name)["work"])
        (work / name).write_text(name + "\n")
    mix = call("cell", "fit", "mix", "left", "right")
    candidate, tree = Path(mix["work"]), mix["fit"]["tree"]
    # Neither the editable checkout nor its surviving objects are evidence.
    git("reset", "--hard", "HEAD", cwd=candidate)
    git("update-ref", "-d", "refs/blush/fit/result", cwd=candidate)
    git("prune", "--expire=now", cwd=candidate)
    (source / "left").write_text("staged")
    git("add", "left")
    (source / "left").write_text("unstaged")
    before = checkout()
    refs = git("for-each-ref")
    hook = source / ".git/hooks/reference-transaction"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch {shlex.quote(str(root / 'hook'))}\nexit 1\n")
    hook.chmod(0o755)

    check = ("cell", "check", "mix")
    words = ["", "a b", "$(touch nope)", "a\nb", "--"]
    argv = [sys.executable, "-c", """
import json, pathlib, subprocess, sys
with open(sys.argv[1], 'a') as f:
    f.write('+')
pathlib.Path('untracked').write_text('build output')
print(json.dumps([sys.argv[2:], pathlib.Path('left').read_text(), pathlib.Path('right').read_text(),
                  subprocess.check_output(['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'], text=True).splitlines()]))
""", str(effects), *words]
    launch = (*check, "verify", "--", *argv)
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(lambda _: call(*launch), range(3)))
    done = call("task", "verify", "wait", cwd=root)
    assert {r["job"]["id"] for r in reports} == {done["id"]}
    assert sum(not r["job"]["duplicate"] for r in reports) == 1
    assert call(*launch)["job"] == dict(done, duplicate=True) and effects.read_text() == "+"
    call(*launch, "changed", error="request_conflict")
    receipt = call(*check, "verify", cwd=root)
    assert receipt["key"] == "verify" and receipt["timeout_ms"] == 0
    assert receipt["passed"] and receipt["job"] == done and receipt["argv"] == argv
    assert receipt["input"] == dict(cell="mix", instance=mix["instance"], source=str(source),
                                    source_id=mix["source_id"], base=base, tree=tree)
    assert receipt["observation"]["state"] == "clean"
    assert call("invocation", "--id", "verify", cwd=root)["check"] == receipt["input"]
    commit = receipt["observation"]["commit"]
    output = base64.b64decode(call("task", "verify", "out")["base64"])
    assert json.loads(output) == [words, "left\n", "right\n", [commit, tree]]
    assert git("for-each-ref") == refs and checkout() == before

    # A second passing check of the same tree sees a different HEAD. Recover
    # both after losing a launch receipt, including the terminal readback.
    call(*check, "other", "--", "git", "rev-parse", "HEAD", discard=True)
    call("task", "other", "wait")
    other = call(*check, "other")
    assert other["passed"] and other["input"] == receipt["input"]
    second = other["observation"]["commit"]
    assert second != commit and base64.b64decode(call("task", "other", "out")["base64"]) == (second + "\n").encode()
    for key, sha in (("verify", commit), ("other", second)):
        shown = terminal(*check, key)
        assert f"checked commit {sha}".encode() in shown
        assert f"b cell offer mix {key} review/mix".encode() in shown

    call("cell", "check", "left", "plain", "--", "true", error="cell_fit_required")
    call(*check, "missing", error="request_not_found")
    call("task", "plain", "--", "true")
    call("task", "plain", "wait")
    call(*check, "plain", "--", "true", error="request_conflict")
    offer("plain", error="cell_check_invalid")

    filter_cmd = f"touch {shlex.quote(str(root / 'filter'))}; echo left"
    for key, script, code, state in [
        ("fail", "exit 23", 23, "clean"),
        ("edit", f"""echo 'left filter=spy' > .git/info/attributes
git config filter.spy.clean {shlex.quote(filter_cmd)}
echo fake > left""", 125, "changed"),
        ("stage", "echo staged > left && git add left && echo left > left", 125, "changed"),
        ("moved", "cp -R . ../copy && mv ../work ../old && mv ../copy ../work && echo moved > left", 125, "changed"),
        ("intent", "git rm --cached empty && git add -N empty", 125, "changed"),
        ("hidden", "git update-index --assume-unchanged left && echo fake > left", 125, "changed"),
        ("gone", "rm .git/index", 125, "unavailable"),
    ]:
        call(*check, key, "--", "sh", "-ec", script, discard=True)
        waited = call("task", key, "wait", code=code)
        result = call(*check, key)
        assert not result["passed"] and result["observation"]["state"] == state, result
        assert result["job"] == waited
        assert waited["outcome"]["stages"] == [dict(kind="exit", value=23 if key == "fail" else 0)]
        if key in ("edit", "gone"):
            # The process exited zero. Its checkout still failed verification.
            assert f"check {state} 125".encode() in terminal("task", key, "wait", code=125)
        offer(key, error="cell_check_failed")
    assert not (root / "filter").exists() and git("for-each-ref") == refs

    # A competing Git process holds the branch lock before its ref is visible.
    with subprocess.Popen(["git", "-c", "core.hooksPath=/dev/null", "update-ref", "--stdin"],
                          cwd=source, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
        other.stdin.write(f"start\ncreate refs/heads/race {base}\nprepare\n")
        other.stdin.flush()
        assert other.stdout.readline() == "start: ok\n" and other.stdout.readline() == "prepare: ok\n"
        offer("verify", "race", error="cell_offer_failed")
        assert other.communicate("commit\n", timeout=10)[0] == "commit: ok\n" and other.returncode == 0
    offer("verify", "race", error="cell_branch_exists")
    assert git("rev-parse", "race") == base
    offer("verify", cwd=candidate, error="cell_wrong_source")
    offer("verify", "refs/heads/main", error="invalid_cell_branch")
    # The source identity survives ordinary edits, but not a new clone
    # at the same absolute path and commit.
    original = root / "original"
    source.rename(original)
    git("clone", "-q", original, source, cwd=root)
    assert git("rev-parse", "HEAD") == base
    offer("verify", error="cell_wrong_source")
    source.rename(root / "other checkout")
    original.rename(source)
    linked = root / "linked"
    git("worktree", "add", "--detach", str(linked), "HEAD")
    git("switch", "--orphan", "reserved", cwd=linked)
    offer("verify", "reserved/topic", error="cell_branch_exists")
    git("worktree", "remove", str(linked))
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: offer("verify", discard=True), range(2)))
    saved = offer("verify")
    assert saved == dict(cell="mix", key="verify", job=done["id"], branch="review/mix",
                         base=base, tree=tree, commit=commit, duplicate=True)
    assert git("rev-parse", "review/mix") == commit
    assert git("show", "-s", "--format=%T %P", commit) == f"{tree} {base}"
    offer("other", error="cell_branch_exists")
    assert checkout() == before and not (root / "hook").exists()
    git("branch", "existing", commit)
    assert offer("verify", "existing")["duplicate"]
    git("branch", "-D", "existing")
    offer("verify", "existing", error="cell_offer_uncertain")
    git("commit", "-qm", "moved")
    assert offer("verify") == saved
    offer("verify", "review/stale", error="cell_source_changed")
    git("branch", "-D", "review/mix")
    offer("verify", error="cell_offer_uncertain")
    assert not git("for-each-ref", "refs/heads/review")

    # Reusing the cell name with an identical tree cannot transfer permission.
    candidate.parent.rename(root / "old mix")
    replacement = call("cell", "fit", "mix", "left", "right")
    assert replacement["fit"] == mix["fit"] and replacement["instance"] != mix["instance"]
    offer("verify", error="cell_check_invalid")
    call(*launch, error="request_conflict")
    assert call(*check, "verify") == receipt

    # Lose only this check's detached supervisor after a durable external effect.
    lost = (*check, "lost", "--", sys.executable, "-c", """
import os, signal, sys
worker = os.getppid()
assert worker > 1 and os.getpgid(worker) == worker
with open(sys.argv[1], 'a') as f:
    f.write('!')
os.kill(worker, signal.SIGKILL)
""", str(effects))
    call(*lost, discard=True)
    unknown = call("task", "lost", "wait", code=125)
    assert unknown["phase"] == "Unknown" and unknown["outcome"] is None
    retry = call(*lost)
    assert not retry["passed"] and retry["job"] == dict(unknown, duplicate=True)
    assert effects.read_text() == "+!"
    offer("lost", error="cell_check_failed")

print("Frozen checks, lost workers, evidence and create-only Git offers passed.")
