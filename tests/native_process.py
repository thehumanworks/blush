"""Check literal process launch and backpressure at the native adapter."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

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
            subprocess.run([binary, "-c", "printf hello"], stdout=output, check=True, timeout=8, **options)
    assert (root / "output").read_bytes() == b"hello"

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
