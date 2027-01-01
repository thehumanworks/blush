#!@python@ -I
"""Start one disposable Linux guest. Only the project is shared with the host."""

import contextlib
import errno
import fcntl
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import termios

APPLE = sys.platform == "darwin"
BUNDLE = Path(__file__).resolve().parent
sys.path.insert(0, str(BUNDLE) if APPLE else "@isolation@")
from checkout import cell_arguments, validate

USAGE = "usage: blush-vm [--offline] /absolute/disposable-project " + (
    "-- command [args...]" if APPLE else "[-- command [args...]]")


def exchange(control, command):
    # Keep argv and the final status off all user-visible devices. An empty argv
    # opens the Blush terminal. No quoting or evaluation by a host shell.
    with control.makefile("rb") as replies:
        control.settimeout(20)
        if replies.readline(16) != b"ready\n":
            raise RuntimeError("guest failed during startup")
        control.sendall(f"{len(command)}\n".encode() + b"".join(
            os.fsencode(arg) + b"\0" for arg in command))
        control.settimeout(None)
        streams = {b"1": sys.stdout.buffer, b"2": sys.stderr.buffer}
        while True:
            header = replies.readline(16)
            channel, _, field = header[:-1].partition(b" ")
            if not header.endswith(b"\n") or not field.isdigit():
                raise RuntimeError("guest stopped without a command status")
            value = int(field)
            if channel == b"0" and value <= 255:
                control.sendall(b"ok\n")
                return value
            if channel not in streams or not 0 < value <= 65536:
                raise RuntimeError("invalid guest output")
            data = replies.read(value)
            if len(data) != value:
                raise RuntimeError("incomplete guest output")
            try:
                streams[channel].write(data)
                streams[channel].flush()
            except BrokenPipeError:
                # A downstream reader exited. A broken control socket instead
                # means the VM failed. Avoid another flush on interpreter exit.
                null = os.open(os.devnull, os.O_WRONLY)
                os.dup2(null, 1)
                os.dup2(null, 2)
                raise SystemExit(141)


def restore_terminal(attrs, flags):
    # QEMU changes O_NONBLOCK on the shared open file description. Killing
    # QEMU skips its normal cleanup, so restore the original status flags too.
    for fd, value in flags.items():
        fcntl.fcntl(fd, fcntl.F_SETFL, value)
    try:
        termios.tcsetattr(0, termios.TCSANOW, attrs)
    except termios.error as exc:
        if exc.args[0] != errno.EIO:  # The terminal can disappear on SIGHUP.
            raise


def qemu_args(stack, guest, log, offline, command):
    qemu = [
        "@qemu@", "-nodefaults", "-no-user-config", "-no-reboot",
        "-run-with", "exit-with-parent=on",
        "-machine", "microvm,rtc=on", "-accel", "kvm", "-cpu", "host",
        "-smp", "1", "-m", "320M", "-display", "none", "-monitor", "none",
        "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny",
        "-kernel", "@kernel@", "-initrd", "@initrd@",
        "-append", "console=ttyS0 panic=1 pci=off loglevel=3",
        "-drive", "if=none,id=tools,format=raw,readonly=on,file=@disk@",
        "-device", "virtio-blk-device,drive=tools",
        "-fsdev", "local,id=project,path=.,security_model=none,multidevs=forbid",
        "-device", "virtio-9p-device,fsdev=project,mount_tag=project",
        "-device", "virtio-serial-device",
    ]
    if not offline:
        qemu += ["-netdev", "user,id=net", "-device", "virtio-net-device,netdev=net"]

    qemu += ["-serial", f"file:/proc/self/fd/{log.fileno()}"]
    qemu += ["-chardev", f"socket,id=control,fd={guest.fileno()}",
             "-device", "virtserialport,nr=1,chardev=control"]
    if not command:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise ValueError("interactive Blush requires a terminal")
        flags = {fd: fcntl.fcntl(fd, fcntl.F_GETFL) for fd in (0, 1, 2) if os.isatty(fd)}
        stack.callback(restore_terminal, termios.tcgetattr(0), flags)
        qemu += ["-chardev", "stdio,id=tty,signal=off",
                 "-device", "virtconsole,nr=0,chardev=tty"]
    return qemu


def launch(stack, project, offline, command):
    control, guest = socket.socketpair()
    stack.enter_context(control)
    stack.enter_context(guest)
    if APPLE:
        if not command:
            raise ValueError("the Apple Silicon guest requires -- PROGRAM [args...]")
        log = stack.enter_context(tempfile.TemporaryFile())
        argv = [BUNDLE / "blush-vz", BUNDLE / "guest", str(guest.fileno()),
                str(log.fileno()), "offline" if offline else "nat", str(os.getpid())]
    else:
        log = stack.enter_context(os.fdopen(os.memfd_create("boot"), "rb"))
        argv = qemu_args(stack, guest, log, offline, command)

    descriptors = [log.fileno(), guest.fileno()]
    with subprocess.Popen(argv, env={}, cwd=project, pass_fds=descriptors,
                          stdin=subprocess.DEVNULL if command else None) as vm:
        guest.close()
        try:
            status = exchange(control, command)
            if vm.wait(timeout=5):
                raise RuntimeError("VM exited abnormally")
            return status
        except (RuntimeError, OSError):
            # Boot output is guest data. Keep control codes off the terminal.
            detail = os.pread(log.fileno(), 4096, 0)
            if detail:
                print(f"blush-vm: boot log {detail!r}", file=sys.stderr)
            raise
        finally:
            if vm.poll() is None:
                vm.kill()


def main(args):
    if args == ["--help"]:
        print(USAGE)
        return 0
    offline = args[:1] == ["--offline"]
    if offline:
        args = args[1:]
    args = cell_arguments(args, "/usr/bin/stat" if APPLE else "@stat@")
    if not args or (len(args) != 1 and (len(args) < 3 or args[1] != "--")):
        raise ValueError(USAGE)
    if os.getuid() == 0:
        raise ValueError("run as an ordinary user")
    if not APPLE and not os.access("/dev/kvm", os.R_OK | os.W_OK):
        raise RuntimeError("read/write access to /dev/kvm is required")
    with contextlib.ExitStack() as stack:
        return launch(stack, validate(Path(args[0])), offline, args[2:])


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    try:
        sys.exit(main(sys.argv[1:]))
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, termios.error) as exc:
        print(f"blush-vm: {exc}", file=sys.stderr)
        sys.exit(125)
