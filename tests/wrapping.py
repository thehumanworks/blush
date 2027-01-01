"""Check physical rows and cursor positions in a private, narrow terminal."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

binary = str(Path(sys.argv[1]).resolve(strict=True))


def tmux(*args):
    return subprocess.check_output(
        ["tmux", "-u", "-S", socket, "-f", "/dev/null", *args],
        cwd=root, env=env, timeout=5, encoding="utf-8",
    )


def request(*args, who="reader"):
    return subprocess.check_output(
        [binary, *args], cwd=root, env=dict(env, BLUSH_AS=who),
        stdin=subprocess.DEVNULL, timeout=5,
    )


def resize(width):
    # tmux can reflow its pane before it updates the child's actual TTY.
    # Wait for both sides to agree before sending the next key.
    tty = tmux("display-message", "-p", "#{pane_tty}").strip()
    tmux("resize-window", "-x", str(width))
    fd = os.open(tty, os.O_RDONLY | os.O_NOCTTY)
    try:
        deadline = time.monotonic() + 5
        while termios.tcgetwinsize(fd)[1] != width:
            assert time.monotonic() < deadline, width
            time.sleep(.01)
    finally:
        os.close(fd)


def expect(draft="", at=None, width=16):
    # All fixture characters occupy one cell. capture-pane strips trailing
    # spaces, so check the cursor separately, including on an empty next row.
    def wrap(line):
        return [line[i:i + width].rstrip() for i in range(0, len(line), width)]

    prompt = "❯ "
    rows = [row for line in transcript for row in wrap(line)]
    offset = len(prompt) + (len(draft) if at is None else at)
    cursor = offset % width, len(rows) + offset // width
    rows.extend(wrap(prompt + draft))
    expect_screen(rows, cursor)


def expect_screen(rows, cursor):
    deadline = time.monotonic() + 5
    while True:
        # Include scrollback so a stale copy scrolling off the top still fails.
        pane = tmux("capture-pane", "-p", "-S", "-", ";", "display-message", "-p",
                    "#{cursor_x} #{cursor_y} #{history_size}")
        screen, coordinates = pane.rstrip("\n").rsplit("\n", 1)
        x, y, history = map(int, coordinates.split())
        position = x, y + history
        actual = screen.rstrip("\n").splitlines()
        # Keep the full editor scrollback in the comparison, independently
        # of how tmux reflows the two startup lines above the first prompt.
        if actual and actual[0].startswith("Blush native"):
            start = next((i for i, row in enumerate(actual) if row.startswith("❯")), len(actual))
            if "plaintext" in "".join(actual[:start]):
                actual = actual[start:]
                position = x, y + history - start
        if actual == rows and position == cursor:
            return
        if time.monotonic() >= deadline:
            raise AssertionError((rows, cursor, actual, position))
        time.sleep(.02)


def submit(command, stream, output, visible=None):
    tmux("send-keys", "Enter")
    transcript.extend(["❯ " + command, output.rstrip("\n") if visible is None else visible])
    expect()
    job = json.loads(request("--json", "jobs"))[0]
    assert request("output", str(job["id"]), stream) == output.encode()


def pane_command(shell):
    # A single command string makes tmux invoke its default shell with -c.
    tmux("set-option", "default-shell", shell)
    code = '[[ -t 0 && -t 1 ]] && printf "%s\\n" "${BASH_VERSION:+bash-tty}"; read -r reply'
    pane = tmux("new-window", "-d", "-P", "-F", "#{pane_id}", code).strip()
    deadline = time.monotonic() + 5
    while True:
        screen = tmux("capture-pane", "-t", pane, "-p").rstrip("\n")
        if "bash-tty" in screen:
            tmux("kill-pane", "-t", pane)
            return screen
        assert time.monotonic() < deadline, (shell, screen)
        time.sleep(.02)


# Keep the socket under Darwin's path limit even with a long TMPDIR.
# The directory name must still be too wide to show in the prompt.
with tempfile.TemporaryDirectory(prefix="blush wrapping ", dir="/tmp") as root:
    socket = str(Path(root) / "tmux")
    home = Path(root) / "user"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), BLUSH_HOME=str(home / "state"), BLUSH_AS="reader")
    for name in ("TMUX", "TMUX_PANE", "NO_COLOR", "BASH_ENV"):
        env.pop(name, None)
    transcript = []
    tmux("new-session", "-d", "-x", "16", "-y", "24", "env", binary, "--native")
    try:
        expect()
        assert pane_command(shutil.which("bash")) == pane_command(binary) == "bash-tty"
        start, tail = "echo abcdefghi", "jklmnopqrstuvwxyz01234"
        tmux("send-keys", "-l", start)
        expect(start)
        tmux("send-keys", "Left")
        expect(start, len(start) - 1)
        tmux("send-keys", "BSpace")
        expect("echo abcdefgi", len(start) - 2)
        tmux("send-keys", "h", "Right")
        expect(start)
        tmux("send-keys", "-l", tail)
        expect(start + tail)
        tmux("send-keys", "C-u", "echo a")
        expect("echo a")
        submit("echo a", "out", "a\n")

        # A new margin can land exactly under the cursor. The row
        # immediately above the draft must survive both resizes.
        tmux("send-keys", "-l", "0123456789abc")
        expect("0123456789abc")
        tmux("send-keys", "-N", "3", "BSpace")
        expect("0123456789")
        for width in (12, 16):
            resize(width)
            expect("0123456789", width=width)
        tmux("send-keys", "C-u")
        expect()

        # Resize away from the top edge, where cursor-up would be clamped.
        tmux("send-keys", "-l", start + tail)
        expect(start + tail)
        for width in (12, 16):
            resize(width)
            expect(start + tail, width=width)

        tmux("send-keys", "-N", str(len(tail)), "Left")
        expect(start + tail, len(start))

        for width in (12, 16):
            resize(width)
            expect(start + tail, len(start), width)

        # A wide glyph that no longer fits moves intact to the next row.
        tmux("send-keys", "C-a", "C-k", "012345678雪abcdefghij")
        expect_screen(transcript + ["❯ 012345678雪abc", "defghij"], (7, 3))
        resize(12)
        expect_screen(transcript + ["❯ 012345678", "雪abcdefghij"], (0, 4))
        tmux("send-keys", "C-u")
        expect(width=12)
        resize(16)

        tmux("send-keys", "-l", "echo b")
        submit("echo b", "out", "b\n")
        # The glyph starts its own row. tmux 3.8 reflows that row into
        # two on shrink, while 3.8a keeps it on one. Preserve the same b.
        tmux("send-keys", "-l", "0123456789012雪abcdefghij")
        expect_screen(transcript + ["❯ 0123456789012", "雪abcdefghij"], (12, len(transcript) + 1))
        resize(12)
        expect_screen(transcript + ["❯ 0123456789", "012雪abcdefg", "hij"], (3, len(transcript) + 2))
        tmux("send-keys", "C-u")
        expect(width=12)
        resize(16)

        # The cursor is immediately before a wide glyph that tmux
        # temporarily pushes to a new row while reflowing the old draft.
        tmux("send-keys", "-l", "雪" * 7)
        tmux("send-keys", "-N", "4", "Left")
        expect_screen(transcript + ["❯ " + "雪" * 7], (8, len(transcript)))
        resize(12)
        expect_screen(transcript + ["❯ " + "雪" * 5, "雪雪"], (8, len(transcript)))
        tmux("send-keys", "C-a", "C-k")
        expect(width=12)
        resize(16)

        tmux("send-keys", "-l", start + tail)
        tmux("send-keys", "-N", str(len(tail)), "Left")
        expect(start + tail, len(start))

        request("send", "reader", "hi", "null", who="a")
        transcript.append("• mail  @a  hi")
        expect(start + tail, len(start))
        tmux("send-keys", "X")
        command = start + "X" + tail
        expect(command, len(start) + 1)
        submit(command, "out", command.removeprefix("echo ") + "\n")

        tmux("send-keys", "Up")
        expect(command)
        tmux("send-keys", "C-a", "Right", "Right", "C-k")
        expect("ec")
        tmux("send-keys", "C-u")
        expect()

        error = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        command = f"sh -c 'echo {error} >&2'"
        tmux("send-keys", "-l", command)
        expect(command)
        submit(command, "err", error + "\n")

        tmux("send-keys", "Up")
        expect(command)
        tmux("send-keys", "C-c")
        transcript.append("❯ " + command + "^C")
        expect()

        # A previous command can disable terminal auto-wrap. The next pipe
        # must still wrap on screen and retain its unterminated output.
        command = r"printf 'off\033[?7l\n'"
        tmux("send-keys", "-l", command)
        submit(command, "out", "off\x1b[?7l\n", visible="off")
        payload = "abcdefghijklmnopqrstuvwxyz0123456"
        command = f"printf {payload} | cat"
        tmux("send-keys", "-l", command)
        expect(command)
        submit(command, "out", payload)
    finally:
        tmux("kill-server")

print("Wrapped prompt, edits, notices, resize and captured streams passed.")
