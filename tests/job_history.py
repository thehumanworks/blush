"""Recover forgotten job receipts after the change feed has wrapped."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="reader", code=0):
    child = subprocess.run([binary, "--json", *map(str, args)], cwd=root,
                           env=dict(os.environ, BLUSH_HOME=str(root / "state"), BLUSH_AS=who),
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    assert child.returncode == code and not child.stderr, (args, child.returncode, child.stderr[:500])
    assert b"secret" not in child.stdout
    if args[0] == "script":
        return [json.loads(line) for line in child.stdout.splitlines()]
    return json.loads(child.stdout)


def summary(report):
    return dict(id=report["id"], owner=report["owner"], program=report["program"],
                phase=report["phase"], code=report["outcome"]["code"], reason=report["outcome"]["reason"])


def history(*before, who="reader"):
    return call("jobs", "--history", *before, who=who)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    empty = dict(jobs=[], next=None, more=False)
    assert history() == empty and call("jobs") == []
    script = root / "build.blush"
    script.write_text("sh -c 'echo ran >> starts; printf expired-secret'\n" + "true\n" * 25
                      + "echo oldest-secret\n" + "true\n" * 18
                      + "printf retained-secret\n" + "true\n" * 44)
    reports = call("script", script, who="builder")
    assert len(reports) == 90 and call("home", "--since", 0)["state"] == "expired"
    expected = [summary(report) for report in reversed(reports)]
    assert history(0) == history("%0") == history(expected[-1]["id"]) == empty
    assert history(expected[-17]["id"]) == dict(jobs=expected[-16:], next=None, more=False)
    assert history(expected[-18]["id"]) == dict(jobs=expected[-17:-1], next=expected[-2]["id"], more=True)
    assert call("jobs") == call("home")["jobs"] == expected[:16]

    first = history()
    assert first == history(2**64 - 1, who="peer") == call("--native", "-c", "jobs --history")
    assert first["next"] == expected[15]["id"]
    cursor = first["next"]
    # Job numbers are store sequences. A cutoff in a gap need not name a job.
    assert expected[16]["id"] < cursor - 1
    # A real export in Bash preserves the oldest bytes at capacity without
    # taking a slot. The next peer command then displaces exactly that slot.
    inventory = call("home", "--storage")
    oldest = reports[-64]["id"]
    assert inventory["would_evict"] == inventory["slots"][0]["id"] == oldest
    assert inventory["used"] == inventory["capacity"] == 64
    subprocess.run([binary, "--native", "-c", f"bash -c 'umask 077 && set -C && b %{oldest}.out > proof.bin'"],
                   env=dict(os.environ, BLUSH_HOME=str(root / "state"), BLUSH_AS="reader"),
                   cwd=root, stdin=subprocess.DEVNULL, check=True, timeout=10)
    assert call("home", "--storage") == inventory

    with ThreadPoolExecutor(max_workers=1) as pool:
        writer = pool.submit(call, "run", "--", "false", who="peer", code=1)
        second = history(cursor - 1)
        added = summary(writer.result())
    assert second == history(f"%{cursor}", who="peer") == history(cursor)

    after = call("home", "--storage")
    assert after["slots"][:-1] == inventory["slots"][1:] and after["slots"][-1]["id"] == added["id"]
    assert call("inspect", oldest)["out"]["state"] == "expired"
    assert (root / "proof.bin").read_bytes() == b"oldest-secret\n"
    checkpoint = call("home", "--cursor")
    assert "id" not in call("--private", "run", "--", "printf", "private-secret")
    assert history()["jobs"] == [added] + expected[:15]
    found = []
    page = first
    for offset in range(0, len(expected), 16):
        rows = expected[offset:offset + 16]
        more = offset + len(rows) < len(expected)
        assert page == dict(jobs=rows, next=rows[-1]["id"] if more else None, more=more)
        found.extend(page["jobs"])
        if page["more"]:
            page = history(page["next"])

    # Recover by program alone, without relying on the original receipt IDs.
    expired, = [job["id"] for job in found if job["program"] == "sh"]
    retained, = [job["id"] for job in found if job["program"] == "printf"]
    assert call("inspect", expired)["out"]["state"] == call("output", expired)["state"] == "expired"
    ref = call("inspect", retained)["out"]["ref"]
    assert base64.b64decode(call("--native", "-c", ref)["base64"], validate=True) == b"retained-secret"
    assert (root / "starts").read_text() == "ran\n"
    assert call("home", "--cursor") == checkpoint and call("jobs") == [added] + expected[:15]

print("Shared job history, independent cursors and recovery after change expiry passed.")
