"""A saved working directory can disappear between script steps."""
import errno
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


def diagnostic(text):
    assert "working directory unavailable" in text and "absolute" in text, text
    assert "not found" not in text and "secret" not in text and str(root) not in text, text


def failure(script, reason, status, value=0, private=False):
    flags = ["--private"] if private else []
    p = run("--json", "--script-errors", *flags, "script", "-", target,
            script=script, code=status)
    report = json.loads(p.stdout.splitlines()[-1])
    result = report if private else report["outcome"]
    stage = 1 if value else None
    assert result["reason"] == reason and result["code"] == status, result
    assert result["setup_error"] == "directory_unavailable", result
    assert result["stages"] == [dict(kind="launch_error" if value else "not_started", value=value)]
    issue = json.loads(p.stderr)
    diagnostic(issue.pop("hint"))
    assert issue == dict(error="script_failed", line=len(script.splitlines()), branch=1,
                         job=report.get("id"), stage=stage, code=status), issue
    if not private:
        assert report["failure_stage"] == stage
        saved = run("output", report["id"], "err").stdout
        diagnostic(saved)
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

    pipeline = run("--json", "script", "-", target, script=rename + "pwd | touch $1\n", code=127)
    report = json.loads(pipeline.stdout.splitlines()[-1])
    assert report["failure_stage"] == 1 and not target.exists()
    assert report["outcome"]["setup_error"] == "directory_unavailable"
    assert report["outcome"]["stages"] == [dict(kind="launch_error", value=errno.ENOENT),
                                           dict(kind="not_started", value=0)]
    moved.rename(api)

    target.write_text("original")
    failure("cd api-secret\nsh -c 'mv ../api-secret ../moved && ln -s api-secret ../api-secret'\n"
            "printf changed > $1\n", "output_error", 1)
    assert target.read_text() == "original"
    api.unlink()
    moved.rename(api)

    # An absolute output bypasses the redirected directory descriptor.
    # Check search permission before creating or truncating anything.
    if os.geteuid() != 0:
        try:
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

    missing = json.loads(run("--json", "-c", "./missing", code=127).stdout)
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
    assert "when checked after failure" in json.loads(past.stderr)["hint"]

    # A successful request stays successful even if its directory is gone on retry.
    launch = "printf once >> $1 & %task --id saved\nwait %task\n"
    script = "cd api-secret\n" + launch + "mv ../api-secret ../moved\n" + launch.replace("%task", "%again")
    p = run("--json", "script", "-", target, script=script)
    _, done, _, duplicate, waited = map(json.loads, p.stdout.splitlines())
    assert duplicate == dict(done, duplicate=True) and waited == done
    assert done["outcome"].get("setup_error") is None and target.read_text() == "once"

print("Working directory diagnostics, absolute recovery, redirects and retries passed.")
