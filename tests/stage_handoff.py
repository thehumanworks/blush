"""Forward exactly one completed stage's stderr through the durable mailbox."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def call(*args, who="reviewer", code=0, reject=False, discard=False, may_expire=False):
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(home), BLUSH_AS=who)
    proc = subprocess.run([binary, "--json", *map(str, args)], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          stdout=subprocess.DEVNULL if discard else subprocess.PIPE, timeout=12)
    if may_expire and proc.returncode == 1:
        assert not proc.stdout and json.loads(proc.stderr)["error"] == "expired", proc
        return None
    assert proc.returncode == (1 if reject else code), (args[:3], proc.returncode, proc.stderr[:200])
    if reject:
        assert not proc.stdout and json.loads(proc.stderr)["error"], (args[:3], proc)
        return json.loads(proc.stderr)["error"]
    assert not proc.stderr, (args[:3], proc.stderr[:200])
    if not discard:
        return json.loads(proc.stdout)


def compact(body):
    return json.dumps(body, separators=(",", ":"))


def stage(job, number, data):
    page = call("stderr", job, number)
    assert page == dict(id=job, stage=number, offset=0, total=len(data), truncated=False,
                        base64=base64.b64encode(data).decode())
    return page


def letter(name, body, pending=True):
    origin = None if name == "literal" else dict(job=body["id"], stage=body["stage"])
    message = dict(id=name, sender="reviewer", to="dev", reply_to=None, body=body, stage_stderr=origin)
    assert call("read", name, who="dev") == dict(message=message, pending=pending)
    return message


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    call("--private", "send-stderr", "dev", "report", 1, 2, reject=True)
    assert call("describe", "send-stderr")["effects"] == ["reconcile jobs", "read capture", "send mail"]
    assert call("complete", "send-stderr dev report ")["expected"] == "job"
    assert call("complete", "send-stderr dev report %1 ")["expected"] == "stage"
    script = root / "forward.blush"
    script.write_text("touch ran\ntrue || send-stderr dev report $1 $2\n")
    for job, stage_no in [("1 | cat", "1"), ("task:", "failure"), ("1", "0"), ("1", "33"), ("1", "bad")]:
        call("script", script, job, stage_no, reject=True)
    script.write_text("touch ran\ntrue || stderr task:$1 failure\n")
    for key in ["", "build:err", "bad/key", "x" * 97]:
        assert call("script", script, key, reject=True) == "invalid_label"
    for bad in ["send-stderr dev report 1", "send-stderr dev report 1 2 extra",
                "send-stderr dev report 1 2 &", "send-stderr dev report 1 2 | cat"]:
        assert call("parse", bad, code=1)["diagnostic"]

    # The ID slot stays mandatory, including with numeric IDs and bodies.
    # Check preflight in skipped branches before opening a home.
    for command, tail in [("send dev", "1"), ("reply req", "null"), ("send-stderr dev", "1 2"),
                          ("team send dev", "true"), ("team reply req", "2"),
                          ("team send-stderr dev", "1 2"), ("team send-output dev", "1 out")]:
        hints = call("complete", command + " ")
        assert hints["expected"] == "new_id" and [item["value"] for item in hints["items"]] == ["+", "+topic"]
        assert call("parse", f"{command} {tail}", code=1)["diagnostic"]
        for key in ["1", "true", "null", "x" * 96, "+", "+a.b_c-2", "+" + "x" * 53]:
            assert not call("parse", f"{command} {key} {tail}")["diagnostic"]
        script.write_text(f"touch ran\ntrue || {command} $1 {tail}\n")
        for key in ["++", "+a/b", "+雪", "+" + "x" * 54]:
            assert call("script", script, key, reject=True) == "invalid_mail_topic"
    for bad in ["read +", "team ack +a", "reply +a id 0", "send +a id 0", "await 0 mail:+",
                "team await 0 mail:+a", "inspect --id +a", "send-stderr dev + task:+a 1"]:
        assert call("parse", bad, code=1)["diagnostic"]
    assert not (root / "ran").exists()
    assert not home.exists()

    # Neither the neighboring stages, stdout nor the command text belongs in the mail.
    raw = bytes(range(256)) + b'\0\xff"\n'
    (root / "failure").write_bytes(raw)
    (root / "noise").write_bytes(b"x" * 16385)
    pipeline = ("sh -c 'cat noise >&2; echo private-output' | "
                "sh -c 'cat failure >&2; cat; exit 17' | sh -c 'echo unrelated >&2; cat'")
    job = call("--id", "build", "--native", "-c", pipeline, who="dev", code=17)["id"]
    body = stage(job, 2, raw)
    assert call("stderr", job, 1)["truncated"]
    assert call("stderr", job, "failure") == body

    # One more byte forces the next base64 quartet past the 16 KiB JSON limit.
    small = b"a" * 12231
    (root / "fits").write_bytes(small)
    (root / "over").write_bytes(small + b"b")
    sizes = call("--id", "build", "--native", "-c", "sh -c 'cat fits >&2' | cat | sh -c 'cat over >&2'",
                 who="docs")["id"]
    fits = stage(sizes, 1, small)
    over = stage(sizes, 3, small + b"b")
    empty = stage(sizes, 2, b"")
    assert len(compact(fits)) <= 16384 < len(compact(over))
    # Both requests exist in this home. Only dev's pipeline failed.
    assert call("stderr", "task:build", "failure", who="dev") == body
    assert call("--native", "-c", "stderr task:build 2", who="dev") == body
    assert call("stderr", "task:build", 1, who="docs") == fits
    assert call("stderr", "task:build", "failure", who="docs", reject=True) == "no_failure_stage"
    assert call("stderr", "task:build", "failure", reject=True) == "request_not_found"
    missing = call("--native", "-c", "true | ./missing-stage | cat", code=127)["id"]
    jobs = call("jobs")
    cursor = call("home", "--cursor")
    for source, number, reason in [
        (sizes, "failure", "no_failure_stage"), (missing, "failure", "stage_not_started"),
        ("task:build", "failure", "request_not_found"),
        (missing, 2, "stage_not_started"), (missing, 3, "stage_not_started"),
        (job, 1, "stage_truncated"), (sizes, 3, "body_too_large"), (job, 4, "invalid_stage"),
    ]:
        assert call("send-stderr", "dev", "report", source, number, reject=True) == reason
    call("send-stderr", "@@dev", "report", job, 2, reject=True)
    call("send-stderr", "dev", "../report", job, 2, reject=True)
    assert call("home", "--cursor") == cursor
    assert call("inbox", who="dev") == dict(messages=[], more=False)

    send = ("send-stderr", "dev", "report", f"%{job}", "failure")
    call(*send, discard=True)  # The sender lost its confirmation.
    assert call("send-stderr", "@dev", "report", job, 2) == dict(id="report", duplicate=True)
    assert call(*send) == dict(id="report", duplicate=True)
    script.write_text("send-stderr dev report $1 2\n")
    assert call("script", script, f"%{job}") == dict(id="report", duplicate=True)
    report = letter("report", body)
    assert call("read", "report", who="other", reject=True) == "not_found"
    events = call("home", "--since", cursor["cursor"], who="dev")["events"]
    assert len(events) == 1 and events[0]["message"] == "report" and events[0]["job"] == 0
    assert body["base64"] not in compact(events)
    assert not call("home", "--since", cursor["cursor"], who="other")["events"]
    for peer, source, number in [("other", job, 2), ("dev", job, 3), ("dev", sizes, 2)]:
        assert call("send-stderr", peer, "report", source, number, reject=True) == "id_conflict"
    assert call(*send, who="other", reject=True) == "id_conflict"

    # Identical JSON cannot convert a literal send into a stage request or vice versa.
    assert call("send", "dev", "report", compact(body), reject=True) == "id_conflict"
    literal = ("send", "dev", "literal", compact(body))
    assert call(*literal) == dict(id="literal", duplicate=False)
    assert call("send-stderr", "dev", "literal", job, "failure", reject=True) == "id_conflict"
    assert call(*literal) == dict(id="literal", duplicate=True)
    assert call("read", "literal", "stderr", who="dev", reject=True) == "no_attachment"
    assert call("read", "report", "stderr", who="other", reject=True) == "not_found"
    assert call("read", "report", "stderr", who="dev") == body
    assert call("read", "report", "stderr") == body

    assert call("send-stderr", "dev", "fits", sizes, 1) == dict(id="fits", duplicate=False)
    race = ("send-stderr", "dev", "empty", sizes, 2)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: call(*race), range(6)))
    assert results.count(dict(id="empty", duplicate=False)) == 1
    assert results.count(dict(id="empty", duplicate=True)) == 5
    expected = [report, letter("literal", body), letter("fits", fits), letter("empty", empty)]
    assert call("inbox", who="dev") == dict(messages=expected, more=False)
    assert call("jobs") == jobs

    fresh = ("send-stderr", "docs", "+trace", job, "failure")
    trace = call(*fresh)["id"]
    assert call("--native", "-c", f"send-stderr docs +trace {job} 2")["id"] != trace
    assert call("read", trace, "stderr", who="docs") == body
    assert call("read", trace, who="docs")["message"]["stage_stderr"] == dict(job=job, stage=2)
    call("ack", trace, who="docs")
    assert call("send", "docs", trace, compact(body), reject=True) == "id_conflict"

    # A stopped job may have unread stderr even if the retained byte count
    # looks complete. A live producer can still append more bytes.
    live = call("start", "--", "sleep", "10")["id"]
    try:
        assert call("send-stderr", "dev", "live", live, 1, reject=True) == "stream_unavailable"
        assert call("send-stderr", "dev", "live", live, "failure", reject=True) == "no_failure_stage"
        assert call("team", "send-output", "dev", "live", live, "out", reject=True) == "incomplete_stream"
    finally:
        call("cancel", live)
        call("wait", live, code=130)
    timeout = call("--timeout-ms", 100, "--native", "-c", "sleep 10", code=124)["id"]
    for source in (live, timeout):
        assert call("team", "send-stderr", "dev", "stopped", source, "failure", reject=True) == "no_failure_stage"
    assert call("send-stderr", "dev", "timeout", timeout, 1, reject=True) == "stage_incomplete"
    assert call("team", "send-output", "dev", "timeout", timeout, "err", reject=True) == "incomplete_stream"
    assert call("inbox", who="dev") == dict(messages=expected, more=False)

    # Copy only stdout to a third identity. The producer can recover
    # the exact receipt after both acknowledgement and log eviction.
    diagnostic = ("team", "send-stderr", "docs", "detail", "task:build", "failure")
    assert call(*diagnostic, who="dev") == dict(id="detail", duplicate=False)
    assert call("team", "read", "detail", "stderr", who="docs") == body
    assert not call("team", "ack", "detail", who="docs")["duplicate"]
    copy = ("team", "send-output", "docs", "example", job, "out")
    assert call(*copy, reject=True) == "job_not_found"
    assert not call(*copy, who="dev")["duplicate"]
    assert not call("team", "ack", "example", who="docs")["duplicate"]
    # Redirected output never entered the capture. An actual empty
    # stderr on the same job is a valid result.
    redirected = call("--native", "-c", "echo secret > private")["id"]
    forward_file = ("team", "send-output", "docs", "file", redirected)
    assert call(*forward_file, "out", reject=True) == "redirected_source"
    assert not call(*forward_file, "err")["duplicate"]
    assert call("team", "read", "file", "err", who="docs")["total"] == 0

    call("ack", "report", who="dev")
    assert call(*send) == dict(id="report", duplicate=True)
    letter("report", body, pending=False)
    # Race the next admission against a preview and a fresh delivery. Each
    # reader must observe either the exact stage or an expired capture.
    retained = call("jobs")
    assert retained[-1]["id"] == job
    (root / "fill.blush").write_text("true\n" * (64 - len(retained)))
    call("script", "fill.blush", discard=True)
    stage(job, 2, raw)
    forward = ("send-stderr", "other", "eviction", job, 2)
    with ThreadPoolExecutor(max_workers=3) as pool:
        reader = pool.submit(call, "stderr", job, 2, may_expire=True)
        delivery = pool.submit(call, *forward, may_expire=True)
        pool.submit(call, "--native", "-c", "true").result()
    assert reader.result() in (body, None)
    assert call("stderr", job, 2, reject=True) == "expired"
    assert call("stderr", "task:build", "failure", who="dev", reject=True) == "expired"
    assert call("read", "detail", "stderr", who="docs") == body
    if delivery.result() is None:
        assert call("inbox", who="other") == dict(messages=[], more=False)
        assert call(*forward, reject=True) == "expired"
    else:
        assert delivery.result() == dict(id="eviction", duplicate=False)
        assert call("read", "eviction", who="other")["message"]["body"] == body
        assert call(*forward) == dict(id="eviction", duplicate=True)

    # Evict the remaining original captures. Existing receipts survive.
    (root / "fill.blush").write_text("true\n" * (len(retained) - 1))
    call("script", "fill.blush", discard=True)
    assert call("stderr", sizes, 2, reject=True) == "expired"
    assert call(*diagnostic, who="dev") == dict(id="detail", duplicate=True)
    assert call("team", "send-stderr", "docs", "detail", job, 2, who="dev")["duplicate"]
    assert call(*copy, who="dev")["duplicate"]
    assert call("team", "send-output", "docs", "+", job, "out", who="dev", reject=True) == "expired"
    assert call("team", "send-output", "docs", "another", job, "out", who="dev", reject=True) == "expired"
    stored = call("team", "read", "example", "out", who="docs")
    assert base64.b64decode(stored["base64"]) == b"private-output\n"
    assert not call("team", "read", "example", who="docs")["pending"]
    assert call("read", "report", "stderr", who="dev") == body
    for args in (["read", "report", "stderr"], ["--native", "-c", "read report stderr"]):
        attached = subprocess.check_output([binary, *args], cwd=root,
                                           env=dict(os.environ, BLUSH_HOME=str(home), BLUSH_AS="dev"),
                                           timeout=8)
        assert attached == raw
    cursor = call("home", "--cursor")
    assert call(*send) == dict(id="report", duplicate=True)
    assert call(*race) == dict(id="empty", duplicate=True)
    assert call("send-stderr", "dev", "report", job, 3, reject=True) == "id_conflict"
    assert call("send-stderr", "dev", "fresh", job, "failure", reject=True) == "expired"
    assert call(*fresh, reject=True) == "expired"
    assert call("send-stderr", "docs", trace, job, 2) == dict(id=trace, duplicate=True)
    assert call("home", "--cursor") == cursor
    letter("report", body, pending=False)
    assert call("inbox", who="dev") == dict(messages=expected[1:], more=False)

print("Stage stderr delivery, body limits, concurrent retries and eviction passed.")
