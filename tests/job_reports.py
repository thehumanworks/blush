"""Follow a failed build from a JSON receipt to a reviewer's mailbox and back."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from results import validator

binary = str(Path(sys.argv[1]).resolve(strict=True))


def run(*args, who="builder", code=0):
    proc = subprocess.run([binary, "--json", *map(str, args)], cwd=root,
                          env=dict(os.environ, BLUSH_HOME=str(root / "state"), BLUSH_AS=who),
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert proc.returncode == code and not proc.stderr, (args, proc)
    return json.loads(proc.stdout)


def check(report, *programs, source=None, redirected=False):
    validate(report)
    assert "secret" not in json.dumps(report)
    assert report["source"] == source and report["stdout_redirected"] is redirected
    assert [(s["stage"], s["program"]) for s in report["pipeline"]] == list(enumerate(programs, 1))
    assert len(report["outcome"]["stages"]) == len(programs)
    for stream in ("out", "err"):
        assert report[stream]["ref"] == f"%{report['id']}.{stream}"
        assert report[stream]["state"] == "eof"


def data(page):
    return base64.b64decode(page["base64"], validate=True)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    link = run("describe", "inspect")["result"]
    validate = validator(run(*link["describe"]))
    for args in [("%4.err", "extra"), ("%4.err | touch ran",), ("%4.log",), ("%task.err",),
                 ("--id", "fresh", "%4"), ("--timeout-ms", "10", "%4.err"), ("--private", "%4")]:
        p = subprocess.run([binary, "--json", *args], cwd=root,
                           env=dict(os.environ, BLUSH_HOME=str(root / "state")),
                           capture_output=True, timeout=5)
        assert p.returncode == 1 and not p.stdout and json.loads(p.stderr)["error"] in {
            "reference_usage", "job_options_only", "private_job_only"
        }
    assert not (root / "ran").exists()
    assert not (root / "state").exists()
    rows = ['{"severity":1,"message":"trace-secret"}', '{"severity":2,"message":"invalid return type"}']
    build = ("--id", "compile", "--native", "-c", r"printf '%s\n' $1 $2 | "
             "sh -c 'echo x >> starts; cat >&2; echo output-secret; exit 17' arg-secret | cat", *rows)
    failed = run(*build, code=17)
    check(failed, "printf", "sh", "cat")
    assert [s["value"] for s in failed["outcome"]["stages"]] == [0, 17, 0]
    stage = failed["failure_stage"]
    assert stage == 2 and "failure_stage" in run("describe", "inspect")["summary"]
    assert data(run("stderr", failed["id"], stage)).decode().splitlines() == rows
    retry = run(*build, code=17)
    assert retry["duplicate"] and retry["id"] == failed["id"]
    assert retry["failure_stage"] == stage
    check(retry, "printf", "sh", "cat")

    errors = failed["err"]["ref"]
    selected = run("--native", "-c", f"{errors} | records where severity 2 | records get message")
    check(selected, "records", "records", source=errors)
    sent = run("--native", "-c", f"{selected['out']['ref']} | @lin 'Review this error'")

    # Start with only the recipient's pending mail. Follow the saved input
    # back to the original job without guessing a job number or rerunning it.
    pending, = run("home", who="lin")["pending"]
    assert pending == sent["id"]
    mail = run("read", pending, who="lin")
    assert mail["pending"] and mail["message"]["sender"] == "builder"
    body = mail["message"]["body"]
    assert body == dict(job=selected["id"], stream="out", note="Review this error")
    review = run("inspect", body["job"], who="lin")
    check(review, "records", "records", source=errors)
    assert json.loads(data(run("--native", "-c", review[body["stream"]]["ref"], who="lin"))) == "invalid return type"
    original = run("--native", "-c", review["source"], who="lin")
    assert original["id"] == failed["id"] and original["stream"] == "err"
    waited = run("wait", original["id"], who="lin", code=17)
    assert waited["failure_stage"] == stage
    check(waited, "printf", "sh", "cat")
    jobs = run("jobs")
    assert len(jobs) == 2 and all("pipeline" not in job for job in jobs)
    assert (root / "starts").read_text() == "x\n"

    missing = run("--native", "-c", "true | ./missing-tool arg-secret | cat", code=127)
    check(missing, "true", "./missing-tool", "cat")
    assert missing["outcome"]["stages"][1]["kind"] == "launch_error"
    assert missing["outcome"]["stages"][2]["kind"] == "not_started"
    assert missing["failure_stage"] == 2
    silent = validate(run("run", "--", "true"))
    assert silent["outcome"]["stderr_bytes"] == 0 and not data(run("--native", "-c", silent["err"]["ref"]))
    diagnostic = data(validate(run("--native", "-c", missing["err"]["ref"]), "window"))
    assert data(run("output", "--wait", 3000, missing["id"], "err")) == diagnostic
    assert b"stage 2: ./missing-tool:" in diagnostic and b"arg-secret" not in diagnostic
    same_code = validate(run("run", "--", "sh", "-c", "exit 127", code=127))
    assert same_code["outcome"]["reason"] == "finished" and missing["outcome"]["reason"] == "launch_error"
    # Keep the failed job's exact ref even after an unrelated exit 127
    # and a completely empty diagnostic. No source parsing or new job.
    before = run("home", "--cursor")
    address = "%" + str(missing["id"])
    assert run(address) == missing and run("--rows", address) == run("--rows", "inspect", address)
    assert data(run(missing["err"]["ref"])) == diagnostic
    assert not data(run(same_code["err"]["ref"]))
    assert run("home", "--cursor") == before
    wake = validate(run("await", 0, f"job:{missing['id']}:err:0"), "wake")
    assert data(wake["output"]) == diagnostic and wake["code"] == 127
    assert validate(run("await", 0, "mail:absent", code=124), "wake")["state"] == "timeout"

    stopped = run("--native", "-c", "printf hi | sh -c 'cat; kill -TERM $$' | cat", code=143)
    check(stopped, "printf", "sh", "cat")
    assert stopped["outcome"]["stages"][1] == {"kind": "signal", "value": 15}
    assert stopped["failure_stage"] == 2
    multiple = run("--rows", "--native", "-c", "false | sh -c 'exit 23' | true", code=23)
    assert multiple["failure_stage"] == 2
    assert run("--native", "-c", "yes | head -c 1")["failure_stage"] is None
    assert run("--timeout-ms", "80", "--native", "-c", "sleep 5", code=124)["failure_stage"] is None
    long_name = "雪" * 40
    detail = run("run", "--", long_name, "arg-secret", code=127)
    check(detail, "雪" * 32 + "…")

    literal = run("run", "--", "printf", "payload-secret")
    check(literal, "printf")
    source = literal["out"]["ref"]
    saved = run("--native", "-c", f"{source} | cat > path-secret")
    check(saved, "cat", source=source, redirected=True)
    assert data(run("--native", "-c", saved["out"]["ref"])) == b""
    assert (root / "path-secret").read_bytes() == b"payload-secret"
    # Redirection reflects the plan, not a claim that the OS created the file.
    failed_open = run("--native", "-c", "cat < missing-input > no-output", code=1)
    assert failed_open["stdout_redirected"] and not (root / "no-output").exists()
    assert failed_open["failure_stage"] is None
    private = run("--private", "run", "--", "false", code=1)
    validate(private, "outcome")
    assert "out" not in private and "failure_stage" not in private

print("Job reports, stage diagnostics, saved input, cross-process review and retry passed.")
