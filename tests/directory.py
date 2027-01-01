"""A saved working directory can disappear or be replaced before launch."""
from contextlib import ExitStack
import errno
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
rename = "cd api-secret\nmv ../api-secret ../moved\n"


def run(*args, script=None, code=0):
    p = subprocess.run([binary, *map(str, args)], cwd=root, env=env, text=True,
                       input=script or "", capture_output=True, timeout=10)
    assert p.returncode == code, p
    return p


def diagnostic(text, problem="unavailable"):
    assert f"working directory {problem}" in text and "absolute" in text, text
    assert "not found" not in text and "secret" not in text and str(root) not in text, text


def failure(script, reason, status, value=0, private=False, problem="unavailable", stages=1):
    flags = ["--private"] if private else []
    p = run("--json", "--script-errors", *flags, "script", "-", target,
            script=script, code=status)
    report = json.loads(p.stdout.splitlines()[-1])
    result = report if private else report["outcome"]
    stage = 1 if value else None
    assert result["reason"] == reason and result["code"] == status, result
    assert result["setup_error"] == f"directory_{problem}", result
    expected = [dict(kind="not_started", value=0)] * stages
    if value:
        expected[0] = dict(kind="launch_error", value=value)
    assert result["stages"] == expected, result
    issue = json.loads(p.stderr)
    diagnostic(issue.pop("hint"), problem)
    assert issue == dict(error="script_failed", line=len(script.splitlines()), branch=1,
                         job=report.get("id"), stage=stage, code=status), issue
    if not private:
        assert report["failure_stage"] == stage
        refused = run("--json", "send-stderr", "peer", "setup", report["id"], "failure", code=1)
        assert json.loads(refused.stderr)["error"] == ("stage_not_started" if stage else "no_failure_stage")
        saved = run("output", report["id"], "err").stdout
        diagnostic(saved, problem)
        assert result["stderr_bytes"] == len(saved.encode())
    return report


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    home = root / "state"
    env = dict(os.environ, HOME=str(root), BLUSH_HOME=str(home), BLUSH_AS="builder")
    api, moved, target = root / "api-secret", root / "moved", root / "target-secret"
    api.mkdir()
    recovered = run("--private", "script", "-", moved, script=rename + "pwd || cd $1\npwd\n")
    diagnostic(recovered.stderr)
    assert recovered.stdout == f"{moved}\n"
    moved.rename(api)
    # A recovery branch gets its own diagnosis. An ordinary 127 exit
    # after recovery must not inherit the directory hint.
    recovered = run("--json", "--private", "--script-errors", "script", "-", moved,
                    script=rename + "pwd || cd $1 && sh -c 'exit 127'\n", code=127)
    issue = json.loads(recovered.stderr)
    assert issue["branch"] == 3 and issue["hint"] is None, issue
    assert "setup_error" not in json.loads(recovered.stdout.splitlines()[-1])
    moved.rename(api)
    # Use an absolute executable so a PATH search cannot fold ENOTDIR into ENOENT.
    failure("cd api-secret\nsh -c 'mv ../api-secret ../moved && touch ../api-secret'\n/bin/pwd\n",
            "launch_error", 127, errno.ENOTDIR, private=True)
    assert api.is_file() and not home.exists()
    api.unlink()
    moved.rename(api)

    # A redirect must not touch either checkout or an absolute output.
    other = root / "other-secret"
    other.mkdir()
    target.write_text("original")
    link = "cd api-secret\nsh -c 'mv ../api-secret ../moved && ln -s other-secret ../api-secret'\n"
    for output in ("copy-secret", "$1"):
        failure(link + f"printf changed > {output}\n", "launch_error", 127,
                private=True, problem="replaced")
        assert target.read_text() == "original" and not home.exists()
        assert not (other / "copy-secret").exists() and not (moved / "copy-secret").exists()
        api.unlink()
        moved.rename(api)
    target.unlink()

    swap = "cd api-secret\nsh -c 'mv ../api-secret ../moved && mkdir ../api-secret'\n"
    failure(swap + "touch first | touch second\n", "launch_error", 127, problem="replaced", stages=2)
    assert not any(api.iterdir()) and not any(moved.iterdir())
    api.rmdir()
    moved.rename(api)

    # Explicitly selecting the new checkout by absolute path permits work there.
    recovered = run("--private", "script", "-", api, script=swap + "touch wrong || cd $1\ntouch right\n")
    diagnostic(recovered.stderr, "replaced")
    assert list(api.iterdir()) == [api / "right"] and not any(moved.iterdir())
    (api / "right").unlink()
    api.rmdir()
    moved.rename(api)

    failure(rename + "pwd | touch $1\n", "launch_error", 127, errno.ENOENT, stages=2)
    assert not target.exists()
    moved.rename(api)

    target.write_text("original")
    failure("cd api-secret\nsh -c 'mv ../api-secret ../moved && ln -s api-secret ../api-secret'\n"
            "printf changed > $1\n", "output_error", 1)
    assert target.read_text() == "original"
    api.unlink()
    moved.rename(api)

    if os.geteuid() != 0:
        try:
            # A failed cd leaves the previous checkout available to the recovery branch.
            api.chmod(0o600)
            denied = run("--json", "--private", "script", "-", script="cd api-secret\n", code=1)
            assert json.loads(denied.stderr)["error"] == "directory_unavailable"
            recovered = run("--private", "script", "-", script="cd other-secret\ncd ../api-secret || pwd\n")
            assert recovered.stdout == f"{other}\n"
            api.chmod(0o700)

            # An absolute output bypasses the redirected directory descriptor.
            # Check search permission before creating or truncating anything.
            deny = "cd api-secret\nchmod 000 .\n"
            failure(deny + "printf changed > $1\n", "output_error", 1)
            assert target.read_text() == "original"
            api.chmod(0o700)
            target.unlink()
            failure(deny + "printf changed >> $1\n", "output_error", 1)
            assert not target.exists()
            api.chmod(0o700)
            # Traversal alone suffices, without directory listing permission.
            run("--private", "script", "-", target,
                script="cd api-secret\nchmod 100 .\nprintf original > $1\n")
            assert target.read_text() == "original"
        finally:
            api.chmod(0o700)

    for command, reason, status, value in [
        ("pwd", "launch_error", 127, errno.ENOENT),
        ("cat < $1 > copy-secret", "input_error", 1, 0),
        ("printf changed > $1", "output_error", 1, 0),
    ]:
        failed = failure(rename + command, reason, status, value)
        assert target.read_text() == "original"
        assert not (root / "copy-secret").exists() and not (moved / "copy-secret").exists()
        moved.rename(api)
        assert json.loads(run("--json", "inspect", failed["id"]).stdout) == failed

    missing = json.loads(run("--json", "--native", "-c", "./missing", code=127).stdout)
    assert missing["outcome"].get("setup_error") is None
    assert "command or interpreter not found" in run("output", missing["id"], "err").stdout

    if sys.platform == "linux":
        # The directory fits in a single path but appending "/." would not.
        limit = os.pathconf(root, "PC_PATH_MAX")
        parent = root
        while limit - len(os.fsencode(parent)) > 244:
            parent /= "p" * 180
            parent.mkdir()
        for length in (limit - 2, limit - 1):
            leaf = "w" * (length - 1 - len(os.fsencode(parent)))
            deep = parent / leaf
            deep.mkdir()
            missing = run("--private", "script", "-", deep, script="cd $1\n./missing\n", code=127)
            assert "command or interpreter not found" in missing.stderr, missing
            gone = run("--private", "script", "-", deep,
                       script=f"cd $1\nmv ../{leaf} ../renamed\npwd\n", code=127)
            diagnostic(gone.stderr)
            (parent / "renamed").rmdir()

    # Hold all slots until the worker has accepted the original checkout.
    launch = "cd api-secret\ntouch started & %task --id swapped\n"
    with ExitStack() as slots:
        for n in range(4):
            slot = slots.enter_context((home / f".slot-{n}.lock").open("a"))
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
        queued = json.loads(run("--json", "script", "-", script=launch).stdout)
        assert queued["phase"] == "Queued"
        api.rename(moved)
        api.mkdir()
    failed = failure(f"wait {queued['id']}\n", "launch_error", 127, problem="replaced")
    assert not any(api.iterdir()) and not any(moved.iterdir())
    api.rmdir()
    moved.rename(api)
    retry = run("--json", "script", "-", script=launch + "wait %task\n", code=127)
    duplicate, waited = map(json.loads, retry.stdout.splitlines())
    assert duplicate == dict(failed, duplicate=True) and waited == failed and not (api / "started").exists()

    # Restoring the path must not rerun a previously failed request.
    launch = "touch $1 & %task --id absent\nwait %task\n"
    target.unlink()
    failed = failure(rename + launch, "launch_error", 127, errno.ENOENT)
    moved.rename(api)
    plan = json.loads(run("--json", "invocation", "--id", "absent").stdout)
    assert plan["cwd"] == str(api) and plan["stages"] == [["touch", str(target)]]
    retry = run("--json", "script", "-", target, script="cd api-secret\n" + launch, code=127)
    duplicate, waited = map(json.loads, retry.stdout.splitlines())
    assert duplicate == dict(failed, duplicate=True) and waited == failed and not target.exists()
    past = run("--json", "--script-errors", "script", "-",
               script=f"pwd\nwait {failed['id']}\n", code=127)
    assert json.loads(past.stdout.splitlines()[-1]) == failed
    assert "unavailable when checked" in json.loads(past.stderr)["hint"]

    # A successful request stays successful even if its directory is gone on retry.
    launch = "printf once >> $1 & %task --id saved\nwait %task\n"
    script = "cd api-secret\n" + launch + "mv ../api-secret ../moved\n" + launch.replace("%task", "%again")
    p = run("--json", "script", "-", target, script=script)
    _, done, _, duplicate, waited = map(json.loads, p.stdout.splitlines())
    assert duplicate == dict(done, duplicate=True) and waited == done
    assert done["outcome"].get("setup_error") is None and target.read_text() == "once"

print("Working directory diagnostics, absolute recovery, redirects and retries passed.")
