"""Check literal process launch and backpressure at the native adapter."""
import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

binary = Path(sys.argv[1]).resolve(strict=True)

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(root / "state"), BLUSH_AS="dev",
               PATH=directory + ":" + os.environ["PATH"])
    options = dict(cwd=root, env=env, stdin=subprocess.DEVNULL)
    tool = root / "literal"
    tool.write_text("touch evaluated\n")
    tool.chmod(0o700)
    for name in ["literal", "./literal", str(tool)]:
        proc = subprocess.run([binary, "--json", "run", "--", name], capture_output=True, timeout=8, **options)
        assert not (root / "evaluated").exists(), proc
        assert proc.returncode == 127 and json.loads(proc.stdout)["outcome"]["reason"] == "launch_error", proc

    for path in [Path(os.devnull), root / "output"]:
        with path.open("wb") as output:
            subprocess.run([binary, "--native", "-c", "printf hello"], stdout=output, check=True, timeout=8, **options)
    assert (root / "output").read_bytes() == b"hello"

    # Force many handovers of the echo buffer, including a short final
    # chunk. A slow reader must see exactly the bytes that were captured.
    data = bytes(range(256)) * 4096 + b"tail\xff"
    (root / "binary").write_bytes(data)
    with subprocess.Popen([binary, "--native", "-c", "cat binary"], stdout=subprocess.PIPE, **options) as proc:
        try:
            assert select.select([proc.stdout], [], [], 5)[0]
            time.sleep(.08)
            echoed, _ = proc.communicate(timeout=10)
            assert echoed == data and proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    jobs = json.loads(subprocess.check_output([binary, "--json", "jobs"], **options))
    assert subprocess.check_output([binary, "--native", "-c", f"%{jobs[0]['id']}.out"], **options, timeout=10) == data

    # A pipe with a disappearing reader is an echo failure. No caller
    # should wait for a blocked writer after the last read end closes.
    with subprocess.Popen([binary, "--private", "run", "--", "yes"], stdout=subprocess.PIPE, **options) as proc:
        try:
            assert select.select([proc.stdout], [], [], 5)[0]
            proc.stdout.close()
            assert proc.wait(timeout=5) == 125
        finally:
            if proc.poll() is None:
                proc.kill()

    # The caller owns this flag and can change it while the stage runs.
    # Coordinate through stderr and stdin so the change follows admission.
    gated = "import os; os.write(2,b'+'); os.read(0,1); os.write(1,bytes(2<<20))"
    for blocking in (False, True):
        read, write = os.pipe()
        with os.fdopen(read, "rb") as sink, os.fdopen(write, "wb") as target:
            # Prime Darwin's FWASWRITTEN before taking a flag snapshot.
            os.write(write, b".")
            assert os.read(read, 1) == b"."
            os.set_blocking(write, blocking)
            command = [binary, "--private", "--timeout-ms", "1000", "run", "--", sys.executable, "-c", gated]
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=target, stderr=subprocess.PIPE,
                                  cwd=root, env=env) as proc:
                try:
                    assert select.select([proc.stderr], [], [], 5)[0] and proc.stderr.read(1) == b"+"
                    assert os.get_blocking(write) == blocking
                    os.set_blocking(write, not blocking)
                    flags = fcntl.fcntl(write, fcntl.F_GETFL)
                    proc.stdin.write(b"+")
                    proc.stdin.flush()
                    assert proc.wait(timeout=5) == 124
                    assert fcntl.fcntl(write, fcntl.F_GETFL) == flags
                finally:
                    if proc.poll() is None:
                        proc.kill()

    # With both streams pointing at one full pipe, a write on one side
    # must not let the next write block supervision indefinitely.
    writer = "import os\nwhile True:\n os.write(1, b'a'*4096)\n os.write(2, b'b'*4096)"
    with subprocess.Popen([binary, "--timeout-ms", "400", "run", "--", sys.executable, "-c", writer],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options) as proc:
        try:
            assert proc.wait(timeout=6) == 124
        finally:
            if proc.poll() is None:
                proc.kill()

print("Literal launch, redirected echo and shared-pipe timeout passed.")
