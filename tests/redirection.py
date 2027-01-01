"""Redirection is part of validated execution and request identity."""
import json
import os
from pathlib import Path
import stat
import select
import subprocess
import sys
import tempfile

binary = str(Path(sys.argv[1]).resolve())


def run(*args, code=0, data=b""):
    p = subprocess.run([binary, *map(str, args)], cwd=root, env=env, input=data,
                       capture_output=True, timeout=10)
    assert p.returncode == code, (args, p.returncode, p.stdout[:200], p.stderr[:200])
    return p


def record(*args, code=0):
    p = run("--json", *args, code=code)
    return json.loads(p.stdout or p.stderr)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="writer")
    doc = root / "check.blush"
    for invalid in ["cat >", "cat <   ", "cat >> | wc", "cat << EOF", "cat > a > b", "cat < a < b",
                    "echo ok > a | wc", "printf x | cat < a", "jobs > a", "echo x 2>a", "cat > ''",
                    "%1.out < a", "%1.out | cat < a", "%1.err | @lin > a", "cat <& 3"]:
        doc.write_text(f"touch ran\n{invalid}\n")
        run("script", doc.name, code=1)
        assert not (root / "ran").exists() and not (root / "a").exists(), invalid
    assert not home.exists()
    path = "雪 > touch ran & 'input"
    work = root / "working dir"
    work.mkdir()
    data = bytes(range(256)) * 4097
    (work / path).write_bytes(data)
    doc.write_text("cd 'working dir'\ncat <$1 | cat > copy\nprintf end >> copy\n")
    assert not run("--private", "script", doc.name, path).stdout
    copied = work / "copy"
    assert copied.read_bytes() == data + b"end"
    assert stat.S_IMODE(copied.stat().st_mode) & 0o077 == 0
    assert not home.exists() and not (work / "ran").exists()
    suggested = record("complete", "--local", "cat < work")
    assert suggested["expected"] == "file" and suggested["items"][0]["value"] == "'working dir/'"
    assert not record("complete", "cat > work")["items"]
    assert not home.exists()
    prefix = ["--id", "release", "--native", "-c"]
    key = [*prefix, "printf ok >> $1", str(copied)]
    first = record(*key)
    assert first["outcome"]["stdout_bytes"] == 0 and run("output", first["id"]).stdout == b""
    assert record(*key)["duplicate"] and copied.read_bytes() == data + b"endok"
    for changed in [["printf ok > $1", copied], ["printf ok >> $1", "other"], ["printf ok"]]:
        assert record(*prefix, *changed, code=1)["error"] == "request_conflict"
    assert not (root / "other").exists()
    assert record("--id", "mutable", "--native", "-c", "cat < $1", copied, code=1)["error"] == "keyed_file_input"
    job = record("--native", "-c", "printf saved")["id"]
    run("--id", "saved", "--native", "-c", f"%{job}.out | cat > $1", copied)
    assert copied.read_bytes() == b"saved"
    assert run("--native", "-c", "cat < $1", copied, data=b"unrelated").stdout == b"saved"
    detached = record("--native", "-c", "cat < $1 > finish &", copied)
    assert record("wait", detached["id"])["outcome"]["code"] == 0
    assert (root / "finish").read_bytes() == b"saved"

    # Reject an alias before truncation, even when it uses a different name.
    os.link(copied, root / "hard")
    (root / "link").symlink_to(copied)
    os.mkfifo(root / "fifo")
    for name in ("link", "fifo"):
        assert not record("complete", "--local", f"cat < {name}")["items"]
    # Opening even a nonblocking writer on an existing FIFO can wake another
    # program. A polling reader must see neither data nor a writer hangup.
    reader = os.open(root / "fifo", os.O_RDONLY | os.O_NONBLOCK)
    try:
        run("--private", "--native", "-c", "echo blocked > fifo", code=1)
        poller = select.poll()
        poller.register(reader, select.POLLIN)
        assert not poller.poll(0)
    finally:
        os.close(reader)
    for command, direction in [
        ("touch ran < missing > hard", "input"), ("touch ran < link", "input"),
        ("touch ran < fifo", "input"), ("touch ran > fifo", "output"),
        ("touch ran > link", "output"), ("touch ran > .", "output"),
        ("touch ran < hard > $1", "output"), ("touch ran < hard >> $1", "output"),
    ]:
        failure = record("--native", "-c", command, copied, code=1)
        assert failure["outcome"]["reason"] == direction + "_error", failure
        assert failure["outcome"]["stages"] == [{"kind": "not_started", "value": 0}]
        err = run("--native", "-c", f"%{failure['id']}.err").stdout
        assert f"could not open {direction} file".encode() in err
        assert copied.read_bytes() == b"saved" and not (root / "ran").exists()
    result = record("--native", "-c", "sh -c 'echo problem >&2; echo value; exit 4' > report", code=4)
    assert run("output", result["id"], "err").stdout == b"problem\n"
    assert (root / "report").read_bytes() == b"value\n"

print("Redirection, preflight, file identity, retry, private and detached I/O passed.")
