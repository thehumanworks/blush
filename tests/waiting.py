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


def registered(child, watches=1):
    deadline = time.monotonic() + 3
    while child.poll() is None and time.monotonic() < deadline:
        if sys.platform == "darwin":
            if subprocess.call([os.environ["BLUSH_TEST_PROCESS"], str(child.pid), str(watches)]) == 0:
                return child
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
