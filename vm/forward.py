"""Run inside the guest as cell. Send both byte streams before the exit code."""

import fcntl
import os
import select
import struct
import subprocess
import sys
import termios


def send(channel, data):
    # A single ordered port prevents shutdown racing a different output queue.
    wire.write(f"{channel} {len(data)}\n".encode() + data)
    wire.flush()


def forward(argv):
    try:
        child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE)
    except OSError as exc:
        send(2, f"blush-vm: {exc}\n".encode(errors="replace"))
        return 127 if isinstance(exc, FileNotFoundError) else 126

    with child, os.fdopen(os.pidfd_open(child.pid), "rb") as done:
        streams = {child.stdout: 1, child.stderr: 2}
        while True:
            ready = select.select([done, *streams], [], [])[0]
            if done in ready:
                break
            for stream in ready:
                data = os.read(stream.fileno(), 65536)
                if data:
                    send(streams[stream], data)
                else:
                    del streams[stream]

        # Descendants can retain a pipe indefinitely. Drain just the bytes
        # queued at foreground exit, then let the guest shut down.
        for stream, channel in streams.items():
            pending = fcntl.ioctl(stream, termios.FIONREAD, bytes(4))
            remaining, = struct.unpack("i", pending)
            while remaining:
                chunk = os.read(stream.fileno(), min(remaining, 65536))
                send(channel, chunk)
                remaining -= len(chunk)
        code = child.wait()
        return code if code >= 0 else 128 - code


with os.fdopen(3, "wb") as wire:
    sys.exit(forward(sys.argv[1:]))
