"""Exercise Streamable HTTP against an independent loopback MCP endpoint."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

binary = Path(sys.argv[1]).resolve(strict=True)
modern, legacy = "2026-07-28", "2025-11-25"
token, session = "private-http-token", "private-session-id"
info = {"name": "different-server-name", "version": "1.0"}
basic = {"name": "ping", "inputSchema": {"type": "object"}}


def field(header, kind="string"):
    return {"type": kind, "x-mcp-header": header}


def tool(name, **properties):
    return {"name": name, "inputSchema": {"type": "object", "properties": properties}}


invalid = [
    tool("duplicate", x=field("Zone"), y=field("zone")),
    tool("array", x={"type": "array", "items": field("Item")}),
    tool("number", x=field("Cost", "number")),
    tool("space", x=field("bad name")),
]
route = tool("dispatch", target={"type": "object", "properties": {
    "city": field("Region"), "id": field("Account", "integer"), "optional": field("Absent"),
}}, active=field("Active", "boolean"), tag=field("Label"), note=field("Memo"), mode=field("Mode"))
route["outputSchema"] = {"type": "array", "items": {"type": "integer"}}
route["x-extra"] = [False, None]
arguments = {"target": {"city": "Kraków", "id": -12}, "active": False, "mode": "dry run",
             "tag": "=?base64?YWJj?=", "note": "a\r\nb"}
result = {"resultType": "complete", "content": [{"type": "text", "text": "delivered ✓"}],
          "structuredContent": [42], "isError": False}
legacy_result = {"content": [{"type": "text", "text": "pong"}]}


def encoded(value):
    return "=?base64?" + base64.b64encode(value.encode()).decode() + "?="


class Endpoint(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body=None, **headers):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", "application/json; charset=utf-8")
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def stream(self, response):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        self.wfile.write(b": heartbeat\r\nid: 1\r\ndata:\r\n\r\n")
        self.wfile.write(b'data: {"jsonrpc":"2.0","method":"notifications/message",'
                         b'"params":{"level":"info","data":"waiting"}}\n\n')
        if not self.path.endswith("timeout"):
            # Split a line across writes and the JSON across two SSE data fields.
            data = json.dumps(response, ensure_ascii=False).replace(",", ",\r\ndata: ", 1)
            self.wfile.write(b"event: message\r\nda")
            time.sleep(0.02)
            self.wfile.write(b"ta: " + data.encode() + b"\r\n\r\n")
        # Withhold EOF. Both completion and cancellation must close the stream.
        self.connection.settimeout(5)
        try:
            if self.connection.recv(1):
                return
        except ConnectionResetError:
            pass
        self.server.closed.set()

    def do_GET(self):
        self.server.requests.append((self.path, self.command, self.headers, {}))
        self.reply(405)

    do_DELETE = do_GET  # Declining session cleanup must not mask a successful call.

    def do_POST(self):
        message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = message["method"]
        self.server.requests.append((self.path, method, self.headers, message))
        response = {"jsonrpc": "2.0", "id": message.get("id")}
        if self.path == "/redirected":
            return self.reply(403)
        if method == "server/discover":
            if self.path == "/legacy-error":
                response["error"] = {"code": -32002, "message": "Initialize the server first"}
                return self.reply(400, response)
            if self.path == "/wrong-id":
                response["id"] = "someone-else"
                response["error"] = {"code": -32601, "message": "Missing method"}
                return self.reply(400, response)
            if self.path.startswith("/legacy"):
                return self.reply(400)
            if self.path in ("/headers", "/capability"):
                response["id"] = None
                response["error"] = {"code": -32020 if self.path == "/headers" else -32021,
                                     "message": "Modern error"}
                return self.reply(400, response)
            if self.path == "/version":
                response["error"] = {"code": -32022, "message": "Unsupported protocol version",
                                     "data": {"supported": ["2099-01-01"], "requested": modern}}
                return self.reply(400, response)
            if self.path in ("/401", "/403", "/408", "/429", "/500"):
                return self.reply(int(self.path[1:]))
            response["result"] = {"resultType": "complete", "supportedVersions": [modern],
                                  "capabilities": {"tools": {}}, "_meta": {"io.modelcontextprotocol/serverInfo": info}}
        elif method == "initialize":
            response["result"] = {"protocolVersion": legacy, "capabilities": {"tools": {}}, "serverInfo": info}
            return self.reply(200, response, **{"Mcp-Session-Id": session})
        elif method in ("notifications/initialized", "notifications/cancelled"):
            return self.reply(202)
        elif method == "tools/list":
            if self.path.startswith("/legacy"):
                response["result"] = {"tools": [basic]}
            elif "cursor" in message["params"]:
                response["result"] = {"resultType": "complete", "tools": [route]}
            else:
                response["result"] = {"resultType": "complete", "tools": [basic, *invalid], "nextCursor": ""}
        elif method == "tools/call":
            if self.path == "/redirect":
                return self.reply(307, Location="/redirected")
            if self.path == "/disconnect":
                return
            if self.path == "/rejected":
                return self.reply(400)
            response["result"] = legacy_result if self.path.startswith("/legacy") else result
            if self.path in ("/sse", "/timeout", "/legacy-timeout"):
                return self.stream(response)
        else:
            return self.reply(405)
        self.reply(200, response)


def check_request(path, method, headers, message):
    assert headers.get_all("Authorization") == ["Bearer " + token]
    if method != "DELETE":
        assert headers.get_content_type() == "application/json"
        assert {"application/json", "text/event-stream"} <= set(headers["Accept"].replace(" ", "").split(","))
        assert message["jsonrpc"] == "2.0"
        assert ("id" in message) == (not method.startswith("notifications/"))
    params = message.get("params", {})
    if path.startswith("/legacy") and method != "server/discover":
        if method == "initialize":
            assert params["protocolVersion"] == legacy and params["capabilities"] == {}
            assert params["clientInfo"]["name"] and params["clientInfo"]["version"]
            assert "Mcp-Session-Id" not in headers
        else:
            assert headers["Mcp-Session-Id"] == session and headers["MCP-Protocol-Version"] == legacy
            if method == "tools/call":
                assert params["name"] == "ping" and params.get("arguments", {}) == {}
            if method == "notifications/cancelled":
                assert params["requestId"] == next(body["id"] for _, op, _, body in server.requests
                                                   if op == "tools/call")
        return
    meta = params["_meta"]
    client = meta["io.modelcontextprotocol/clientInfo"]
    assert client["name"] and client["version"] and meta["io.modelcontextprotocol/clientCapabilities"] == {}
    assert headers["MCP-Protocol-Version"] == meta["io.modelcontextprotocol/protocolVersion"] == modern
    assert headers["Mcp-Method"] == method and "Mcp-Session-Id" not in headers
    projected = sorted((k.lower(), v) for k, v in headers.items() if k.lower().startswith("mcp-param-"))
    if method == "tools/call":
        assert params["name"] == headers["Mcp-Name"] == route["name"]
        assert params["arguments"] == arguments
        assert projected == [
            ("mcp-param-account", "-12"), ("mcp-param-active", "false"),
            ("mcp-param-label", encoded(arguments["tag"])), ("mcp-param-memo", encoded(arguments["note"])),
            ("mcp-param-mode", "dry run"), ("mcp-param-region", encoded(arguments["target"]["city"])),
        ], projected
    else:
        assert not projected and "Mcp-Name" not in headers


def run(case, methods, *args, fails=False):
    endpoint = {"type": "http", "url": f"http://127.0.0.1:{server.server_port}/{case}",
                "headers": {"Authorization": "Bearer ${TRACKER_TOKEN}"},
                "timeoutMs": 900 if case.endswith("timeout") else 3000}
    config.write_text(json.dumps({"mcpServers": {"tracker": endpoint}}))
    server.requests = []
    server.closed = threading.Event()
    start = time.monotonic()
    p = subprocess.run([binary, "mcp", *args], env=env, cwd=root, input=b"", capture_output=True, timeout=4)
    elapsed = time.monotonic() - start
    assert all(secret.encode() not in p.stdout + p.stderr for secret in (token, session)), case
    if fails:
        assert p.returncode > 0 and p.stderr and not p.stdout, (case, p)
        if "duplicate" in args:
            assert json.loads(p.stderr)["error"] == "mcp_headers_invalid"
    else:
        assert p.returncode == 0, (case, p)
        if args[0] == "tools":
            assert json.loads(p.stderr) == {"warning": "mcp_headers_invalid", "excluded": len(invalid)}
        else:
            assert not p.stderr, p
    assert [(path, method) for path, method, _, _ in server.requests] == [
        ("/" + case, method) for method in methods
    ], (case, [row[:2] for row in server.requests], p)
    for request in server.requests:
        check_request(*request)
    if "tools/list" in methods and not case.startswith("legacy"):
        first, second = [msg["params"] for _, method, _, msg in server.requests if method == "tools/list"]
        assert "cursor" not in first and second["cursor"] == ""
    if case == "sse" or case.endswith("timeout"):
        assert server.closed.wait(1), case
    if case.endswith("timeout"):
        assert 0.5 < elapsed < 2.5, elapsed
    if case.endswith("timeout") or case == "disconnect":
        assert any(word in p.stderr.lower() for word in (b"uncertain", b"unknown", b"may have")), p
    if not fails:
        return json.loads(p.stdout)


with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
    root = Path(directory).resolve()
    config = root / "mcp.json"
    config.touch(mode=0o600)
    env = dict(HOME=str(root), BLUSH_HOME=str(root / "state"), BLUSH_MCP_CONFIG=str(config),
               TRACKER_TOKEN=token, PATH=str(root) + os.pathsep + os.environ["PATH"])
    # Inspect argv while forwarding requests to the host curl.
    curl = shutil.which("curl")
    assert curl, "Streamable HTTP requires curl"
    argv = root / "argv"
    wrapper = root / "curl"
    wrapper.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> {shlex.quote(str(argv))}\nexec {shlex.quote(curl)} "$@"\n')
    wrapper.chmod(0o700)
    (root / ".curlrc").write_text("location\n")
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    try:
        discover = ["server/discover"]
        listing = [*discover, "tools/list", "tools/list"]
        calling = [*listing, "tools/call"]
        call = ("call", "tracker", route["name"], json.dumps(arguments))
        assert run("json", listing, "tools", "tracker") == {
            "server": "tracker", "protocolVersion": modern, "tools": [basic, route]}
        assert run("json", listing, "schema", "tracker", route["name"]) == route
        run("json", listing, "call", "tracker", "duplicate", fails=True)
        for case in ("json", "sse"):
            assert run(case, calling, *call) == result
        for case in ("401", "403", "408", "429", "500", "version", "headers", "capability", "wrong-id"):
            run(case, discover, *call, fails=True)
        for case in ("redirect", "rejected", "disconnect", "timeout"):
            run(case, calling, *call, fails=True)
        handshake = [*discover, "initialize", "notifications/initialized", "tools/list", "tools/call", "DELETE"]
        assert run("legacy", handshake, "call", "tracker", "ping") == legacy_result
        assert run("legacy-error", handshake, "call", "tracker", "ping") == legacy_result
        cleanup = [*handshake[:-1], "notifications/cancelled", "DELETE"]
        run("legacy-timeout", cleanup, "call", "tracker", "ping", fails=True)
        assert all(secret not in argv.read_text() for secret in (token, session))
    finally:
        server.shutdown()
print("MCP HTTP discovery, headers, streaming, failures and legacy session checks passed.")
