"""Numeric-loopback HTTP fixtures. Never ask the host's DNS resolver for a name."""
from http.server import HTTPServer, SimpleHTTPRequestHandler
from socketserver import TCPServer, ThreadingMixIn


class LoopbackHTTPServer(HTTPServer):
    def server_bind(self):
        if self.server_address[0] != "127.0.0.1":
            raise ValueError("test fixtures must bind to IPv4 loopback")
        # HTTPServer.server_bind performs a synchronous reverse lookup even for
        # a numeric loopback address. Keep the real bind and subsequent listen.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class ThreadingLoopbackHTTPServer(ThreadingMixIn, LoopbackHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    from functools import partial
    from pathlib import Path
    import sys

    # A switch back to HTTPServer's reverse lookup must fail even on a
    # development machine with a working, fast resolver.
    def offline(event, _args):
        if event == "socket.gethostbyaddr":
            raise AssertionError("a loopback test attempted a reverse DNS lookup")

    sys.addaudithook(offline)
    with ThreadingLoopbackHTTPServer(("127.0.0.1", int(sys.argv[1])),
                                     partial(SimpleHTTPRequestHandler, directory="public")) as server:
        print("BLUSH_PREVIEW_READY", server.server_port, flush=True)
        # Independent evidence for a failed task-capture assertion, not a
        # substitute for reading and validating the actual Blush stream.
        Path(sys.argv[2]).write_text(f"listening; flushed port {server.server_port}")
        server.serve_forever()
