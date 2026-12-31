"""Synchronize black-box readers on kernel watch registration."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def finish(child, code=0):
    with child:
        try:
            out, err = child.communicate(timeout=6)
        except subprocess.TimeoutExpired:
            child.kill()
            raise
    assert child.returncode == code, (child.args, child.returncode, out[:200], err[:200])
    assert not (out and err), (out, err)
    return json.loads(out or err)


def armed(pid, home, watches=1, readers=1):
    if sys.platform == "darwin":
        status = subprocess.call([os.environ["BLUSH_TEST_PROCESS"], str(pid),
                                  home / ".mail-v1.lock", str(readers)])
        assert status in (0, 1), status
        return status == 0
    for fd in Path(f"/proc/{pid}/fdinfo").glob("*"):
        try:
            if fd.read_bytes().count(b"inotify wd:") >= watches:
                readers -= 1
                if readers == 0:
                    # As on Darwin, the kernel descriptors can be visible
                    # before registration has finished under the lock.
                    with (Path(home) / ".mail-v1.lock").open("rb") as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            return False
                    return True
        except FileNotFoundError:
            pass
    return False


def registered(child, home, watches=1, readers=1):
    deadline = time.monotonic() + 3
    while child.poll() is None and time.monotonic() < deadline:
        if armed(child.pid, home, watches, readers) and child.poll() is None:
            return child
        time.sleep(.002)
    if child.poll() is None:
        child.kill()
    raise AssertionError(("watch not armed", child.args, child.communicate(timeout=2)))
