"""Two private task homes, one network, real pages and an origin reused by a different cell."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile

# Only a fresh single-page producer has this contract. Match alone can
# leave zero records and still exit 0. Check the entire pipeline's status.
verify = ("web --json read $1 | records match /url $2 | records match /status 200"
          " | records match /title_truncated false | records match /title $3 | grep .")


# The assertion is about the cell's live output, not the Python CLI's banner.
# The actual bound server publishes its own unbuffered, stable readiness record.
serve = """import sys
import os
def note(state):
    with open(sys.argv[2], "a") as trace:
        print(state, file=trace)
note("started pid=" + str(os.getpid()))
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
note("imported")
with ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])),
                         partial(SimpleHTTPRequestHandler, directory="public")) as server:
    note("bound port=" + str(server.server_port))
    print("BLUSH_PREVIEW_READY", server.server_port, flush=True)
    note("flushed")
    server.serve_forever()
"""


def run(*args, code=0):
    p = subprocess.run(args, cwd=repo, env=env, input=b"", capture_output=True, timeout=30)
    assert p.returncode == code, (args, p.returncode, p.stdout[:250], p.stderr[:200])
    return p.stdout


def call(cell, *args, code=0):
    return json.loads(run(binary, "cell", "enter", cell, "--", binary, "--json", *args, code=code))


def start(cell, key="site", port="0"):
    return call(cell, "--timeout-ms", "60000", "task", key, "--", sys.executable, "-c", serve, port,
                str(root / f"{cell}-{key}.startup"))


def ready(cell, key="site"):
    # Hosted macOS can cold-start two interpreters concurrently. Keep a
    # bounded start budget below the task deadline; never retry the task.
    try:
        marker = call(cell, "search", "--wait", "20000", "BLUSH_PREVIEW_READY ", f"task:{key}:out")
    except AssertionError:
        # Only synthetic fixture data. Distinguish Python startup, actual
        # listening and flushed stdout from Blush's subsequent capture.
        trace = root / f"{cell}-{key}.startup"
        print(f"{cell}/{key}: {trace.read_text() if trace.exists() else 'server did not start'}",
              file=sys.stderr, flush=True)
        for args in (("task", key), ("task", key, "out"), ("task", key, "err")):
            result = call(cell, *args)
            if "base64" in result:
                result = base64.b64decode(result["base64"])[:512]
            print(f"{cell}/{args}: {result!r}", file=sys.stderr, flush=True)
        raise
    assert marker["phase"] == "Running" and marker["state"] == "matched", marker
    line = base64.b64decode(call(cell, "task", key, "out")["base64"])
    # Only accept one local port, never a URL from arbitrary task output.
    match = re.fullmatch(rb"BLUSH_PREVIEW_READY ([0-9]{1,5})\n", line)
    assert match, line
    port = match[1].decode()
    assert 0 < int(port) <= 65535
    return port


def check(cell, url, expected, code=0):
    args = ("--native", "-c", verify + " && echo Matched", url, json.dumps(url), json.dumps(expected))
    if code:
        failure = call(cell, *args, code=code)["outcome"]
        assert failure["reason"] == "finished" and failure["stdout_bytes"] == 0, failure
        # A successful read and filters. Only the final nonempty test failed.
        assert failure["stages"] == [dict(kind="exit", value=n) for n in (0, 0, 0, 0, 0, 1)], failure
    else:
        output = run(binary, "cell", "enter", cell, "--", binary, *args)
        body, marker = output.splitlines()
        page = json.loads(body)
        assert page["status"] == 200 and page["title"] == expected and page["url"] == url
        assert marker == b"Matched"
        return body + b"\n"


def check_saved(body):
    # Reuse the actual observed bytes. Selection and the producer's own
    # status are separate checks, including when the selected row is valid.
    gate = " | records match /title $1 | records count | grep -Fx 1 && echo Matched"
    title = json.dumps(json.loads(body)["title"])
    for copies in (0, 1, 2):
        (repo / "saved").write_bytes(body * copies)
        output = run(binary, "--native", "-c", "cat saved" + gate, title, code=0 if copies == 1 else 1)
        assert (b"Matched" in output) == (copies == 1)
    (repo / "saved").write_bytes(body)
    failure = run(binary, "--native", "-c", "sh -c 'cat saved; exit 17'" + gate, title, code=17)
    assert failure == b"1\n"  # A match, but the conditional did not run.


def stop(cell, key="site"):
    call(cell, "task", key, "cancel")
    assert call(cell, "task", key, "wait", code=130)["phase"] == "Cancelled"


with tempfile.TemporaryDirectory() as directory, socket.socket() as held:
    held.bind(("127.0.0.1", 0))
    held.listen()
    root = Path(directory).resolve()
    repo = root / "checkout"
    repo.mkdir()
    binary = shutil.copy(Path(sys.argv[1]).resolve(strict=True), root / "blush")
    (root / "blood-browser").symlink_to(Path(sys.argv[2]).resolve(strict=True))
    env = dict(PATH=os.environ["PATH"], HOME=str(root), BLUSH_AS="tester", BLUSH_HOME=str(root / "team"),
               BLOOD_BROWSER_NO_UPDATE_NOTIFIER="1")
    run("git", "init", "-q", "--template=")
    run("git", "-c", "user.name=Test", "-c", "user.email=t@example.invalid",
        "commit", "-qm", "base", "--allow-empty")
    pages = {"rose": "Rose build", "berry": "Berry build"}
    for name, title in pages.items():
        public = Path(json.loads(run(binary, "--json", "cell", "new", name))["work"]) / "public"
        public.mkdir()
        (public / "index.html").write_text(f"<title>{title}</title><main>{title}</main>")

    try:
        with ThreadPoolExecutor(2) as pool:
            jobs = list(pool.map(start, pages))
            rose, berry = pool.map(ready, pages)
        assert jobs[0]["id"] == jobs[1]["id"] and rose != berry
        assert start("rose")["duplicate"]
        url = f"http://127.0.0.1:{rose}/"
        other = f"http://127.0.0.1:{berry}/"
        check_saved(check("rose", url, pages["rose"]))
        check("berry", other, pages["berry"])
        # A failed start and a successful HTTP response on the same port.
        for key, port in [("occupied", str(held.getsockname()[1])), ("busy", rose)]:
            start("berry", key, port)
            call("berry", "task", key, "wait", code=1)
        assert call("berry", "web", "read", url)["status"] == 200
        check("berry", url, pages["berry"], code=1)
        stop("rose")
        check("berry", other, pages["berry"])
        assert call("rose", "search", "--wait", "0", "BLUSH_PREVIEW_READY ", "task:site:out")["phase"] == "Cancelled"
        start("berry", "reuse", rose)
        assert ready("berry", "reuse") == rose
        check("rose", url, pages["berry"])
        check("rose", url, pages["rose"], code=1)
        with socket.create_connection(held.getsockname(), timeout=2):
            peer, _ = held.accept()
            peer.close()
    finally:
        for cell in pages:
            for item in call(cell, "tasks")["tasks"]:
                if item["job"]["phase"] in ("Queued", "Running", "Cancelling"):
                    stop(cell, item["key"])
print("Independent previews, wrong-page rejection and address reuse passed.")
