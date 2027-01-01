"""Filter one exclusive history page per query and resume from its receipt."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
filters = " | records at /jobs | records each | records where code 1 | records get id"


def run(*args, who="reader", code=0, conflict=False):
    proc = subprocess.run([binary, *map(str, args)], cwd=root, stdin=subprocess.DEVNULL,
                          env=dict(os.environ, HOME=str(root), BLUSH_HOME=str(root / "state"), BLUSH_AS=who),
                          capture_output=True, timeout=30)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout[-200:], proc.stderr)
    if conflict:
        assert not proc.stdout and json.loads(proc.stderr)["error"] == "request_conflict", proc
    else:
        assert not proc.stderr and b"secret" not in proc.stdout, proc
    return proc.stdout


def record(*args, **opts):
    return json.loads(run("--json", *args, **opts))


def query(key, before=None):
    source = "jobs --history" if before is None else f"jobs --history {before}"
    return record("--rows", "--id", key, "--native", "-c", source + filters)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    oldest = record("--native", "-c", "sh -c 'echo output-secret; exit 1' arg-secret", who="builder", code=1)
    script = root / "fill.blush"
    script.write_text("true\n" * 47)
    filler = [json.loads(line)["id"] for line in run("--json", "script", script).splitlines()]
    newest = record("--native", "-c", "false", who="peer", code=1)
    assert newest.get("history") is None
    record("--private", "--native", "-c", "false", code=1)

    # Three full pages and one old failure. The first filter sees other owners'
    # public summaries, never the private failure or the query itself.
    first = query("first")
    cursor = first["history"]["next"]
    assert first["history"] == dict(before=None, next=filler[32], more=True)
    assert first["jobs_snapshot"] and first["source"] is None and not first["duplicate"]
    assert first["pipeline"] == [{"stage": i, "program": "records"} for i in range(1, 5)]
    assert record("--rows", "inspect", first["id"], who="peer") == first
    assert first["out"]["rows"] == [newest["id"]]
    assert run("--native", "-c", first["out"]["ref"], who="peer") == f'{newest["id"]}\n'.encode()
    record("--native", "-c", "false", who="builder", code=1)

    # No matches still advances by the whole input page.
    middle = query("middle", f"%{cursor}")
    assert middle["history"] == dict(before=cursor, next=filler[16], more=True)
    assert run("output", middle["id"]) == b""
    another = query("another", middle["history"]["next"])
    assert another["history"] == dict(before=filler[16], next=filler[0], more=True)
    assert run("output", another["id"]) == b""
    last = query("last", another["history"]["next"])
    assert last["history"] == dict(before=filler[0], next=None, more=False)
    assert run("output", last["id"]) == f'{oldest["id"]}\n'.encode()
    assert [item["out"]["rows"] for item in [middle, another, last]] == [[], [], [oldest["id"]]]

    checkpoint = record("home", "--cursor")
    assert query("first") == dict(first, duplicate=True)
    assert query("middle", cursor) == dict(middle, duplicate=True)
    # A different boundary conflicts even when it would select the same rows.
    for key, source in [("first", "jobs"), ("middle", "jobs --history"),
                        ("middle", f"jobs --history {cursor - 1}")]:
        run("--json", "--id", key, "--native", "-c", source + filters, code=1, conflict=True)
    run("--json", "--id", "first", "--native", "-c", "jobs --history" + filters.replace("code 1", "code 0"),
        code=1, conflict=True)
    assert record("home", "--cursor") == checkpoint

    # Exact envelope bytes pin pre-admission timing, including an empty page.
    for source in ["jobs --history", f"jobs --history {cursor}", "jobs --history 0",
                   "jobs --history 18446744073709551615"]:
        page = run("--json", *source.split())
        assert run("--native", "-c", source + " | records") == page

    script.write_text("let before $1\njobs --history $before" + filters + " > found\n")
    scripted = record("script", script, f"%{filler[0]}")
    assert scripted["history"] == last["history"] and scripted["stdout_redirected"]
    assert (root / "found").read_text() == f'{oldest["id"]}\n'

    # A keyed retry racing the 64th subsequent admission can see either
    # the original values or expiry. Neither case starts a new scan.
    original = query("race")
    assert original["out"]["rows"]
    script.write_text("true\n" * 63)
    run("script", script)
    assert query("race") == dict(original, duplicate=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        before = pool.submit(query, "race")
        eviction = pool.submit(record, "--native", "-c", "true")
        after = pool.submit(query, "race")
        eviction.result()
    gone = query("race")
    assert gone["out"] == dict(ref=original["out"]["ref"], state="expired", rows=None, rows_state="expired")
    assert gone == dict(original, duplicate=True, out=gone["out"], err=dict(original["err"], state="expired"))
    for read in [before, after]:
        # The two streams are observed independently.
        value = read.result()
        assert value["err"] in [original["err"], gone["err"]]
        assert value["out"] in [original["out"], gone["out"]]
        assert value == dict(original, duplicate=True, out=value["out"], err=value["err"])
    checkpoint = record("home", "--cursor")
    expired = query("first")
    assert expired["duplicate"] and expired["id"] == first["id"]
    assert expired["out"]["state"] == "expired" and expired["history"] == first["history"]
    assert record("home", "--cursor") == checkpoint

print("History page filters, saved matches, cursors and retries passed.")
