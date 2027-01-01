"""Recover saved work from a process whose inherited directory has been removed."""
from contextlib import chdir, ExitStack
import errno
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="builder", script=None, error=None):
    p = subprocess.run([binary, "--json", *args], env=dict(env, BLUSH_AS=who),
                       stdin=subprocess.DEVNULL if script is None else None, input=script,
                       capture_output=True, text=True, timeout=10)
    if error:
        assert p.returncode == 1 and not p.stdout, p
        issue = json.loads(p.stderr)
        assert issue["error"] == error, p
        if error == "no_working_directory":
            assert "absolute" in issue["hint"] and "cd" in issue["hint"], issue
        return issue
    assert p.returncode == 0 and not p.stderr, p
    return json.loads(p.stdout)


def prompt():
    with ExitStack() as stack:
        master, slave = os.openpty()
        stack.callback(os.close, master)
        stack.callback(os.close, slave)
        shell = stack.enter_context(subprocess.Popen(
            [binary, "--native"], stdin=slave, stdout=slave, stderr=slave, env=dict(env, TERM="xterm", NO_COLOR="1")))
        stack.callback(shell.kill)
        data = b""
        for expected, keys in [("[directory unavailable] ❯ ", b"interact true\r"),
                               ("no_working_directory", b""), ("[1] ❯ ", b"cd /\r"),
                               ("@builder / ❯ ", b"\x04"), ("\r\n", b"")]:
            while expected.encode() not in data:
                assert select.select([master], [], [], 5)[0], (expected, data)
                data += os.read(master, 4096)
            data = data.split(expected.encode(), 1)[1]
            if keys:
                os.write(master, keys)
        assert shell.wait(timeout=5) == 0


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    checkout, target, marker = root / "checkout", root / "target", root / "marker"
    checkout.mkdir()
    target.write_text("original")
    env = dict(os.environ, HOME=str(root), BLUSH_HOME=str(root / "state"), PWD=str(checkout), BLUSH_AS="builder")
    with chdir(checkout):
        saved = call("--id", "build", "--native", "-c", "printf 42")
        call("send", "builder", "note", "42", who="lead")
        cursor = call("home", "--cursor")
        try:
            checkout.rmdir()
        except OSError as exc:
            if exc.errno != errno.EBUSY:
                raise
            print("Skipped stranded shell test. This filesystem keeps the current directory busy.")
            sys.exit(0)
        checkout.mkdir()  # Stale PWD now names a different checkout.
        assert call("inspect", "--id", "build") == saved
        assert call("--rows", "inspect", "--id", "build")["out"]["rows"] == [42]
        assert call("invocation", "--id", "build")["cwd"] == str(checkout)
        assert call("read", "note")["message"]["body"] == 42
        for command in ("inspect", "invocation"):
            call(command, "--id", "build", who="peer", error="request_not_found")
        call("read", "note", who="peer", error="not_found")

        redirect = ("--native", "-c", "touch $1 > $2", marker, target)
        for args in [("cd", ".."), ("run", "--", "touch", marker), ("start", "--", "touch", marker),
                     redirect, ("--private", *redirect)]:
            call(*args, error="no_working_directory")
        assert not marker.exists() and not any(checkout.iterdir()) and target.read_text() == "original"
        assert [job["id"] for job in call("jobs")] == [saved["id"]]
        for flags in [("--private",), ()]:
            assert call("home", "--cursor") == cursor
            call(*flags, "script", "-", root, script="cd $1\npwd > recovered\n")
            assert (root / "recovered").read_text() == f"{root}\n"
            (root / "recovered").unlink()
        prompt()

    if sys.platform == "linux":
        # A worker may inherit a perfectly good directory with no UTF-8
        # spelling. It must still supervise the request and save the refusal.
        with chdir(checkout):
            key = "moved"
            src = """python3 -c 'import os; os.rename(b"../checkout", b"../bad" + bytes([255])); os.mkdir("../checkout")'
touch started & %task --id moved
wait %task
"""
            p = subprocess.run([binary, "--json", "script", "-"], env=env, text=True,
                               input=src, capture_output=True, timeout=10)
            assert p.returncode == 127, p
            _, queued, failed = map(json.loads, p.stdout.splitlines())
            assert failed["id"] == queued["id"] and failed["outcome"]["setup_error"] == "directory_replaced"
            assert call("inspect", "--id", key) == failed
            call("run", "--", "touch", marker, error="no_working_directory")
            assert not Path("started").exists() and not (checkout / "started").exists()
            assert call("--private", "script", "-", root, script="cd $1\ntrue\n")["code"] == 0

        # An absolute home can itself depend on the process directory.
        # Neither the session nor its detached worker may enter a second store.
        with chdir(root):
            env["BLUSH_HOME"] = "/proc/self/cwd/state"
            other = checkout / "state"
            other.mkdir(mode=0o755)
            assert call("script", "-", script="cd checkout\ninspect --id build\n") == saved
            src = "cd checkout\nprintf ok & %task --id nested\nwait %task\n"
            p = subprocess.run([binary, "--json", "script", "-"], env=env, text=True,
                               input=src, capture_output=True, timeout=10, check=True)
            queued, done = map(json.loads, p.stdout.splitlines())
            assert queued["id"] == done["id"] and call("inspect", "--id", "nested") == done
            assert not any(other.iterdir())

            alias = root / "alias"
            alias.symlink_to(os.fsdecode(b"bad\xff"))
            if os.geteuid() != 0:
                # A refused change must preserve the environment, and an
                # unusable current directory must not block an absolute cd.
                locked = root / "denied"
                locked.mkdir(mode=0o600)
                p = subprocess.run([binary, "--native", "-c", "cd denied || printenv BLUSH_HOME"], env=env,
                                   text=True, capture_output=True, timeout=10, check=True)
                assert p.stdout.strip() == env["BLUSH_HOME"], p
                locked.chmod(0o700)
                env["BLUSH_HOME"] = str(alias / "state")
                try:
                    p = subprocess.run([binary, "script", "-", root], env=env, cwd=locked,
                                       text=True, input="chmod 000 .\ncd $1\npwd\n",
                                       capture_output=True, timeout=10, check=True)
                    assert p.stdout.strip() == str(root)
                finally:
                    locked.chmod(0o700)

            env["BLUSH_HOME"] = str(alias / "state")
            recovered = call("script", "-", checkout, script="cd $1\ntrue\n")
            assert recovered["outcome"]["code"] == 0 and call("inspect", str(recovered["id"])) == recovered

print("Stranded shell lookup, launch refusal and absolute recovery passed.")
