"""A second writer uses up available space immediately before Blush writes."""
import fcntl
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

source = Path(__file__).with_suffix(".c")
if not __debug__:
    raise RuntimeError("The race test requires Python assertions")


def race(executable, mode):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        reader, writer = os.pipe()
        control, gate = socket.socketpair()
        with control, gate, os.fdopen(reader, "rb", 0) as sink, os.fdopen(writer, "wb", 0) as other:
            assert os.get_blocking(writer)
            size = os.fpathconf(writer, "PC_PIPE_BUF")
            # Grow the pipe to its actual limit before sharing the descriptor.
            # A readiness check alone cannot rule out a later capacity increase.
            filled = 0
            os.set_blocking(writer, False)
            try:
                while other.write(bytes(size)) == size:
                    filled += size
                    assert filled <= 16 << 20
            finally:
                os.set_blocking(writer, True)
            drained = sink.read(size)
            assert filled and drained == bytes(size)
            # Darwin sets FWASWRITTEN on first use. Compare the complete
            # flag word after priming, before Blush can touch the pipe.
            flags = fcntl.fcntl(writer, fcntl.F_GETFL)
            assert not flags & os.O_NONBLOCK
            control.settimeout(3)
            with subprocess.Popen([executable, mode, str(gate.fileno())], cwd=root,
                                  pass_fds=[gate.fileno()], stdin=subprocess.DEVNULL, stdout=other) as child:
                gate.close()
                try:
                    assert control.recv(1) == b"?"
                    assert fcntl.fcntl(writer, fcntl.F_GETFL) == flags
                    written = other.write(bytes(size))
                    assert written == size
                    assert (root / "out").read_bytes() == b"X" * size
                    start = time.monotonic()
                    control.sendall(b"!")
                    if mode == "cancel":
                        time.sleep(.05)
                        (root / "cancel").touch()
                    control.settimeout(2)
                    assert control.recv(1) == b"+", child.poll()
                    elapsed = time.monotonic() - start
                    assert fcntl.fcntl(writer, fcntl.F_GETFL) == flags
                    other.close()
                    os.set_blocking(reader, False)
                    assert sink.read() == bytes(filled)
                    assert sink.read(1) == b""  # No stale echo writer, even before process exit.
                    control.sendall(b"!")
                    assert child.wait(timeout=3) == 0
                    print(f"Competing writer, {mode} and cleanup passed in {elapsed:.3f}s.")
                finally:
                    if child.poll() is None:
                        control.close()
                        sink.close()
                        try:
                            child.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            child.kill()


with tempfile.TemporaryDirectory() as directory:
    exe = Path(directory) / "race"
    subprocess.run(["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-Wno-unused-command-line-argument",
                    source, "-o", exe], check=True)
    subprocess.run([exe, "startup"], cwd=directory, stdin=subprocess.DEVNULL, check=True, timeout=5)
    print("Bounded Bash startup source is complete before exec and needs no temporary file.")
    subprocess.run([exe, "interrupt"], cwd=directory, stdin=subprocess.DEVNULL, check=True, timeout=5)
    root = Path(directory)
    for name in ("api", "new"):
        package = root / name
        package.mkdir()
        for leaf in ("source", "marker", "out"):
            (package / leaf).write_text(f"{name}-{leaf}\n")
    subprocess.run([exe, "swap"], cwd=root / "api", stdin=subprocess.DEVNULL, check=True, timeout=5)
    assert (root / "moved/out").read_text() == "api-source\napi-marker\n"
    assert (root / "api/out").read_text() == "new-out\n"
    print("Directory swap between validation and open kept redirects and stages together.")
    for mode in ("timeout", "cancel"):
        race(exe, mode)
