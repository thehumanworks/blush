"""Find an earlier diagnostic from a fresh shell, even after the dashboard rolls over."""
import base64
import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import tty

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="builder", code=0, reject=False, raw=False, data=None, stdout=subprocess.PIPE):
    result = subprocess.run([binary, *([] if raw else ["--json"]), *map(str, args)], cwd=root,
                            env=dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS=who),
                            stdin=subprocess.DEVNULL if data is None else None, input=data,
                            stdout=stdout, stderr=subprocess.PIPE, timeout=30)
    assert result.returncode == (1 if reject else code), (args, result.returncode,
                                                          result.stdout[:300], result.stderr[:300])
    if reject:
        assert not result.stdout and json.loads(result.stderr)["error"], result
        return json.loads(result.stderr)["error"]
    assert not result.stderr, result
    return result.stdout if raw else json.loads(result.stdout)


def pages(text, *scope):
    cursor = ("--",)
    seen = set()
    while True:
        page = call("search", *cursor, text, *scope)
        assert len(page["matches"]) <= 16 and page["scanned"] <= 9 << 20, page
        yield page
        token = page["next"]
        if token is None:
            return
        assert page["partial"] and token and token not in seen and len(seen) < 20, page
        seen.add(token)
        cursor = ("--cursor", token)


def miss(ref, state):
    page = call("search", "absent", ref)
    assert page["matches"] == [] and page["next"] is None
    coverage, = page["coverage"]
    assert coverage["ref"] == ref and coverage["state"] == state, page
    assert page["partial"] == (state != "eof"), page


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    assert call("search", "lost") == call("--native", "-c", "search lost") == dict(
        matches=[], coverage=[], partial=False, scanned=0, next=None)
    assert call("search", "lost", "task:never:err", reject=True) == "request_not_found"
    assert not home.exists()
    needle = "--E[7].* 雪"
    prefix = "src/雪.c ".encode() + b"\x00\xff\r\x1b]52;c;ZGF0YQ==\x07\x1b[2J"
    log = root / "build.log"
    log.write_bytes(prefix + needle.encode() + b" $(touch ran)\n" + b"x" * 12000 + b"private-suffix")
    call("task", "compile", "--", "sh", "-c", "echo attempt >> starts; cat build.log >&2; exit 17")
    failure = call("task", "compile", "wait", code=17)
    log.unlink()
    original = failure["err"]["ref"]
    filtered = call("--native", "-c", f"{original} | cat")["out"]["ref"]
    call("run", "--", "printf", "%s", "--E7x 雪", needle.lower())
    other = call("--id", "compile", "run", "--", "printf", "%s", needle, who="builder2")

    # Only the diagnostic is known to the next caller. Neither a regular
    # expression match nor another owner's output should be returned.
    before = call("home", "--cursor")
    page = call("search", "--", needle)
    assert page == call("--native", "-c", "search -- $1", needle)
    assert not page["partial"] and page["next"] is None, page
    assert not {other[s]["ref"] for s in ("out", "err")} & {c["ref"] for c in page["coverage"]}
    copy, hit = page["matches"]
    assert (copy["ref"], copy["code"], copy["source"]) == (filtered, 0, original)
    assert (hit["ref"], hit["phase"], hit["code"], hit["source"]) == (original, "Done", 17, None)
    assert (hit["offset"], hit["end"]) == (len(prefix), len(prefix) + len(needle.encode()))
    window = call("output", failure["id"], "err", hit["offset"], hit["end"] - hit["offset"])
    assert base64.b64decode(window["base64"], validate=True) == needle.encode()
    # The recipient can pass the exact reference and offsets back without
    # splitting the string or translating it into legacy job arguments.
    assert call("output", original, hit["offset"], hit["end"] - hit["offset"], who="builder2") == window
    assert call("--native", "-c", "output --wait 0 $1 $2 $3", original, hit["offset"], len(needle.encode())) == window
    script = b"let --id %check compile\noutput %check.err tail 4\nsearch -- $1 %check.err\n"
    lines = call("--json", "script", "-", needle, data=script, raw=True).splitlines()
    bound, named, named_match = map(json.loads, lines)
    assert bound["id"] == failure["id"] and base64.b64decode(named["base64"]) == b"ffix"
    assert named_match["matches"] == [hit]
    assert "E[7]" in hit["preview"] and hit["preview"].isprintable()
    # Only an actual terminal receives the human rendering of a preview.
    master, slave = os.openpty()
    try:
        tty.setraw(slave)
        call("search", "--", needle, raw=True, stdout=slave)
        call("output", original, 0, 64, raw=True, stdout=slave)
        human = b""
        while select.select([master], [], [], 0)[0]:
            human += os.read(master, 4096)
    finally:
        os.close(slave)
        os.close(master)
    assert original.encode() in human and b"E[7]" in human and len(human) < 4096
    assert all(line.isprintable() for line in human.decode().split("\n")) and b"private-suffix" not in human
    assert call("output", original, 0, len(prefix), raw=True) == prefix
    assert call("search", "--", needle, "task:compile:err")["matches"] == [hit]
    assert call("--native", "-c", f"search -- $1 {original}", needle, who="builder2")["matches"] == [hit]
    assert call("search", "--", needle, "task:compile:err", who="builder2")["matches"] == []
    assert call("search", "absent", "%999999.out", reject=True) == "job_not_found"
    assert call("search", "absent", "task:missing:out", reject=True) == "request_not_found"
    miss(original, "eof")
    assert call("home", "--cursor") == before and (root / "starts").read_text() == "attempt\n"

    for args in [(), ("--cursor",), ("--cursor", "bogus", "err"), ("text", "task:compile:bad"),
                 ("--cursor", "one:1:err:0", "text"), ("--cursor", "all:1:err:0", "text", original),
                 ("--cursor", "one:1:out:0", "text", original), ("--cursor", "one:1:err:0", "text", "%2.err"),
                 ("text", "%1.out", "extra"), ("雪" * 342,)]:
        line = " ".join(("search", *args))
        call("search", *args, reject=True)
        call("--native", "-c", line, reject=True)
        assert call("parse", line, code=1)["diagnostic"]
        call("script", "-", data=f"touch ran\n{line}\n".encode(), reject=True)
    call("search", "", reject=True)
    assert not (root / "ran").exists() and call("home", "--cursor") == before

    call("script", "-", raw=True, data=b"true\n" * 16)
    assert failure["id"] not in {row["id"] for row in call("jobs")}
    first, second = pages(needle)
    assert first["matches"] == [] and [m["ref"] for m in second["matches"]] == [filtered, original]
    assert not second["partial"]
    repeated = call("run", "--", "printf", "a" * 35)["out"]["ref"]
    results = list(pages("aaa", repeated))
    assert [m["offset"] for p in results for m in p["matches"]] == list(range(33))
    assert call("search", "--cursor", results[0]["next"], "aaa", original,
                reject=True) == "invalid_cursor"

    # Distinguish a temporarily quiet writer and a redirected stream from EOF.
    worker = 'import fcntl; f = open("gate"); print("ready", flush=True); fcntl.flock(f, fcntl.LOCK_SH)'
    with (root / "gate").open("wb") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        job = call("--timeout-ms", 30000, "start", "--", sys.executable, "-c", worker)
        assert call("output", "--wait", 5000, job["id"])["next"] == 6
        miss(job["out"]["ref"], "live")
        live, = call("search", "ready", job["out"]["ref"])["matches"]
        assert live["phase"] == "Running" and live["code"] is None
    call("wait", job["id"])
    miss(job["out"]["ref"], "eof")
    # An overlong capture cannot establish a match, even in a preview.
    with (home / f"run-{job['id']}/out").open("ab") as file:
        file.write(b"EXTRA")
    for text in ("ready", "EXTRA"):
        page = call("search", text, job["out"]["ref"])
        assert not page["matches"] and page["partial"] and page["coverage"][0]["state"] == "unknown"
        wait = call("search", "--wait", 0, text, job["out"]["ref"], code=125)
        assert wait["state"] == "inconclusive" and wait["coverage"] == "unknown" and not wait["preview"]
    miss(call("--native", "-c", "printf absent > redirected")["out"]["ref"], "redirected")

    # Cross read boundaries. A fake hit straddles the lost
    # region. Every hit, including the one in the suffix, uses original offsets.
    prefix_size, size, tail = 8 << 20, 9 << 20, 65536
    output = bytearray(b"." * size)
    positions = [65534, (1 << 20) - 2, size - 5]
    for offset in positions + [prefix_size + 7]:
        output[offset:offset + 5] = b"fault"
    output[prefix_size - 2:prefix_size] = b"fa"
    output[size - tail:size - tail + 3] = b"ult"
    large = call("run", "--", "cat", data=output)["out"]["ref"]
    results = list(pages("fault", large))
    assert len(results) == 1, "One page can cover an entire retained stream"
    assert [m["offset"] for p in results for m in p["matches"]] == positions
    assert any(c["state"] == "gap" for p in results for c in p["coverage"])
    assert results[-1]["partial"]
    missing = list(pages("absent", large))
    assert not any(p["matches"] for p in missing) and missing[-1]["partial"]
    # A full page across jobs still resumes in the middle of a stream.
    later = call("run", "--", "cat", data=b"." * (1 << 20))["out"]["ref"]
    every = list(pages("fault"))
    assert every[0]["next"] and later in [c["ref"] for c in every[0]["coverage"]]
    assert [m["offset"] for p in every for m in p["matches"] if m["ref"] == large] == positions

    # Enough later admissions to evict the failed capture, preserving the job.
    call("script", "-", raw=True, data=b"true\n" * 48)
    assert call("output", failure["id"], "err")["state"] == "expired"
    miss(original, "expired")

print("Saved output search, owner scope, provenance, continuation and capture limits passed.")
