"""Offline web command checks. Set BLUSH_TEST_BROWSER to a verified blood-browser
executable to include rendering against two temporary loopback origins.
Only the explicit --search QUERY option sends a public query to Brave.
"""
from http.server import BaseHTTPRequestHandler
from loopback_http import ThreadingLoopbackHTTPServer
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import zlib

source = Path(sys.argv[1]).resolve(strict=True)
public = len(sys.argv) == 4 and sys.argv[2] == "--search"
if len(sys.argv) != 2 and not (public and os.environ.get("BLUSH_TEST_BROWSER")):
    sys.exit("Usage: tests/web.py BLUSH [--search QUERY] (set BLUSH_TEST_BROWSER for search)")


def call(*args, raw=False, code=0, error=None, data=b"", who="reader"):
    p = subprocess.run([binary, *([] if raw else ["--json"]), *args], cwd=root, env=dict(env, BLUSH_AS=who),
                       input=data, capture_output=True, timeout=20)
    assert p.returncode == (1 if error else code), (args, p.returncode, p.stdout[:300], p.stderr[:300])
    if error:
        assert not p.stdout and json.loads(p.stderr)["error"] == error, p
        return
    assert b"\x1b" not in p.stdout and "\u202e" not in p.stdout.decode(), p
    assert not p.stderr, p
    return p.stdout if raw else json.loads(p.stdout)


class Preview(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.hits.append(self.path)
        if self.path in ("/start", "/leave"):
            self.send_response(302)
            self.send_header("Location", "/page" if self.path == "/start" else other + "/page")
            self.end_headers()
            return
        if self.path == "/slow":
            stop.wait(30)
            return
        if self.path == "/handoff":
            release.wait(15)
        html = """<!doctype html><title>Preview &#27;[2J</title>
<body style="margin:0;background:#dffbed"><div style="height:40px;background:#113050"></div>
<main><h1>Weather</h1><p id="value">Loading</p><p>Wind &#8238; speed</p></main>
<script>document.querySelector("#value").textContent="Temp "+(10+7)+" degrees"</script>"""
        if self.path == "/missing":
            html = "<title>Gone</title><main>Page unavailable</main>"
        if self.path == "/large":
            html = "<main>start" + "雪" * 8000 + "finish</main>"
        body = html.encode()
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(site):
    site.hits = []
    threading.Thread(target=site.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{site.server_port}"


def check_png(path, shot):
    png = path.read_bytes()
    assert path.stat().st_mode & 0o077 == 0
    assert len(png) == shot["bytes"] and png.startswith(b"\x89PNG\r\n\x1a\n")
    # The pinned encoder emits unfiltered RGB8. Sample both sides of the CSS boundary.
    width, height = struct.unpack(">II", png[16:24])
    assert (width, height) == (shot["width"], shot["height"]) == (1280, 720)
    chunks = []
    pos = 8
    while pos < len(png):
        size, kind = struct.unpack(">I4s", png[pos:pos+8])
        if kind == b"IDAT":
            chunks.append(png[pos+8:pos+8+size])
        pos += 12 + size
    pixels = zlib.decompress(b"".join(chunks))
    stride = width * 3 + 1
    assert len(pixels) == stride * height
    assert pixels[39*stride:39*stride+4] == bytes.fromhex("00 11 30 50")
    assert pixels[40*stride:40*stride+4] == bytes.fromhex("00 df fb ed")


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    # Isolate both executable lookup paths, including companions beside Blush.
    binary = shutil.copy(source, root / "blush")
    tools = root / "bin"
    tools.mkdir()
    env = dict(HOME=str(root), BLUSH_HOME=str(root / "state"), PATH=str(tools),
               BLOOD_BROWSER_NO_UPDATE_NOTIFIER="1")
    status = call("web", "status")
    assert status == json.loads(call("web", "--json", "status", raw=True))
    assert status["provider"] == "brave" and status["client"] == "blood-browser"
    assert status["search"] == status["browser"]
    assert "blood-browser" in status["browser"] and "0.1.14" in status["browser"]
    for args in [(), ("status", "extra"), ("read",), ("shot", "http://localhost/"),
                 ("search", "one", "two")]:
        call("web", *args, error="web_usage")
    for query in ["", "  ", "two\nlines", "雪" * 134]:
        call("web", "search", query, error="web_search_query")
    for bad in ["file:///page", "http://user:pass@localhost/", "http://", "--help", "http://localhost/\n"]:
        call("web", "read", bad, error="web_url")
    url = "http://127.0.0.1:1/"
    for bad in ["", "-", "dir/", "new\nname.png"]:
        call("web", "shot", url, bad, error="web_file")
    call("web", "read", url, error="web_browser_missing")
    call("web", "search", "one & two", error="web_browser_missing")
    call("web", "shot", url, "preview.png", error="web_browser_missing")
    assert not (root / "preview.png").exists()
    helper = tools / "blood-browser"
    helper.symlink_to(sys.executable)
    call("web", "read", url, error="web_browser_version")
    call("web", "search", "雪 + !", error="web_browser_version")
    helper.unlink()
    # Reject a malformed later stage before a script has any effects.
    touch = shutil.which("touch")
    assert touch
    for command, error in [("cat | web status", "web_first_stage"),
                           ("web read file:///page", "web_url"), ("web shot", "web_usage")]:
        data = f"'{touch}' ran\n{command}\n".encode()
        call("script", "-", data=data, error=error)
        assert not (root / "ran").exists()
    assert call("jobs") == []

    # Only an unquoted shell command uses the native stage. Tasks take literal argv.
    (tools / "web").symlink_to(sys.executable)
    assert call("--rows", "--native", "-c", "'web' -c 'print(42)'")["out"]["rows"] == [42]
    call("task", "literal", "--", "web", "-c", "print(43)")
    assert call("--rows", "task", "literal", "wait")["out"]["rows"] == [43]
    choices = call("complete", "--local", "web --json ")["items"]
    assert {item["value"] for item in choices} == {"search", "read", "shot", "status"}
    row = call("--rows", "--native", "-c", "web --json status | records get renderer")
    assert row["out"]["rows"] == [status["renderer"]]
    print("Web input, missing dependencies and incompatible browser checks passed.")

    browser = os.environ.get("BLUSH_TEST_BROWSER")
    if not browser:
        sys.exit(0)
    # The bundle must take precedence over incompatible PATH and legacy copies.
    helper.symlink_to(sys.executable)
    legacy = root / "blood-browser"
    legacy.symlink_to(sys.executable)
    helper = root / ".blush-browser"
    helper.symlink_to(Path(browser).resolve(strict=True))
    assert call("web", "status")["browser"] == "ready"
    stop, release = threading.Event(), threading.Event()
    with ThreadingLoopbackHTTPServer(("127.0.0.1", 0), Preview) as site, \
            ThreadingLoopbackHTTPServer(("127.0.0.1", 0), Preview) as second:
        origin, other = serve(site), serve(second)
        try:
            start = origin + "/start"
            page = call("web", "read", start)
            assert page["requested_url"] == start and page["url"] == origin + "/page"
            assert page["status"] == 200 and page["title"] == "Preview \x1b[2J"
            assert not page["truncated"] and "Temp 17 degrees" in page["text"] and "Loading" not in page["text"]
            human = call("web", "read", start, raw=True)
            assert b"Temp 17 degrees" in human and b"Preview" in human and b"200" in human
            assert "Wind \u202e speed" in page["text"]
            mixed = f"HTTP://LOCALHOST:{site.server_port}/page"
            local = call("web", "read", mixed)
            assert local["requested_url"] == mixed and local["text"] == page["text"]
            missing = call("web", "read", origin + "/missing", code=1)
            assert missing["status"] == 404 and "Page unavailable" in missing["text"]
            launch = ("--rows", "task", "large", "--wait", "--", binary, "web", "--json", "read", origin + "/large")
            report = call(*launch)
            body = call("task", "large", "out", raw=True)
            assert 4096 < len(body) <= 12_000 and report["out"]["rows_state"] == "complete"
            large, = report["out"]["rows"]
            assert large == json.loads(body)
            assert large["truncated"] and large["text"] == "start" + "雪" * ((10_000 - 5) // 3)
            call("web", "read", origin + "/leave", error="web_browser_load")
            assert not second.hits

            path = root / "preview 1.png"
            shot = call("web", "shot", start, path)
            assert shot["status"] == 200 and shot["requested_url"] == start and shot["url"] == page["url"]
            assert shot["file"] == str(path) and "base64" not in shot and len(shot["blake3"]) == 64
            check_png(path, shot)
            # The teammate reading the receipt runs outside Blush's cwd.
            receipt = call("--rows", "--native", "-c", f"web --json shot {start} docs.png")["out"]["rows"][0]
            assert receipt["file"] == str(root / "docs.png")
            check_png(Path(receipt["file"]), receipt)
            summary = call("web", "shot", origin + "/missing", "gone.png", raw=True, code=1)
            assert b"404" in summary and os.fsencode(root / "gone.png") in summary and len(summary) < 1024
            assert (root / "gone.png").read_bytes().startswith(b"\x89PNG")
            # A physical parent can contain controls absent from the argument.
            physical = root / "render\u202e"
            physical.mkdir()
            alias = root / "alias"
            alias.symlink_to(physical, target_is_directory=True)
            linked = call("web", "shot", start, "alias/docs.png")
            display = call("web", "shot", start, "alias/view.png", raw=True)
            assert b"render" in display and b"view.png" in display
            alias.unlink()
            assert linked["file"] == str(physical / "docs.png")
            check_png(Path(linked["file"]), linked)
            path.write_bytes(b"keep")
            call("web", "shot", start, path, error="web_file_exists")
            assert path.read_bytes() == b"keep"
            path.unlink()
            path.symlink_to("absent")
            call("web", "shot", start, path, error="web_file_exists")
            assert path.is_symlink() and not (root / "absent").exists()
            call("web", "read", origin + "/slow", error="web_timeout")
            assert "/slow" in site.hits

            # The launching shell exits before the page can respond.
            script = b"web --json read $1 & %page --id docs\n"
            job = call("script", "-", origin + "/handoff", data=script)
            assert call("inspect", "--id", "docs")["phase"] in ("Queued", "Running")
            release.set()
            done = call("task", "docs", "wait")
            assert done["id"] == job["id"] and done["outcome"]["code"] == 0
        finally:
            stop.set()
            release.set()
            site.shutdown()
            second.shutdown()

    # Rejoin from another process after both the origin and renderer are gone.
    helper.unlink()
    legacy.unlink()
    (tools / "blood-browser").unlink()
    assert call("inspect", "--id", "docs") == done
    saved = json.loads(call("task", "docs", "out", raw=True))
    assert saved["url"] == origin + "/handoff" and saved["text"] == page["text"]
    assert site.hits.count("/handoff") == site.hits.count("/large") == 1
    # The saved JSON object is intact even when the browser clipped the page.
    assert call("--rows", "task", "large") == report
    assert call(*launch) == dict(report, duplicate=True)
    copy = ("team", "send-output", "review", "excerpt", "task:large", "out")
    assert not call(*copy)["duplicate"] and call(*copy)["duplicate"]
    assert call("team", "read", "excerpt", "out", raw=True, who="review") == body
    print("Web loopback rendering, PNG pixels, limits, origin policy and offline recovery passed.")

    if public:
        # One operator-chosen query. Explicit opt-in only, never automatic CI.
        helper.symlink_to(Path(browser).resolve(strict=True))
        request = ["--id", "public", "--native", "-c", 'web --json search "$1"', sys.argv[3]]
        report = call(*request)
        helper.unlink()
        original = call("task", "public", "out", raw=True)
        results = json.loads(original)
        assert call("--rows", "task", "public")["out"]["rows"] == [results]
        assert results["provider"] == "brave" and results["status"] == 200
        assert results["query"] == sys.argv[3] and 1 <= len(results["results"]) <= 5
        for rank, row in enumerate(results["results"], 1):
            assert row["rank"] == rank and row["title"] and row["navigation_url"]
            if row["direct"]:
                assert row["url"] == row["navigation_url"]
            else:
                assert row["url"] is None and row["navigation_url"].startswith("https://search.brave.com/go/v1")
        assert call(*request) == dict(report, duplicate=True)
        assert call("task", "public", "out", raw=True) == original
        print("Brave search, readable results and offline exact-key replay passed.")
