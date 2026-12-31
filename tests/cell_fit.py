"""Exercise Git composition independently of checkout contents and current HEAD."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)


def run(*args, cwd=None, code=0):
    r = subprocess.run(args, env=env, cwd=cwd or root, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=30)
    assert r.returncode == code, (args, r.returncode, r.stderr[:400])
    return r


def git(cwd, *args):
    return run("git", "-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
               *args, cwd=cwd).stdout.strip()


def cell(*args, error=None):
    r = run(binary, "--json", "cell", *args, code=1 if error else 0)
    if error:
        assert not r.stdout and json.loads(r.stderr)["error"] == error, r
        return json.loads(r.stderr)
    assert not r.stderr, r
    return json.loads(r.stdout)


def fingerprint(cwd):
    # Do not refresh the index when inspecting another agent's files.
    return (git(cwd, "for-each-ref"), git(cwd, "rev-parse", "HEAD"),
            (cwd / ".git/index").read_bytes(), git(cwd, "diff", "--binary", "HEAD"))


with tempfile.TemporaryDirectory(prefix="fit two ") as directory:
    root = Path(directory).resolve()
    project, state = root / "source", root / "state"
    env = dict(PATH=os.environ["PATH"], HOME=str(root), BLUSH_HOME=str(state),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_OPTIONAL_LOCKS="0")
    project.mkdir()
    git(project, "init", "-q", "--template=")
    # Both edits overlap in diff context. Neither exceeds the limit by itself.
    config = project / "limits"
    (project / "unchanged").write_bytes(b"rule\n")
    (project / "test").write_bytes(b'read a; read separator; read b; read max; echo "$((a+b))/$max"; test "$((a+b))" -le "$max"\n')
    config.write_bytes(b"1\n#\n1\n3\n")
    git(project, "add", ".")
    git(project, "commit", "-qm", "base")
    base = git(project, "rev-parse", "HEAD").decode()
    names = ["parser", "compiler", "assets"]
    originals = {n: json.loads(run(binary, "cell", "new", n, cwd=project).stdout) for n in names}
    inputs = {n: Path(c["work"]) for n, c in originals.items()}
    (inputs["parser"] / "limits").write_bytes(b"2\n#\n1\n3\n")
    (inputs["compiler"] / "limits").write_bytes(b"1\n#\n2\n3\n")
    (inputs["parser"] / "private").write_text("local only")
    git(inputs["parser"], "update-index", "--assume-unchanged", "limits")
    assets = inputs["assets"]
    raw = bytes(range(256)) * 2
    (assets / "data\nfile").write_bytes(raw)
    (assets / ".gitattributes").write_text("unchanged text eol=crlf\n")
    git(assets, "add", ".")
    for n in names:
        expected = b"2/3\n" if n == "assets" else b"3/3\n"
        assert run(binary, "cell", "enter", n, "--", "sh", "-c", "sh test < limits").stdout == expected

    git(project, "commit", "--allow-empty", "-qm", "moved")
    run(binary, "cell", "new", "later", cwd=project)
    mismatch = cell("fit", "trial", "parser", "later", error="cell_incompatible")
    assert mismatch["input"] == "later" and mismatch["expected_base"] == base
    assert mismatch["actual_base"] == git(project, "rev-parse", "HEAD").decode()
    cell("fit", "trial", "parser", "missing", error="cell_not_found")
    cell("fit", "trial", "parser", "@parser", error="cell_duplicate")
    # No source checkout and no prevailing repository are needed.
    project.rename(root / "moved")
    before = {n: fingerprint(d) for n, d in inputs.items()}
    fitted = cell("fit", "trial", *names)
    work, fit = Path(fitted["work"]), fitted["fit"]
    assert fit["tree"] == git(work, "write-tree").decode()
    assert git(work, "rev-parse", "HEAD").decode() == base
    assert [entry["name"] for entry in fit["inputs"]] == names
    assert not (work / "private").exists() and (work / "data\nfile").read_bytes() == raw
    assert (work / "unchanged").read_bytes() == b"rule\r\n"
    assert (work / "limits").read_bytes() == b"2\n#\n2\n3\n"
    assert run(binary, "cell", "enter", "trial", "--", "sh", "-c",
               "sh test < limits", code=1).stdout == b"4/3\n"
    git(work, "prune", "--expire=now")
    assert git(work, "rev-parse", "refs/blush/fit/result").decode() == fit["tree"]
    for ordinal, entry in enumerate(fit["inputs"], 1):
        name, tree = entry["name"], entry["tree"]
        assert entry["instance"] == originals[name]["instance"]
        assert git(work, "rev-parse", f"refs/blush/fit/inputs/{ordinal}").decode() == tree
        assert git(work, "show", f"{tree}:limits") == (inputs[name] / "limits").read_bytes().strip()
    assert {n: fingerprint(d) for n, d in inputs.items()} == before
    cell("fit", "trial", *names, error="cell_exists")

    (assets / "limits").write_bytes(b"9\n#\n1\n3\n")
    conflict = cell("fit", "next", *names, error="cell_conflict")
    assert conflict["input"] == "assets" and conflict["paths"] == ["limits"]
    assert cell("list")["staging"] == 0
    cell("show", "next", error="cell_not_found")
    assert cell("show", "trial")["cell"]["fit"] == fit

    # Two publishers race for one destination. No import can partially
    # overwrite the other.
    (assets / "limits").write_bytes(b"1\n#\n1\n3\n")
    with ThreadPoolExecutor(max_workers=2) as pool:
        def publish(_):
            return subprocess.run([binary, "cell", "fit", "next", *names], env=env, cwd=root,
                                  capture_output=True, timeout=25)
        results = list(pool.map(publish, range(2)))
    assert sorted(p.returncode for p in results) == [0, 1], results
    assert json.loads(next(p.stderr for p in results if p.returncode))["error"] == "cell_exists"
    assert cell("show", "next")["cell"]["fit"] == fit

    # Even identical blobs must not mask a filename collision on APFS.
    for name, path in (("parser", "Guide"), ("compiler", "guide")):
        (inputs[name] / path).write_bytes(b"same")
        git(inputs[name], "add", path)
    if (inputs["parser"] / "guide").exists():
        cell("fit", "manual", "parser", "compiler", error="cell_checkout_failed")
        cell("show", "manual", error="cell_not_found")
    else:
        manual = Path(cell("fit", "manual", "parser", "compiler")["work"])
        assert (manual / "Guide").read_bytes() == (manual / "guide").read_bytes() == b"same"
    assert cell("list")["staging"] == 0

print("Shared-base composition, binary additions, semantic failures and conflict cleanup passed.")
