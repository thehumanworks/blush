"""A developer and an offline agent reproduce and fix a real compiler failure."""
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import termios
import time

binary = Path(sys.argv[1]).resolve(strict=True)
build = "python3 prepare.py | clang -x c -c -o - - | cat > main.o"


def agent(*args, code=0, discard=False, who="agent"):
    result = subprocess.run(
        [binary, "--json", *map(str, args)], cwd=repo, env=dict(env, BLUSH_AS=who),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL if discard else subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=8,
    )
    assert result.returncode == code, (args, result.returncode, result.stdout, result.stderr)
    if not discard:
        return json.loads(result.stdout)


@contextmanager
def terminal():
    master, slave = os.openpty()
    pending = b""

    def until(token):
        nonlocal pending
        end = time.monotonic() + 5
        while token not in pending:
            left = end - time.monotonic()
            assert left > 0 and select.select([master], [], [], left)[0], (token, pending[-500:])
            pending += os.read(master, 8192)
        result, pending = pending.split(token, 1)
        return result

    def enter(line):
        os.write(master, line.encode() + b"\r")
        until(b"\x1b[?2004l")
        return until(b"\x1b[?2004h")

    try:
        child = subprocess.Popen(
            [binary, "--native"], cwd=repo, env=env, stdin=slave, stdout=slave, stderr=slave,
            start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
        )
        try:
            until(b"\x1b[?2004h")
            assert os.tcgetpgrp(master) == child.pid
            yield enter
            os.write(master, b"\x04")
            # A real terminal keeps draining through the final mode change.
            # Darwin can wait for queued PTY output during session teardown.
            until(b"\x1b[?2004l")
            until(b"\r\n")
            assert child.wait(timeout=5) == 0
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
    finally:
        os.close(slave)
        os.close(master)


with tempfile.TemporaryDirectory() as directory:
    repo = Path(directory) / "project"
    repo.mkdir()
    env = dict(HOME=directory, PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1",
               BLUSH_HOME=str(repo.parent / "state"), BLUSH_AS="dev", NO_COLOR="1", TERM="xterm")
    source = repo / "main.c"
    source.write_text("int main(void) { return 0; }\n")
    (repo / "check.blush").write_text("clang main.o -o app\n./app\n")
    (repo / "prepare.py").write_text("""
from pathlib import Path
import sys, time
sys.stderr.write("progress\\n" * 32768)
with open("launches", "a") as log:
    log.write("x")
end = time.monotonic() + 8
while not Path("continue").exists():
    assert time.monotonic() < end
    time.sleep(.01)
print('#include "main.c"')
""")
    for args in [("init", "-q"), ("add", "main.c", "prepare.py", "check.blush"),
                 ("-c", "user.name=Dev", "-c", "user.email=dev@example.org", "commit", "-qm", "baseline")]:
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, timeout=5)
    source.write_text("int main(void) { return MISSING; }\n")

    cursor = agent("home", "--cursor")["cursor"]
    example = agent("describe", "stderr")["example"]
    launches = repo / "launches"
    try:
        with terminal() as dev:
            assert example.encode() in dev("help stderr")
            assert b"M main.c" in dev("interact git status --porcelain")
            receipt = dev(build + " &")
            end = time.monotonic() + 5
            while not launches.exists():
                assert time.monotonic() < end
                time.sleep(.01)
        # The prompt is gone. The producer cannot finish until this reader resumes.
        changes = agent("home", "--since", cursor)
        job = changes["events"][0]["job"]
        assert f"%{job}  queued  @dev".encode() in receipt
        assert [(e["job"], e["kind"]) for e in changes["events"]] == [(job, "queued"), (job, "running")]
        first = agent("output", job, "err", 0, 4)
        assert base64.b64decode(first["base64"]) == b"prog"
    finally:
        (repo / "continue").touch()
    failed = agent("wait", job, code=1)["outcome"]
    assert [s["value"] for s in failed["stages"]] == [0, 1, 0]
    assert agent("home", "--since", changes["next"])["events"][0]["kind"] == "done"

    with terminal() as dev:
        assert f"%{job}  exit 1".encode() in dev("home")
        assert b"MISSING" in dev(f"output %{job} err tail 512")
        request = json.loads(dev(f"%{job}.err | @agent 'Please reproduce'"))["id"]
    message, = agent("inbox")["messages"]
    assert message["id"] == request and message["body"] == dict(job=job, stream="err", note="Please reproduce")
    assert base64.b64decode(agent("output", job, "err", first["next"], 5)["base64"]) == b"ress\n"
    page = agent("stderr", message["body"]["job"], "failure")
    error = base64.b64decode(page["base64"], validate=True)
    assert b"main.c:1:" in error and b"MISSING" in error and b"progress" not in error
    assert page["offset"] == 0 and page["total"] == len(error) and not page["truncated"]
    assert failed["stage_stderr_bytes"] == [9 * 32768, len(error), 0]

    # Reverse roles. The agent loses its first receipt and retries the same build.
    retry = ("--id", "reproduce", "--native", "-c", build)
    agent(*retry, code=1, discard=True)
    original = agent("jobs")[0]
    again = agent(*retry, code=1)
    assert original["owner"] == "agent" and again["duplicate"] and again["id"] == original["id"]
    assert again["outcome"] == failed and launches.read_text() == "xx"
    preview = agent("stderr", "--id", "reproduce", "failure")
    assert preview == dict(page, id=again["id"])
    evidence = dict(job=preview["id"], stage=preview["stage"])
    agent("reply", request, "reproduced", json.dumps(evidence))
    delivery = ("send-stderr", "dev", "diagnostic", preview["id"], preview["stage"])
    agent(*delivery, discard=True)
    assert agent(*delivery) == dict(id="diagnostic", duplicate=True)
    with terminal() as dev:
        summary = dev("inbox")
        assert b"read diagnostic stderr" in summary and b"base64" not in summary
        assert b"MISSING" in dev("read diagnostic")
        reply, diagnostic = agent("inbox", who="dev")["messages"]
        assert reply["reply_to"] == request and reply["body"] == evidence
        assert diagnostic["id"] == "diagnostic" and diagnostic["stage_stderr"] == evidence
        assert diagnostic["body"] == dict(page, id=again["id"])
        assert b"MISSING" in dev(f"stderr %{again['id']} 2")
        dev("git restore -- main.c")
        assert b"read reproduced" in dev("ack reproduced")
        assert json.loads(dev("b --json ack diagnostic")) == dict(id="diagnostic", duplicate=False)
        assert b"MISSING" in dev("read diagnostic stderr")
    fixed = agent("--native", "-c", build)
    assert [s["value"] for s in fixed["outcome"]["stages"]] == [0, 0, 0]
    assert launches.read_text() == "xxx"
    agent("script", "check.blush", discard=True)
    assert agent("stderr", job, 2) == page

print("A noisy build survived terminal exit, was reproduced once by an offline agent and passed after repair.")
