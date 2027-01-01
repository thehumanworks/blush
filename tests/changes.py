"""Cross-process change feeds, independent cursors and atomic publication."""
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

binary = Path(sys.argv[1]).resolve(strict=True)


def call(who, *args, code=0):
    child = subprocess.run(
        [binary, "--json", *map(str, args)], env=dict(os.environ, BLUSH_AS=who, BLUSH_HOME=home),
        capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
    )
    assert child.returncode == code, (args, child.stdout[:500], child.stderr[:500])
    if args[0] != "script":
        return json.loads(child.stdout or child.stderr)


def since(who, cursor):
    return call(who, "home", "--since", cursor)


with tempfile.TemporaryDirectory() as root:
    home = str(Path(root) / "state")
    assert call("lead", "home", "--cursor") == {"cursor": 0}
    assert since("lead", 0) == dict(events=[], next=0, more=False, oldest=0, latest=0, state="ok")
    assert since("lead", 2**64 - 1)["state"] == "future"
    for args in [("--since",), ("--since", "-1"), ("--since", 2**64), ("--cursor", "0")]:
        call("lead", "home", *args, code=1)

    send = ("send", "lin", "request", '{"body":"secret"}')
    reply = ("reply", "request", "+response", '"secret"')
    call("lead", *send)
    assert call("lead", *send)["duplicate"]
    call("lead", *send[:-1], "null", code=1)
    call("other", "ack", "request", code=1)
    assert since("lin", 0) == since("lead", 0)
    assert call("lin", "home") == dict(identity="lin", pending=["request"], more=False)
    answer = call("lin", *reply)["id"]
    assert call("lin", *reply)["duplicate"]
    call("lead", "ack", answer)
    assert call("lead", "ack", answer)["duplicate"]
    mail = since("lin", 0)
    assert mail == since("lead", 0) == call("lin", "--native", "-c", "home --since 0")
    assert [(e["sequence"], e["kind"], e["message"], e["reply_to"]) for e in mail["events"]] == [
        (1, "sent", "request", None), (2, "replied", answer, "request"),
        (3, "acknowledged", answer, None),
    ]
    assert [(e["sender"], e["recipient"]) for e in mail["events"]] == [
        ("lead", "lin"), ("lin", "lead"), ("lin", "lead"),
    ]
    assert "secret" not in json.dumps(mail)
    assert since("other", 0) == dict(events=[], next=3, more=False, oldest=1, latest=3, state="ok")

    job = ("--id", "once", "run", "--", "printf", "secret")
    result = call("lead", *job)
    assert call("lead", *job)["duplicate"]
    call("lead", "--private", "run", "--", "true")
    events = since("other", 0)["events"]
    assert [(e["sequence"], e["kind"]) for e in events] == [(4, "queued"), (5, "running"), (6, "done")]
    assert all(e["job"] == result["id"] and e["message"] == "" for e in events)
    assert all(e["sender"] == "lead" and e["recipient"] == "" for e in events)
    assert "secret" not in json.dumps(events)

    # Start just below wraparound. Race duplicate writers with independent reads.
    script = Path(root) / "fill.blush"
    script.write_text("send hidden +quiet null\n" * 244)
    call("peer", "script", script)
    cursor = call("lead", "home", "--cursor")["cursor"]
    assert cursor == 250
    recovered = call("lead", "home", "--resume")
    assert recovered["recent_after"] == 0 and recovered["recent"][0]["sequence"] == 6
    names = [f"item-{i}" for i in range(20)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        requests = [pool.submit(call, "lead", "send", "lin", name, "null") for name in names * 2]
        snapshot = since("lin", cursor)
        assert sum(r.result()["duplicate"] for r in requests) == 20
    expired = call("lead", "home", "--resume")
    assert expired["cursor"] == 270 and expired["recent_after"] == 14 and expired["recent"] == []
    assert since("lin", 0) == dict(events=[], next=270, more=False, oldest=15, latest=270, state="expired")
    # A lost reply receipt remains recoverable after both ack and event expiry.
    assert call("lin", *reply) == dict(id=answer, duplicate=True)
    assert not call("lead", "read", answer)["pending"]
    first = since("lin", cursor)
    assert first == since("lead", cursor) == since("lin", 14)
    assert first["more"] and first["next"] == 266 and len(first["events"]) == 16
    last = since("lin", first["next"])
    for position in [0, cursor, first["next"]]:
        assert call("lin", "home", "--wait", position, 0) == since("lin", position)
    assert not last["more"] and last["next"] == 270
    all_events = first["events"] + last["events"]
    assert [e["sequence"] for e in all_events] == list(range(251, 271))
    assert {e["message"] for e in all_events} == set(names)
    assert snapshot["events"] == all_events[:snapshot["next"] - cursor]
    assert since("other", cursor)["events"] == []
    call("peer", "send", "hidden", "trailing", "null")
    full = since("lin", 254)
    assert full["events"] == all_events[-16:] and full["next"] == 271 and not full["more"]

print("Independent change cursors, private mail, retries and concurrent rollover passed.")
