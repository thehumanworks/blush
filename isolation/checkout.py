"""Common checks before exposing a writable project to an isolated process."""

import os
from pathlib import Path
import pwd
import re
import stat
import sys


def cell_arguments(args, stat_tool):
    """Verify a queued host task before sharing its selected checkout."""
    if args[:1] != ["--expect-cell"]:
        return args
    if len(args) < 5 or args[3] != "--" or not args[4]:
        raise ValueError("expected a bound checkout and a program")
    import json
    import subprocess

    work = Path(args[2])
    try:
        version, name, instance, checkout, git = args[1].split("/")
        folder = work.parent
        if (version != "v2" or not work.is_absolute() or work.name != "work"
                or folder.name != name.encode().hex() or folder.parent.name != "cells-v1"
                or folder.is_symlink() or folder.parent.is_symlink()):
            raise ValueError()
        # Trusted, stationary cell metadata. Never read it from the checkout.
        fd = os.open(folder / "cell.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError()
            raw = handle.read(65537)
            if len(raw) > 65536:
                raise ValueError()
        cell = json.loads(raw)
        if cell["work"] != str(work) or cell["name"] != name or cell["instance"] != instance:
            raise ValueError()

        # Python lacks statx on Linux and rounds macOS birth times to a
        # float. Read exact nanoseconds from the bundled or system stat.
        paths = [work, work / ".git"]
        fmt = ["-f", "%.9FB"] if sys.platform == "darwin" else ["--printf=%.9W\n"]
        births = subprocess.check_output([stat_tool, *fmt, *paths], env={"LC_ALL": "C"},
                                         stderr=subprocess.DEVNULL).splitlines()
        for path, expected, birth in zip(paths, [checkout, git], births):
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or not re.fullmatch(rb"[0-9]+\.[0-9]{9}", birth):
                raise ValueError()
            ns = int(birth.replace(b".", b""))
            if not ns or expected != f"{info.st_dev}.{info.st_ino}.{ns}":
                raise ValueError()
        if len(births) != len(paths):
            raise ValueError()
    except (KeyError, OSError, ValueError, TypeError, RecursionError, subprocess.CalledProcessError):
        raise ValueError("selected cell changed before launch or could not be verified. "
                         "Check cell show NAME and use a fresh key for new work.") from None
    return args[2:]


def validate(project):
    if not project.is_absolute() or not project.is_dir() or project.is_symlink():
        raise ValueError("expected an absolute directory, not a symlink")
    root = project.resolve(strict=True)
    uid = os.getuid()
    homes = {Path.home().resolve(), Path(pwd.getpwuid(uid).pw_dir).resolve()}
    # On a case-folding volume resolve() can preserve a different spelling.
    # Compare actual directories as well, including ancestors of a new HOME.
    if not uid or root.stat().st_uid != uid or any(
        path.exists() and root.samefile(path)
        for home in homes for path in (home, *home.parents)
    ):
        raise ValueError("choose a disposable project owned by an ordinary user")
    git = root / ".git"
    if (any(path.is_symlink() or not path.is_dir() for path in [git, git / "objects"])
            or os.path.lexists(git / "objects/info/alternates")):
        raise ValueError("expected an independent Git clone")

    if sys.platform == "linux":
        # Bubblewrap binds recursively. Include same-device bind mounts.
        for line in Path("/proc/self/mountinfo").read_bytes().splitlines():
            mount = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), line.split(b" ", 5)[4])
            if mount.startswith(os.fsencode(root) + b"/"):
                raise ValueError(f"nested mount {os.fsdecode(mount)!r}")

    def fail(error):
        raise error

    device = root.stat().st_dev
    for directory, _, files, fd in os.fwalk(root, onerror=fail):
        if os.fstat(fd).st_dev != device:
            raise ValueError(f"nested volume {directory!r}")
        for name in files:
            entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISLNK(entry.st_mode) and (
                not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1
            ):
                raise ValueError(f"special file or hard link {os.path.join(directory, name)!r}")
    return root
