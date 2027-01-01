"""Install, upgrade and remove a real build under a temporary home."""
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

installer = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "scripts/install"
binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("The installer test requires Python assertions")

with tempfile.TemporaryDirectory(prefix="blush install ") as tmp:
    root = Path(tmp)
    prefix = root / "test prefix"
    target = prefix / "bin/blush"
    browser = target.with_name(".blush-browser")
    notices = target.with_name(".blush-browser-NOTICES.txt")
    profile = root / ".profile"
    profile.write_text("# keep\n")
    env = dict(os.environ, HOME=tmp, BLUSH_AS="local", BLUSH_HOME=str(root / "state"),
               PATH=f"{target.parent}:{os.environ['PATH']}")

    def run(*args, ok=True):
        result = subprocess.run(args, env=env, cwd=root, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=10)
        if (result.returncode == 0) != ok or result.returncode < 0:
            raise AssertionError((args, result.returncode, result.stdout, result.stderr))
        return result.stdout

    # A local copy also exercises the default source and user prefix.
    shutil.copy(binary, root / "blush")
    for path in (browser, notices):
        shutil.copy(binary.with_name(path.name), root / path.name)
    run(installer)
    version = run(root / ".local/bin/blush", "--version")
    assert version.startswith(b"blush ") and not (root / "state").exists()
    skills = json.loads(run(root / ".local/bin/blush", "--json", "skills"))["skills"]
    assert {"blush-triage", "blush-follow"} <= {skill["name"] for skill in skills}
    assert not (root / "state").exists()

    def check_browser(shell):
        status = json.loads(subprocess.check_output([shell, "--json", "web", "status"],
                                                    cwd=root, env={"PATH": ""}, timeout=5))
        if sys.platform == "darwin" or "avx2" in Path("/proc/cpuinfo").read_text().split():
            assert status["search"] == status["browser"] == "ready", status

    check_browser(root / ".local/bin/blush")
    run(installer, "--remove")
    assert not list((root / ".local/bin").iterdir())

    # Use a distinct previous checksum without modifying signed Mach-O
    # bytes. An upgrade must refresh the receipt for removal to succeed.
    if sys.platform == "darwin":
        (root / "blush").write_text('#!/bin/sh\nexec ' + shlex.quote(str(binary)) + ' "$@"\n')
    else:
        with (root / "blush").open("ab") as old:
            old.write(b"previous build")
    install = [installer, "--prefix", prefix]
    target.parent.mkdir(parents=True)
    browser.symlink_to(root / "missing")
    run(*install, ok=False)
    assert browser.is_symlink() and not target.exists()
    browser.unlink()
    # A separately installed command remains untouched and cannot shadow the bundle.
    separate = target.with_name("blood-browser")
    separate.symlink_to(sys.executable)
    run(*install)
    check_browser(target)
    assert notices.read_bytes() == binary.with_name(notices.name).read_bytes()
    for path in (browser, notices):
        path.rename(root / "original")
        path.write_bytes(b"changed")
        for action in ("--replace", "--remove"):
            run(*install, action, ok=False)
            assert path.read_bytes() == b"changed"
        path.unlink()
        (root / "original").rename(path)
    assert run("blush", "--version") == version
    job = json.loads(run("blush", "--json", "run", "--", "printf", "saved"))["id"]
    run("blush", "send", "local", "note", '{"keep":true}')

    def check_state(executable):
        assert run(executable, "output", str(job)) == b"saved"
        message = json.loads(run(executable, "--json", "read", "note"))
        assert message["pending"] and message["message"]["body"] == {"keep": True}

    run(*install, binary, ok=False)
    run(*install, "--replace", root / "missing", ok=False)
    (root / notices.name).rename(root / "hidden")
    run(*install, "--replace", ok=False)
    (root / "hidden").rename(root / notices.name)
    run(*install, "--replace", sys.executable, ok=False)
    assert target.read_bytes() == (root / "blush").read_bytes()
    run(*install, "--replace", binary)
    check_browser(target)
    assert target.read_bytes() == binary.read_bytes()
    check_state("blush")
    result = json.loads(run("blush", "--json", "--rows", "--native", "-c", "jobs | records each | records get id"))
    assert result["out"]["rows"] == [job]

    # The cursor proves the installed shell is running. Hold cat on stdin
    # until the installer replaces that shell's executable with a new inode.
    command = "sh -c 'echo x >> launches; echo 42' | records count"
    script = root / "upgrade.blush"
    script.write_text(f"home --cursor\ncat\n{command} & %after --id after-update\nwait %after\n")
    with subprocess.Popen([target, "--json", "--script-errors", "script", script], cwd=root, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as shell:
        try:
            assert select.select([shell.stdout], [], [], 5)[0] and shell.poll() is None
            before = target.stat()
            run(*install, "--replace", binary)
            assert not os.path.samestat(before, target.stat())
            out, err = shell.communicate(b"go\n", timeout=10)
        finally:
            if shell.poll() is None:
                shell.kill()
    assert shell.returncode == 0 and not err, (shell.returncode, out, err)
    cursor, gate, launched, done = map(json.loads, out.splitlines())
    assert "cursor" in cursor and run(target, "output", str(gate["id"])) == b"go\n"
    assert not launched["duplicate"] and launched["id"] == done["id"]
    assert done == json.loads(run(target, "--json", "inspect", "--id", "after-update"))
    assert run(target, "output", str(done["id"])) == b"1\n"
    repeated = json.loads(run(target, "--json", "--id", "after-update", "--native", "-c", command + " &"))
    assert repeated == dict(done, duplicate=True)
    assert (root / "launches").read_bytes() == b"x\n"

    receipt = target.parent / ".blush.sha256"
    lock = target.parent / ".blush-install.lock"
    good = receipt.read_bytes()
    for bad in (b"changed", good.splitlines(keepends=True)[0], good + b"\x00", good + b"\n", good[:-1]):
        receipt.write_bytes(bad)
        for action in ("--replace", "--remove"):
            run(*install, action, ok=False)
            assert receipt.read_bytes() == bad
    receipt.unlink()
    (root / "copy").write_bytes(good)
    receipt.symlink_to(root / "copy")
    for action in ("--replace", "--remove"):
        run(*install, action, ok=False)
    assert receipt.is_symlink()
    receipt.unlink()
    receipt.write_bytes(good)

    # Keep a real worker alive while the installed binary changes twice.
    worker = """
from pathlib import Path
import time
with open("effects", "a") as effects:
    effects.write("x")
end = time.monotonic() + 30
while not Path("finish").exists():
    assert time.monotonic() < end
    time.sleep(.02)
print("survived")
"""
    start = ["blush", "--json", "--id", "once", "start", "--", sys.executable, "-c", worker]
    active = json.loads(run(*start))["id"]
    try:
        deadline = time.monotonic() + 5
        while not (root / "effects").exists():
            assert time.monotonic() < deadline
            time.sleep(.01)
        # Pause each real rename at its entry. Crash between the two.
        shim = root / "mv"
        shim.write_text('#!/bin/sh\necho move\nread -r go || exit 1\nexec ' +
                        shlex.quote(shutil.which("mv")) + ' "$@"\n')
        shim.chmod(0o700)
        gate = dict(env, PATH=f"{root}:{env['PATH']}")
        with subprocess.Popen([*install, "--replace", root / "blush"], cwd=root, env=gate,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True) as proc:
            try:
                for step in (1, 2):
                    assert select.select([proc.stdout], [], [], 5)[0] and proc.stdout.readline() == b"move\n"
                    for action in ([], ["--replace"], ["--remove"]):
                        run(*install, *action, ok=False)
                    assert lock.is_dir() and receipt.read_bytes() == good
                    if step == 1:
                        assert target.read_bytes() == binary.read_bytes()
                        proc.stdin.write(b"go\n")
                        proc.stdin.flush()
                # Terminate only the installer. Its rename child can still
                # be alive even if the shell has already exited.
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass  # Some shells wait for the child before exiting.
                assert lock.is_dir()
                run(*install, "--replace", binary, ok=False)
            finally:
                proc.stdin.close()  # Tell any surviving child to abort.
                if proc.poll() is None:
                    proc.kill()
                proc.wait(timeout=5)
                assert select.select([proc.stdout], [], [], 5)[0] and proc.stdout.read(1) == b""
        assert proc.returncode != 0 and lock.is_dir()
        run(*install, "--remove", ok=False)
        # Recovery is explicit. Compare with a trusted build before moving
        # the interrupted files aside. No installer may still be active.
        assert target.read_bytes() == (root / "blush").read_bytes()
        saved = root / "quarantine"
        saved.mkdir()
        for path in (target, browser, notices, receipt, lock):
            path.rename(saved / path.name)
        run(*install, binary)
        check_state("blush")
        retry = json.loads(run(*start))
        assert retry["duplicate"] and retry["id"] == active
    finally:
        (root / "finish").touch()
    run("blush", "wait", str(active))
    assert run("blush", "output", str(active)) == b"survived\n"
    assert (root / "effects").read_bytes() == b"x"
    run(*install, "--remove")
    assert separate.is_symlink() and separate.resolve() == Path(sys.executable).resolve()
    separate.unlink()
    assert not list(target.parent.iterdir())
    check_state(binary)
    assert profile.read_text() == "# keep\n"

    # Neither an unrelated command nor a changed installation is ours to delete.
    target.symlink_to(binary)
    for action in ([], ["--replace"], ["--remove"]):
        run(*install, *action, ok=False)
    assert target.is_symlink()
    target.unlink()
    run(*install, binary)
    target.write_bytes(b"unrelated")
    for action in ("--replace", "--remove"):
        run(*install, action, ok=False)
        assert target.read_bytes() == b"unrelated"
