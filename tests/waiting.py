"""Synchronize black-box readers on kernel watch registration."""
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


def registered(child, home, watches=1):
    deadline = time.monotonic() + 3
    while child.poll() is None and time.monotonic() < deadline:
        if sys.platform == "darwin":
            status = subprocess.call([os.environ["BLUSH_TEST_PROCESS"], str(child.pid), home / ".mail-v1.lock"])
            if status == 0 and child.poll() is None:
                return child
            if status not in (0, 1):
                break
            time.sleep(.002)
            continue
        for fd in Path(f"/proc/{child.pid}/fdinfo").glob("*"):
            try:
                if fd.read_bytes().count(b"inotify wd:") >= watches:
                    return child
            except FileNotFoundError:
                pass
        time.sleep(.002)
    if child.poll() is None:
        child.kill()
    raise AssertionError(("watch not armed", child.args, child.communicate(timeout=2)))
