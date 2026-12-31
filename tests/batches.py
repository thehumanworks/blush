"""Lose the batch driver, rejoin twice, and account for every real shell launch."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile

from results import validator

binary = Path(sys.argv[1]).resolve(strict=True)
worker = r'''
exec 3<"gate.$1"
printf '%s\0' "$@" >> "$1.args"
printf '%s' "$1" > events
read -r go <&3
printf '%s' "$2" > events
exit "$3"
'''


def item(key, code=0):
    args = [key, key.upper(), str(code), "", "--", "$(touch injected) | *", "two words\n雪"]
    return dict(key=key, argv=["sh", "-c", worker, "sh", *args])


def start(*args, stdin=subprocess.DEVNULL, cwd=None, who="builder"):
    p = stack.enter_context(subprocess.Popen(
        [binary, "--json", *map(str, args)], cwd=cwd or root, env=dict(env, BLUSH_AS=who),
        stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    stack.callback(p.kill)
    return p


def finish(p, code=0, error=None, data=None):
    out, err = p.communicate(data, timeout=12)
    assert p.returncode == (1 if error else code), (p.args, p.returncode, out, err)
    if error:
        assert not out and json.loads(err)["error"] == error, (p.args, out, err)
        return
    assert not err, (p.args, err)
    return json.loads(out)


def call(*args, plan=None, code=0, error=None, **options):
    if plan is None:
        return finish(start(*args, **options), code, error)
    data = json.dumps(plan, sort_keys=True, indent=2).encode()
    return finish(start(*args, "-", stdin=subprocess.PIPE, **options), code, error, data)


def fifo(name):
    path = root / name
    os.mkfifo(path)
    fd = os.open(path, os.O_RDWR)
    stack.callback(os.close, fd)
    stack.callback(path.unlink)
    return fd


def expect(keys):
    # Each worker writes one byte on entry and the uppercase byte on exit.
    seen = []
    for _ in keys:
        assert select.select([events], [], [], 8)[0], (keys, seen)
        seen.append(os.read(events, 1).decode())
    assert sorted(seen) == sorted(keys), (keys, seen)


def check_window(report, keys, count):
    assert [row["key"] for row in report["items"]] == list(keys), report
    assert report["admitted"] == count, report
    for row in report["items"][count:]:
        assert row["id"] is row["phase"] is row["code"] is None, row
    return [row["id"] for row in report["items"][:count]]


with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
    root = Path(directory)
    env = dict(os.environ, HOME=directory, BLUSH_HOME=str(root / "state"))
    validate = validator(call("describe", "result"))
    valid = dict(key="first", argv=["touch", "ran"])
    for invalid, error in [
        (dict(key="last", argv=["true", 1]), "invalid_batch"),
        (dict(key="last", argv=[]), "invalid_command"),
        (dict(key="last", argv=["true", "a\0b"]), "nul_argument"),
        (dict(valid, key="bad/key"), "invalid_label"),
        (dict(valid, key="last", extra=True), "invalid_batch"),
        (valid, "duplicate_batch_item"),
    ]:
        call("batch", "check", plan=[valid, invalid], error=error)
    call("batch", "check", plan=[], error="batch_size")
    call("batch", "check", plan=[dict(valid, key=f"k{i}") for i in range(129)], error="batch_size")
    for width in [0, 5]:
        call("batch", "check", "--jobs", width, plan=[valid], error="batch_limit")
    assert not list(root.iterdir())
    (root / "--cancel").write_text(json.dumps([valid]))
    call("batch", "check", "--jobs", 1, "--cancel", error="batch_usage")
    (root / "verify").write_text(json.dumps([valid]))
    call("batch", "--cancel", "verify", error="batch_usage")
    oversized = json.dumps([valid]).ljust(262146).encode()
    (root / "large").write_bytes(oversized)
    call("batch", "check", "large", error="batch_too_large")
    finish(start("batch", "check", "-", stdin=subprocess.PIPE), data=oversized, error="batch_too_large")
    assert not (root / "ran").exists() and not (root / "state").exists()

    events = fifo("events")
    gates = {k: fifo("gate." + k) for k in "abcdefgh"}
    plan = [item(k, 17 if k == "d" else 0) for k in "abcdef"]
    source = root / "original plan.json"
    source.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    run = ("batch", "check", "--jobs", 2)
    lost = start(*run, source)
    expect("ab")
    lost.kill()
    assert lost.wait(timeout=5) == -signal.SIGKILL
    live = call("batch", "check")
    ids = check_window(live, "abcdef", 2)
    assert [row["phase"] for row in live["items"][:2]] == ["Running", "Running"]
    for key, job in zip("ab", ids):
        os.write(gates[key], b"go\n")
        expect(key.upper())
        assert call("wait", job)["phase"] == "Done"
    paused = call("batch", "check")
    assert paused["state"] == "paused" and check_window(paused, "abcdef", 2) == ids

    # Even a change in the unadmitted tail must reject the entire retry.
    call(*run, plan=plan[:-1] + [item("f", 3)], error="batch_conflict")
    call("batch", "check", "--jobs", 3, plan=plan, error="batch_conflict")
    call("--timeout-ms", 5000, *run, plan=plan, error="batch_conflict")
    other_dir = root / "elsewhere"
    other_dir.mkdir()
    call(*run, plan=plan, cwd=other_dir, error="batch_conflict")
    call("batch", "check", "--cancel", who="peer", error="batch_not_found")
    assert call("batch", "check") == paused and len(call("jobs")) == 2

    retries = [start(*run, source) for _ in range(2)]
    expect("cd")
    active = call("batch", "check")
    assert active["state"] == "active"
    assert check_window(active, "abcdef", 4)[:2] == ids
    # Leave c running. Each release should free exactly one slot, even
    # after a nonzero exit, and both drivers must share that same limit.
    for key, replacement in [("d", "e"), ("e", "f")]:
        os.write(gates[key], b"go\n")
        expect(key.upper())
        expect(replacement)
    for key in "cf":
        os.write(gates[key], b"go\n")
        expect(key.upper())
    final, other = [finish(p, code=1) for p in retries]
    validate(final, "batch")
    assert final == other == call("batch", "check") == call(*run, plan=plan, code=1)
    assert (final["name"], final["owner"], final["limit"], final["state"]) == ("check", "builder", 2, "failed")
    all_ids = check_window(final, "abcdef", len(plan))
    assert all_ids[:2] == ids and len(set(all_ids)) == len(plan) == len(call("jobs"))
    for entry, row in zip(plan, final["items"]):
        args = entry["argv"][4:]
        assert (root / f"{row['key']}.args").read_bytes() == b"".join(arg.encode() + b"\0" for arg in args)
        job = call("inspect", row["id"])
        assert job["phase"] == row["phase"] == "Done"
        assert job["outcome"]["code"] == row["code"] == int(args[2])
    assert not (root / "injected").exists()
    call("inspect", "--id", "a", error="request_not_found")
    good = call("batch", "other", plan=[dict(key="a", argv=["true"])])
    assert good["state"] == "succeeded" and good["limit"] == 4
    assert good["items"][0]["id"] not in all_ids

    # The pathname matches but a different checkout now occupies it.
    single = [dict(key="one", argv=["touch", "built"])]
    call("batch", "move", plan=single, cwd=other_dir, who="other")
    other_dir.rename(root / "previous")
    other_dir.mkdir()
    call("batch", "move", plan=single, cwd=other_dir, who="other", error="batch_conflict")
    assert not (other_dir / "built").exists()

    source.write_text(json.dumps([item("g"), item("h")]))
    stop = ("batch", "stop", "--jobs", 1, source)
    driver = start(*stop)
    expect("g")
    stopped = call("batch", "stop", "--cancel")
    assert stopped["state"] == "stopped"
    job, = check_window(stopped, "gh", 1)
    assert call("wait", job, code=130)["phase"] == "Cancelled"
    assert finish(driver, code=130)["state"] == "stopped"
    saved = call("batch", "stop")
    assert saved == call(*stop, code=130) == call("batch", "stop", "--cancel")
    assert check_window(saved, "gh", 1) == [job] and saved["items"][0]["phase"] == "Cancelled"
    assert not (root / "h.args").exists() and not select.select([events], [], [], 0)[0]

print("Batch preflight, bounded concurrent resume, literal arguments, receipts and cancellation passed.")
