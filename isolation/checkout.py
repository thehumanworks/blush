"""Common checks before exposing a writable project to an isolated process."""

import os
from pathlib import Path
import pwd
import re
import stat


def validate(project):
    if not project.is_absolute() or not project.is_dir() or project.is_symlink():
        raise ValueError("expected an absolute directory, not a symlink")
    root = project.resolve(strict=True)
    uid = os.getuid()
    homes = [Path.home(), Path(pwd.getpwuid(uid).pw_dir)]
    if not uid or root.stat().st_uid != uid or any(
        home.resolve().is_relative_to(root) for home in homes
    ):
        raise ValueError("choose a disposable project owned by an ordinary user")
    git = root / ".git"
    if (any(path.is_symlink() or not path.is_dir() for path in [git, git / "objects"])
            or os.path.lexists(git / "objects/info/alternates")):
        raise ValueError("expected an independent Git clone")

    # Bubblewrap binds recursively. Check mount points, including same-device binds.
    for line in Path("/proc/self/mountinfo").read_bytes().splitlines():
        mount = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), line.split(b" ", 5)[4])
        if mount.startswith(os.fsencode(root) + b"/"):
            raise ValueError(f"nested mount {os.fsdecode(mount)!r}")

    def fail(error):
        raise error

    for directory, _, files, fd in os.fwalk(root, onerror=fail):
        for name in files:
            entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not stat.S_ISLNK(entry.st_mode) and (
                not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1
            ):
                raise ValueError(f"special file or hard link {os.path.join(directory, name)!r}")
    return root
