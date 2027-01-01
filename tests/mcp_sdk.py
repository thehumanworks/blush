"""Optional interoperability check with the official Python MCP SDK (see docs/mcp.md)."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from typing import Annotated

from mcp.server import MCPServer
from pydantic import BaseModel, Field


class Reply(BaseModel):
    message: str
    count: int


def serve(mode):
    server = MCPServer("Blush interoperability check", version="1")

    @server.tool()
    def echo(message: Annotated[str, Field(json_schema_extra={"x-mcp-header": "Message"})],
             count: int = 1) -> Reply:
        """Return the literal input and number."""
        return Reply(message=message, count=count)

    @server.tool()
    def refusal() -> None:
        """Return a controlled tool error."""
        raise ValueError("test refusal")

    if mode == "stdio":
        server.run()
    else:
        server.run("streamable-http", host="127.0.0.1", port=int(sys.argv[3]),
                   json_response=mode == "json")


def check(server, name, legacy=False):
    server["protocol"] = "legacy" if legacy else "auto"
    config.write_text(json.dumps({"mcpServers": {name: server}}))

    def invoke(*args, status=0):
        p = subprocess.run([binary, *args], env=env, stdin=subprocess.DEVNULL, cwd=home,
                           capture_output=True, timeout=35)
        assert p.returncode == status, (args, p.returncode, p.stderr[:300])
        return json.loads(p.stdout)

    tools = invoke("mcp", "tools", name)
    assert tools["protocolVersion"] == ("2025-11-25" if legacy else "2026-07-28"), tools
    schema = next(t for t in tools["tools"] if t["name"] == "echo")
    assert schema["inputSchema"]["properties"]["message"]["x-mcp-header"] == "Message"
    assert schema["outputSchema"]["properties"]["count"]["type"] == "integer"
    message = "  東京 café\n'single' \"double\" $(touch wrong)"
    reply = invoke("-c", 'exec "$1" echo --message "$2" --count 7', "agent", name, message)
    assert reply["structuredContent"] == {"message": message, "count": 7}, reply
    assert reply["content"] and not reply.get("isError") and not (home / "wrong").exists()
    if not legacy:
        failure = invoke("mcp", "call", name, "refusal", status=1)
        assert failure["isError"] is True, failure
    print(name, tools["protocolVersion"], "passed", flush=True)


def http(mode):
    address = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((address, 0))
        port = sock.getsockname()[1]
    with subprocess.Popen([sys.executable, "-I", __file__, "--serve", mode, str(port)],
                          env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          cwd=home) as child:
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    with socket.create_connection((address, port), timeout=0.5):
                        break
                except OSError:
                    assert child.poll() is None and time.monotonic() < deadline, "SDK startup failed"
                    time.sleep(0.05)
            for legacy in (False, True):
                check({"url": f"http://{address}:{port}/mcp"}, mode, legacy)
        finally:
            child.terminate()
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        serve(sys.argv[2])
    else:
        binary = Path(sys.argv[1]).resolve(strict=True)
        with tempfile.TemporaryDirectory() as root:
            home = Path(root).resolve()
            config = home / "mcp.json"
            config.touch(mode=0o600)
            env = dict(PATH=os.environ["PATH"], HOME=str(home), BLUSH_MCP_CONFIG=str(config))
            for old in (False, True):
                check({"command": sys.executable, "args": ["-I", __file__, "--serve", "stdio"]},
                      "localTools", old)
            for mode in ("sse", "json"):
                http(mode)
