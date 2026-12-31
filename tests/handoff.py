"""Run with python3 tests/handoff.py ./blush. Each command starts a fresh process."""

import json
import os
import pty
import re
import select
import subprocess
import sys
import tempfile
import termios
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def handoff(binary, home):
    def run(who, *args, ok=True, discard=False):
        result = subprocess.run(
            [binary, *args],
            env=dict(os.environ, BLUSH_HOME=home, BLUSH_AS=who),
            stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        status = result.returncode
        if status < 0 or (ok is not None and (status == 0) != ok):
            raise AssertionError((who, args, status, result.stdout, result.stderr))
        if status or discard:
            return None
        response = json.loads(result.stdout)
        assert isinstance(response, dict), response
        return response

    def inbox(who, *ids):
        page = run(who, "inbox")
        messages = page["messages"]
        assert page["more"] is False, page
        assert sorted(m["id"] for m in messages) == sorted(ids), messages
        return messages

    request = {"shards": [2, 7], "details": {"failed": True, "log": "a\nb"}}
    send = ("send", "tester", "build", json.dumps(request))
    run("lead", "send", "tester", "build", '{"bad":}', ok=False)
    inbox("tester")
    run("lead", *send, discard=True)  # The sender lost its confirmation.
    assert run("lead", *send) == {"id": "build", "duplicate": True}
    assert run("tester", "home") == {"identity": "tester", "pending": ["build"], "more": False}
    assert run("lead", "read", "build")["pending"] is True
    run("other", "read", "build", ok=False)
    run("lead", "send", "../tester", "other", "null", ok=False)
    run("lead", "send", "tester", "huge", json.dumps("x" * 16384), ok=False)
    run("lead", *send[:-1], '{"shards":[]}', ok=False)
    run("other", *send, ok=False)
    inbox("other")
    inbox("lead")
    run("other", "ack", "build", ok=False)
    reply = ("reply", "build", "report", '{"result":"passed"}')
    run("other", *reply, ok=False)
    # A reply ID collision must leave the original available for a valid reply.
    run("tester", "reply", "build", "build", "{}", ok=False)
    message, = inbox("tester", "build")
    assert (message["sender"], message["to"], message["body"]) == ("lead", "tester", request)

    run("tester", *reply, discard=True)
    assert run("tester", *reply)["duplicate"] is True
    original = run("lead", "read", "build")
    assert original["pending"] is False and original["message"]["body"] == request
    run("tester", *reply[:-1], '{"result":"failed"}', ok=False)
    inbox("tester")
    report, = inbox("lead", "report")
    assert (report["sender"], report["to"], report["reply_to"]) == ("tester", "lead", "build")
    assert report["body"] == {"result": "passed"}
    run("lead", "ack", "report", discard=True)
    run("lead", "ack", "report")
    run("lead", *send)
    run("tester", *reply)
    inbox("tester")
    inbox("lead")

    # Two different invalid keys used to collapse to the same U+FFFD
    # on decode. Neither attempt can claim an ID or acknowledge a parent.
    bad = [r'{"\ud800":1}', r'{"\ud801":1}', r'["\uDC00"]', r'"\ud800\\udc00"']
    valid = {"\ufffd": 1, "text": ["🩸", r"\ud800"]}
    for who, command in [("lead", ("send", "tester", "pair")), ("tester", ("reply", "pair", "answer"))]:
        cursor = run(who, "home", "--cursor")
        for body in bad:
            run(who, *command, body, ok=False)
        assert run(who, "home", "--cursor") == cursor
        if who == "tester":
            assert run(who, "read", "pair")["pending"]
        assert not run(who, *command, json.dumps(valid))["duplicate"]
        assert run(who, *command, json.dumps(valid, ensure_ascii=False))["duplicate"]
        assert run(who, "read", command[2])["message"]["body"] == valid
    inbox("tester")
    run("lead", "ack", "answer")

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = [f"job-{i}" for i in range(8)]

        def submit(i):
            run("lead", "send", "worker", i, json.dumps({"job": i}))

        list(pool.map(submit, ids))
        for job in inbox("worker", *ids):
            assert job["body"] == {"job": job["id"]}

        def compete(i):
            return run("worker", "reply", ids[0], i, json.dumps({"winner": i}), ok=None)

        choices = ["first", "second"]
        results = list(pool.map(compete, choices))
        winner, = [i for i, result in zip(choices, results) if result is not None]
        for i in choices:
            assert (compete(i) is not None) == (i == winner)
        inbox("worker", *ids[1:])
        answer, = inbox("lead", winner)
        assert answer["reply_to"] == ids[0] and answer["body"] == {"winner": winner}

    # FIFO ordering must survive reopen even when the IDs sort in reverse.
    ids = [f"page-{n:02}" for n in reversed(range(18))]
    for name in ids:
        run("lead", "send", "queue", name, "null")
    page = run("queue", "inbox")
    assert page["more"] and [m["id"] for m in page["messages"]] == ids[:16]
    for name in ids[:2]:
        run("queue", "ack", name)
    assert [m["id"] for m in inbox("queue", *ids[2:])] == ids[2:]

    body = {"text": r'"quoted" C:\logs\雪\🩸', "value": [True, 17, None]}
    run("lead", "send", "display", "style", json.dumps(body, ensure_ascii=False))
    expected = run("display", "inbox")
    assert expected["messages"][0]["body"] == body

    def terminal(*args, **overrides):
        env = dict(os.environ, BLUSH_HOME=home, BLUSH_AS="display", TERM="xterm-256color")
        env.pop("NO_COLOR", None)
        env.update(overrides)
        master, slave = pty.openpty()
        try:
            termios.tcsetwinsize(slave, (24, 32))
            # This one-message page fits in the PTY buffer. Keep the slave open while reading.
            subprocess.run([binary, *args], env=env, stdout=slave, check=True, timeout=10)
            data = bytearray()
            while select.select([master], [], [], 0.05)[0]:
                data.extend(os.read(master, 4096))
            return data.decode("utf-8")
        finally:
            os.close(slave)
            os.close(master)

    styled = terminal("inbox")
    plain, count = re.subn(r"\x1b\[[0-9;:]*m", "", styled)
    assert count and plain.startswith("@display · inbox · 1 pending\r\n"), styled
    assert json.loads(plain.split("  @lead  style  ")[1]) == body
    assert terminal("inbox", NO_COLOR="1") == terminal("inbox", TERM="dumb") == plain
    raw = terminal("--json", "inbox")
    assert "\x1b" not in raw and json.loads(raw) == expected, raw
    # The full envelope remains available as styled JSON on read.
    styled = terminal("read", "style")
    plain, count = re.subn(r"\x1b\[[0-9;:]*m", "", styled)
    assert count and json.loads(plain) == run("display", "read", "style"), styled


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as directory:
        handoff(Path(sys.argv[1]).resolve(strict=True), directory)
    print("Cross-process handoff and concurrent delivery passed.")
