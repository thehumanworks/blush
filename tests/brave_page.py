"""Replay the actual search projection in Blood Browser without public network access."""
from http.server import BaseHTTPRequestHandler
from loopback_http import LoopbackHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading

browser = Path(sys.argv[1]).resolve(strict=True)
source = Path(__file__).resolve().parents[1] / "brave_page.blood"
script = source.read_text().split('BRAVE_PAGE: str = r##"', 1)[1].split('"##', 1)[0]
env = {"BLOOD_BROWSER_NO_UPDATE_NOTIFIER": "1"}
version = subprocess.check_output([browser, "--version"], env=env, timeout=5)
assert version == b"blood-browser 0.1.14\n", version


def run(*args, code=0):
    process = subprocess.run([browser, "eval", "--script", script, "--json", "--no-js",
                              "--block", "image,font,style,script,media", "--timeout-ms", "5000", *args],
                             env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert process.returncode == code, process
    return json.loads(process.stdout)


def project(body):
    origin = "https://example.invalid"
    return run("--html", body, "--block-private-networks", "--allow-origin", origin,
               origin + "/search?q=captcha")["data"]


def card(href, title):
    return f'''<div data-type="web"><a href="{href}">
        <div class="search-snippet-title">{title}</div></a></div>'''


main = '<section id="mixed-main">'
page = card("https://example.org/outside", "Outside") + main + """
<div data-type="cluster"><a href="/other">See more</a></div>
<div class="snippet" data-type="web">
  <a href="https://example.org/other">Related</a>
  <a href="/go/v1#review">
    <cite class="snippet-url">example.org › documentation</cite>
    <div class="search-snippet-title">No results &amp; <b>CAPTCHA</b></div>
  </a>
  <div class="generic-snippet"><div class="content">Read <strong>this</strong></div></div>
</div>
<script>document.querySelector('#mixed-main').remove()</script>"""
page += card("javascript:void(0)", "Ignore") + card("/go/v1/path", "Review")
page += card("https://example.org/?a=1&amp;b=2", "雪")
assert project(page) == {"state": "results", "rows": [
    {"title": "No results & CAPTCHA", "href": "/go/v1#review",
     "display": "example.org › documentation", "snippet": "Read this"},
    {"title": "Review", "href": "/go/v1/path", "display": "", "snippet": ""},
    {"title": "雪", "href": "https://example.org/?a=1&b=2", "display": "", "snippet": ""},
]}
empty = "<h2>No results found</h2>"
for html, state in [(empty, "unknown"), (main + empty, "empty"), (main, "unknown"),
                    (main + '<h2 hidden>No results</h2>', "unknown"),
                    (main + empty + '<a href="/go/v1/items">A result</a>', "unknown"),
                    (main + '<div style="display: none">' + card("/go/v1/item", "Hidden"), "unknown"),
                    (main + empty + card("/other", "Unrecognized"), "unknown"),
                    ('<form action="/captcha"></form>', "blocked")]:
    assert project(html) == {"state": state, "rows": []}, html
long = card("https://example.org/" + "a" * 2048, "Never clip a URL")
rows = project(main + long + card("/go/v1/item", "🌐" * 300) * 8)["rows"]
assert len(rows) == 5 and all(row["title"] == "🌐" * 256 for row in rows)


class Redirect(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        hits.append(self.path)
        self.send_response(302)
        self.send_header("Location", target + "/outside")
        self.end_headers()


# Use separate loopback ports so an off-origin request is observable.
hits = []
with LoopbackHTTPServer(("127.0.0.1", 0), Redirect) as first, LoopbackHTTPServer(("127.0.0.1", 0), Redirect) as second:
    origin = f"http://127.0.0.1:{first.server_port}"
    target = f"http://127.0.0.1:{second.server_port}"
    for server in (first, second):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        blocked = run("--allow-origin", origin, origin + "/search", code=4)
        assert blocked["error"]["code"] == "blocked" and hits == ["/search"], (blocked, hits)
        run("--allow-origin", origin, "--block-private-networks", origin + "/private", code=4)
        assert hits == ["/search"], hits
    finally:
        first.shutdown()
        second.shutdown()
print("Brave DOM projection and search origin checks passed.")
