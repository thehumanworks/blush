"""Offline MCP wire and process checks. This file doubles as the stdio server."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

MODERN, LEGACY = "2026-07-28", "2025-11-25"
DISCOVER, LIST, CALL = "server/discover", "tools/list", "tools/call"
INIT, READY, CANCEL = "initialize", "notifications/initialized", "notifications/cancelled"
CATALOG = [DISCOVER, LIST, LIST]
INVOKE = [*CATALOG, CALL]
SECRET = b"private-server-stderr"
LARGE = 900719925474099312345
FIRST = {"name": "other", "inputSchema": {"type": "object"}}
TOOL = {
    "name": "write", "description": "α\n$(touch executed)",
    "inputSchema": {"type": "object", "properties": {
        "title": {"type": "string"}, "count": {"type": "integer"},
        "enabled": {"type": "boolean"}, "rows": {"type": "array"},
        "extra": {"type": "object"},
    }},
    "outputSchema": {"type": "array"}, "x-detail": {"exact": LARGE},
}
RESULT = {
    "resultType": "complete", "isError": False,
    "content": [{"type": "text", "text": "a\n東京 🧪\r\n$(touch executed)"},
                {"type": "image", "mimeType": "image/png", "data": "YQ=="}],
    "structuredContent": [None, True, {"big": LARGE}], "_meta": {"x": 2}, "x-more": 0,
}
ASK = {"resultType": "input_required", "requestState": "st-1", "inputRequests": {
    "q": {"method": "elicitation/create", "params": {
        "message": "Name?", "requestedSchema": {"type": "object", "properties": {}}}}}}
ERROR = {"code": -32601, "message": "method not found"}


def frame(message):
    return json.dumps(message, ensure_ascii=False).encode() + b"\n"


def serve(mode, path):
    signal.alarm(10)
    out = sys.stdout.buffer
    with open(path, "ab", buffering=0) as log:
        log.write(frame({"pid": os.getpid()}))
        sys.stderr.buffer.write(SECRET + b"\n")
        sys.stderr.buffer.flush()
        page = 0
        for line in sys.stdin.buffer:
            log.write(line)
            request = json.loads(line.decode("utf-8"))
            method = request["method"]
            if method in (READY, CANCEL):
                continue
            reply = {"jsonrpc": "2.0", "id": request["id"]}
            if method == DISCOVER:
                if mode in ("silent", "late"):
                    old = request["id"]
                    continue
                if mode == "partial":
                    out.write(b'{"jsonrpc":')
                    out.flush()
                    continue
                if mode == "fallback":
                    reply["error"] = ERROR
                elif mode == "preinit":
                    reply["error"] = dict(ERROR, code=-32002)
                elif mode == "modern-error":
                    reply["error"] = dict(ERROR, code=-32020)
                else:
                    reply["result"] = {
                        "supportedVersions": ["2099-01-01"] if mode == "version" else [MODERN],
                        "capabilities": {} if mode == "no-tools" else {"tools": {}},
                    }
                    if mode == "bad-discovery":
                        reply["result"]["resultType"] = "experimental"
            elif method == INIT:
                if mode == "late":
                    out.write(frame(dict(jsonrpc="2.0", id=old, error=ERROR)))
                if mode == "silent":
                    out.write(frame({"jsonrpc": "2.0", "method": "ping", "id": "server"}))
                    out.flush()
                    log.write(sys.stdin.buffer.readline())
                reply["result"] = {"protocolVersion": LEGACY, "capabilities": {"tools": {}},
                                   "serverInfo": {"name": "fixture", "version": "1"}}
            elif method == LIST:
                page += 1
                if page == 1:
                    reply["result"] = {"tools": [FIRST], "nextCursor": ""}
                elif page == 2:
                    result = {"tools": [FIRST if mode == "duplicate" else TOOL]}
                    if mode in ("cycle", "bad-cursor"):
                        result["nextCursor"] = "" if mode == "cycle" else 42
                    if mode in ("ask-list", "bad-list", "unknown-list"):
                        result["resultType"] = {"ask-list": "input_required", "bad-list": False,
                                                "unknown-list": "future"}[mode]
                    reply["result"] = result
                else:
                    return
            elif method == CALL:
                if mode == "lost":
                    return
                if mode in ("timeout", "interrupt"):
                    signal.signal(signal.SIGTERM, signal.SIG_IGN)
                    continue
                if mode == "rpc-error":
                    reply["error"] = ERROR
                else:
                    reply["result"] = {"ask": ASK, "error": dict(RESULT, isError=True)}.get(mode, RESULT)
            else:
                return

            data = frame(reply)
            if method == CALL:
                if mode == "wrong-id":
                    data = frame(dict(reply, id="unrelated")) + data
                elif mode == "ambiguous":
                    data = frame(dict(reply, error=ERROR))
                elif mode == "utf8":
                    data = data.replace("東京".encode(), b"\xff")
                elif mode == "truncated":
                    out.write(data[:-1])
                    return
                elif mode == "oversize":
                    data = frame(dict(reply, result=dict(RESULT, padding="x" * (8 << 20))))
            if mode == "modern":
                out.write(frame({"jsonrpc": "2.0", "method": "notifications/progress",
                                 "params": {"progressToken": "step", "progress": 1}}))
            out.write(data)
            out.flush()
            if mode == "blocked" and page == 2:
                # Read only the beginning of the call. The body exceeds pipe capacity.
                prefix = sys.stdin.buffer.read(128)
                log.write(frame({"startedCall": b'"tools/call"' in prefix}))
                time.sleep(6)
                return
        if mode == "timeout":
            time.sleep(6)  # Ignore EOF too. Blush must stop and reap us.


def check_wire(messages, methods, arguments, mode):
    if mode == "silent":
        assert messages.pop(2) == {"jsonrpc": "2.0", "id": "server", "result": {}}
    if mode == "blocked":
        assert messages.pop() == {"startedCall": True}
    if mode in ("timeout", "partial", "interrupt"):
        cancel = messages.pop()
        assert cancel["jsonrpc"] == "2.0" and cancel["method"] == CANCEL
        assert "id" not in cancel and cancel["params"]["requestId"] == messages[-1]["id"]
    assert [m["method"] for m in messages] == methods, messages
    ids = set()
    page = 0
    for request in messages:
        method = request["method"]
        assert request["jsonrpc"] == "2.0"
        if method == READY:
            assert "id" not in request
            continue
        number = request["id"]
        assert type(number) in (int, str) and number not in ids, request
        ids.add(number)
        params = request.get("params", {})
        if method == INIT:
            assert params["protocolVersion"] == LEGACY and params["capabilities"] == {}
            info = params["clientInfo"]
        elif method == DISCOVER or INIT not in methods:
            meta = params["_meta"]
            assert meta["io.modelcontextprotocol/protocolVersion"] == MODERN
            assert meta["io.modelcontextprotocol/clientCapabilities"] == {}
            info = meta["io.modelcontextprotocol/clientInfo"]
        else:
            assert "_meta" not in params
            info = None
        if method in (DISCOVER, INIT) or INIT not in methods:
            assert info["name"] and info["version"]
        if method == LIST:
            if page == 0:
                assert "cursor" not in params
            else:
                assert params["cursor"] == ""
            page += 1
        if method == CALL:
            assert params["name"] == "write"
            # Python equality alone conflates true and 1.
            assert json.dumps(params["arguments"], sort_keys=True) == json.dumps(arguments, sort_keys=True), params


def suite(binary, root):
    env = {"HOME": str(root), "BLUSH_HOME": str(root / "state"), "PATH": os.environ["PATH"]}
    config = root / ".config/blush/mcp.json"
    config.parent.mkdir(parents=True)
    config.touch(mode=0o600)
    log = root / "requests"

    def run(*args, mode="modern", methods=(), arguments=None, code=0, stdin=b""):
        log.write_bytes(b"")
        server = {"command": sys.executable, "args": ["-I", "-S", str(Path(__file__).resolve()),
                                                      "--serve", mode, str(log)],
                  "timeoutMs": 800 if mode in ("timeout", "blocked", "partial") else 3000}
        if mode == "legacy":
            server["protocol"] = "legacy"
        config.write_text(json.dumps({"mcpServers": {"fixture": server}}))
        with subprocess.Popen([binary, *args], cwd=root, env=env, start_new_session=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                if mode == "interrupt":
                    deadline = time.monotonic() + 2
                    while b'"tools/call"' not in log.read_bytes() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    proc.send_signal(signal.SIGINT)
                stdout, stderr = proc.communicate(stdin, timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                raise
            finally:
                records = [json.loads(line.decode()) for line in log.read_bytes().splitlines()]
                starts = [entry["pid"] for entry in records if set(entry) == {"pid"}]
                for pid in starts:
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        continue
                    if os.getpgid(pid) == proc.pid:
                        os.killpg(proc.pid, signal.SIGKILL)
                    raise AssertionError((mode, "server still alive or unreaped", pid))
        detail = (args, mode, proc.returncode, stdout[:300], stderr[:300])
        assert SECRET not in stdout + stderr and not (root / "executed").exists(), detail
        if mode == "interrupt":
            assert json.loads(stderr)["error"] == "mcp_cancelled", detail
        if mode in ("partial", "blocked", "timeout"):
            assert json.loads(stderr)["error"] == "mcp_timeout", detail
        if code is None:
            assert proc.returncode > 0 and stderr and not stdout, detail
        else:
            assert proc.returncode == code and stdout, detail
        assert len(starts) == bool(methods), (detail, starts)
        check_wire(records[1:], list(methods), {} if arguments is None else arguments, mode)
        return stdout

    assert b"mcp" in run("help", "mcp")
    assert json.loads(run("--json", "describe", "mcp"))["name"] == "mcp"
    run("--json", "complete", "mcp tools ")
    assert json.loads(run("mcp", "servers")) == {"servers": [{"name": "fixture", "transport": "stdio"}]}
    tools = ("mcp", "tools", "fixture")
    call = ("mcp", "call", "fixture", "write")
    handshake = [INIT, READY, LIST, LIST]
    for mode, methods in [("modern", CATALOG), ("legacy", handshake),
                          *((mode, [DISCOVER, *handshake]) for mode in ("fallback", "silent", "late", "preinit"))]:
        assert json.loads(run(*tools, mode=mode, methods=methods)) == {
            "server": "fixture", "protocolVersion": MODERN if mode == "modern" else LEGACY,
            "tools": [FIRST, TOOL]}
    assert json.loads(run("mcp", "--json", "schema", "fixture", "write", methods=CATALOG)) == TOOL
    args = {"title": "a\n🧪 ' \" $(touch executed)", "extra": {"n": LARGE, "x": [2.5, False, None]}}
    raw = json.dumps(args, ensure_ascii=False, indent=2)
    assert json.loads(run(*call, raw, methods=INVOKE, arguments=args)) == RESULT
    assert json.loads(run(*call, "-", stdin=raw.encode(), methods=INVOKE, arguments=args)) == RESULT
    flags = ["--title", "false", "--count", "-2", "--enabled", "true",
             "--rows", '[null,"3"]', "--extra", '{"x":1}']
    expected = {"title": "false", "count": -2, "enabled": True, "rows": [None, "3"], "extra": {"x": 1}}
    assert json.loads(run(*call, *flags, methods=INVOKE, arguments=expected)) == RESULT
    assert json.loads(run(*call, mode="error", code=1, methods=INVOKE)) == dict(RESULT, isError=True)
    assert json.loads(run(*call, mode="ask", code=3, methods=INVOKE)) == ASK

    for bad in [("[]",), ("{",), ("--title", "a", "--title", "b")]:
        run(*call, *bad, code=None)
    run(*call, "-", stdin=b'{"x":"' + b"x" * (1 << 20) + b'"}', code=None)
    run(*call[:-1], "Write", methods=CATALOG, code=None)
    for mode in ("version", "no-tools", "modern-error", "bad-discovery"):
        run(*tools, mode=mode, methods=[DISCOVER], code=None)
    for mode in ("ask-list", "bad-list", "unknown-list"):
        run(*call, mode=mode, methods=CATALOG, code=None)
    for mode in ("cycle", "bad-cursor", "duplicate"):
        run(*tools, mode=mode, methods=CATALOG, code=None)
    run(*tools, mode="partial", methods=[DISCOVER], code=None)
    run(*call, "-", mode="blocked", stdin=frame({"title": "x" * 950_000}), methods=CATALOG, code=None)
    run(*call, mode="interrupt", methods=INVOKE, code=None)
    for mode in ("wrong-id", "ambiguous", "utf8", "truncated", "oversize", "rpc-error", "lost", "timeout"):
        run(*call, mode=mode, methods=INVOKE, code=None)


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        serve(*sys.argv[2:])
    else:
        with tempfile.TemporaryDirectory() as tmp:
            suite(Path(sys.argv[1]).resolve(strict=True), Path(tmp).resolve())
        print("MCP stdio negotiation, pagination, calls, framing and cleanup passed.")
