#!@python@ -IS
"""Start one command in fresh Linux namespaces, with one writable checkout."""

import os
from pathlib import Path
import re
import sys

sys.path.insert(0, "@isolation@")
from checkout import cell_arguments, validate

USAGE = "usage: blush-box [--offline] /absolute/independent-clone -- PROGRAM [ARG...]"


def config(name, data):
    fd = os.memfd_create(name, flags=0)
    with os.fdopen(fd, "wb", closefd=False) as file:
        file.write(data)
        file.seek(0)
    return ["--file", str(fd), f"/etc/{name}"]


def main(args):
    if args == ["--help"]:
        print(USAGE)
        return
    offline = args[:1] == ["--offline"]
    if offline:
        args = args[1:]
    args = cell_arguments(args, "@stat@")
    if len(args) < 3 or args[1] != "--":
        raise ValueError(USAGE)
    root = validate(Path(args[0]))
    # Restore absent stdio before allocating pipes and configuration fds.
    null = os.open(os.devnull, os.O_RDWR)
    while null < 3:
        os.set_inheritable(null, True)
        null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.closerange(3, 2**31 - 1)
    command = [
        "@relay@", "@bwrap@", "--unshare-user", "--unshare-pid", "--unshare-cgroup",
        "--unshare-ipc", "--unshare-uts", "--hostname", "blush-box",
        "--disable-userns", "--assert-userns-disabled", "--uid", "1000", "--gid", "100",
        "--new-session", "--die-with-parent", "--dev", "/dev", "--proc", "/proc",
        "--tmpfs", "/tmp", "--tmpfs", "/home/cell", "--symlink", "/tmp", "/var/tmp",
        "--symlink", "@tools@/bin", "/bin", "--symlink", "/bin", "/usr/bin",
        "--symlink", "@blush@/bin", "/usr/local/bin", "--symlink", "@tools@/etc/ssl", "/etc/ssl",
    ]
    for path in Path("@closure@").read_text().splitlines():
        command += ["--ro-bind", path, path]
    if offline:
        command += ["--unshare-net"]
    elif Path("/etc/resolv.conf").exists():
        # Copy only nameserver addresses. Never bind host configuration.
        addresses = re.findall(rb"^[ \t]*nameserver[ \t]+([0-9a-fA-F:.]+)(?:[ \t]|$)",
                               Path("/etc/resolv.conf").read_bytes(), re.M)
        command += config("resolv.conf", b"".join(b"nameserver " + ip + b"\n" for ip in addresses))
    command += config("passwd", b"cell:x:1000:100:Cell:/home/cell:/bin/bash\n")
    command += config("group", b"cell:x:100:\n")
    command += config("hosts", b"127.0.0.1 localhost blush-box\n")
    command += ["--bind", str(root), "/work", "--chdir", "/work", "--remount-ro", "/",
                "--", "/bin/bash", "-c", 'exec -- "$@"', "blush-box", *args[2:]]
    # The reaper's /proc/1/environ contains the initial environment of bwrap.
    os.execve(command[0], command, dict(PATH="/usr/local/bin:/bin", HOME="/home/cell",
              USER="cell", LOGNAME="cell", SHELL="/bin/bash", LANG="C.UTF-8",
              SSL_CERT_FILE="/etc/ssl/certs/ca-bundle.crt"))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"blush-box: {exc}", file=sys.stderr)
        sys.exit(125)
