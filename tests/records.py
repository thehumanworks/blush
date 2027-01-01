"""Raw JSON Lines filters must run without state and respect the next reader."""
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time

command = [str(Path(sys.argv[1]).resolve()), "records"]


def run(data, *args, error=None, line=None, guidance=()):
    result = subprocess.run([*command, *args], env=env, cwd=root, input=data,
                            capture_output=True, timeout=10)
    assert result.returncode == (1 if error else 0), (args, result.returncode, result.stderr[:200])
    if error:
        expected = {"error": error}
        if line is not None:
            expected["line"] = line
        issue = json.loads(result.stderr)
        if guidance:
            hint = issue.get("hint")
            assert hint and "secret" not in hint and all(word in hint.lower() for word in guidance), issue
            expected.update(command="records", hint=hint)
        assert len(result.stderr.splitlines()) == 1 and issue == expected, result.stderr
    else:
        assert not result.stderr, result.stderr
    return result.stdout


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    home = root / "state"
    env = dict(os.environ, BLUSH_HOME=str(home))
    assert run(b"") == b""
    assert run(b"", "count") == b"0\n"
    assert run(b' \t[ 1, true ]\r\nnull\n-2.30e+4') == b"[1,true]\nnull\n-2.30e+4\n"
    assert run(b'{"x":"a\\nb\\"c\\\\d"}\n', "get", "x") == b'"a\\nb\\"c\\\\d"\n'
    assert run(b'[{"ok":1},{"ok":2}]\n[]') == b'[{"ok":1},{"ok":2}]\n[]\n'
    assert run(b'[{"ok":1},{"ok":2}]\n[]', "each") == b'{"ok":1}\n{"ok":2}\n'
    assert run(b'{}\n{"x":0}\n{"x":"0"}', "where", "x", "0") == b'{"x":0}\n'

    for args, guidance in [
        (("get",), ("records get", "missing", "field")),
        (("count", "secret"), ("records count", "extra")),
        (("each", "secret"), ("records each", "extra")),
        (("where", "secret"), ("records where", "missing", "json")),
        (("secret",), ("records", "operation")),
    ]:
        assert not run(b"bad\n", *args, error="usage", guidance=guidance)
    assert not run(b"bad\n", "where", "x", "secret", error="invalid_json",
                   guidance=("records where", "json", "quot"))
    assert run(b'{"x":"secret"}\n', "where", "x", '"secret"') == b'{"x":"secret"}\n'
    for invalid in [b"\n", b" \r\n", b"1 2", b'"unfinished', b"{} trailing", b"1,\n"]:
        assert run(b"42\n" + invalid, error="invalid_json", line=2) == b"42\n"
    assert not run(b"0\n1\nbad\n", "count", error="invalid_json", line=3)
    assert not run(b'{}\n"\xff"\n', "where", "x", "1", error="invalid_utf8", line=2)
    for bad in [br'"\ud800"', br'"\uDfff"', br'"\ud800x\udc00"', br'{"\uD800":1,"\uD801":2}']:
        assert not run(bad, error="invalid_json", line=1)
    pair = br'["\uD800\udC00","\udbFf\uDFFF","\\udc00","\ud7ff","\ue000"]'
    assert json.loads(run(pair)) == json.loads(pair)
    for missing in [b"{}", b"null", b'{"a":{"x":1}}']:
        assert run(b'{"x":null}\n' + missing, "get", "x", error="missing_field", line=2) == b"null\n"
    assert run(b"[1,2]\n{}\n", "each", error="expected_array", line=2) == b"1\n2\n"

    nested = b"[" * 32 + b"0" + b"]" * 32
    assert run(nested) == nested + b"\n"
    assert not run(b"[" + nested + b"]", error="invalid_json", line=1)
    full = b'"' + b"x" * ((1 << 20) - 2) + b'"'
    assert run(full + b"\n" + full, "count") == b"2\n"
    assert run(b"true\n " + full, error="record_too_large", line=2) == b"true\n"

    # A Git record can span two NUL fields. Only count complete changes.
    git = "git-status"
    one = b"?? first\0"
    assert run(b"", git) == b""
    assert run(one, git) == b'{"status":"??","path":"first","original_path":null}\n'
    for malformed in (b"\0", b"?? \0", b"??xfile\0", b"## main\0", b"XY file\0",
                      b"   space\0", b"\xff? bad\0", b"C  dest\0\0", b"RM \0src\0", b"RR to\0?? file\0"):
        assert not run(malformed, git, error="invalid_git_status", line=1)
    prefix = one + b"RM after\0?? before\0"
    for partial in (b"?? file", b" M file\n", b"R  to\0", b" C path\0from"):
        assert run(prefix + partial, git, error="incomplete_git_status", line=3) == run(prefix, git)
    limit = 1 << 20
    for large in (b"?? " + b"a" * limit + b"\0", b"R  to\0" + b"x" * limit,
                  b"?? " + b"\n" * (limit // 2) + b"\0"):
        assert not run(large, git, error="record_too_large", line=1)
    # Encoded output at the exact limit can itself feed a records stage.
    wide = b"x" * (limit - len(run(one, git)) + len(b"first") + 1)
    encoded = run(b" M " + wide + b"\0", git)
    assert len(encoded) == limit + 1 and run(encoded, "count") == b"1\n"
    assert not run(b" M " + wide + b"x\0", git, error="record_too_large", line=1)

    # Path values are ordered, may repeat and use exactly one NUL each.
    assert run(b"", "paths0") == b""
    assert run(b'"a\\nb"\n{"base64":"//4="}\n"a\\nb"', "paths0") == b"a\nb\0\xff\xfe\0a\nb\0"
    for bad in (b'""', br'"a\u0000b"', b'null', b'1', b'["x"]', b'{}', b'{"base64":null}',
                b'{"base64":"YQ==","x":1}', br'{"base64":"YQ==","b\u0061se64":"Yg=="}',
                b'{"base64":""}', b'{"base64":"YQA="}', b'{"base64":"YQ"}', b'{"base64":"YR=="}',
                b'{"base64":"_w=="}', b'{"base64":" /w=="}'):
        assert not run(b'"first"\n' + bad, "paths0", error="invalid_path", line=2)
    for bad, error in ((b'"open', "invalid_json"), (br'"\uD800"', "invalid_json"),
                       (b'"\xff"', "invalid_utf8"), (b' ' + full, "record_too_large")):
        assert not run(b'"first"\n' + bad, "paths0", error=error, line=2)
    block = b'"' + b'x' * (limit // 2 - 1) + b'"\n'
    assert run(block * 2, "paths0") == (block[1:-2] + b"\0") * 2
    assert not run(block + b'"x' + block[1:], "paths0", error="paths_too_large", line=2)

    with subprocess.Popen([*command, git], cwd=root, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            child.stdin.write(one + b"R  to\xe9")
            child.stdin.flush()
            assert select.select([child.stdout], [], [], 5)[0]
            assert os.read(child.stdout.fileno(), 128) == run(one, git)
            child.stdin.write(b"\x9b\xaa\0from")
            child.stdin.flush()
            assert not select.select([child.stdout], [], [], .05)[0]
            out, err = child.communicate(b"\0", timeout=5)
        finally:
            child.kill()
        assert child.returncode == 0 and not err
        assert json.loads(out) == dict(status="R ", path="to雪", original_path="from")

    # A complete row must arrive before EOF, even if the next UTF-8 scalar
    # is split across reads.
    with subprocess.Popen([*command, "get", "x"], cwd=root, env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        child.stdin.write(b'{"x":2}\n{"x":"\xe9')
        child.stdin.flush()
        assert select.select([child.stdout], [], [], 5)[0]
        assert os.read(child.stdout.fileno(), 32) == b"2\n"
        out, err = child.communicate(b'\x9b\xaa"}', timeout=5)
        assert child.returncode == 0 and not err and out == '"雪"\n'.encode(), (out, err)

    # The shared file offset reveals read-ahead while the consumer stalls.
    # Then either drain all the rows or close the pipe as head would.
    data = (b'{"stages":[{"code":1}],"log":"' + b"x" * 2014 + b'"}\n') * 4096
    with tempfile.TemporaryFile(dir=root) as source:
        source.write(data)
        for extra, close_early in [([], False), ([], True), (["match", "/stages/0/code", "1"], True)]:
            source.seek(0)
            with subprocess.Popen([*command, *extra], cwd=root, env=env, stdin=source,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                assert select.select([child.stdout], [], [], 5)[0]
                time.sleep(0.03)
                assert 0 < source.tell() < len(data)
                if close_early:
                    child.stdout.close()
                    assert child.wait(timeout=5) == 0 and not child.stderr.read()
                    assert source.tell() < len(data)
                else:
                    out, err = child.communicate(timeout=10)
                    assert child.returncode == 0 and not err and out == data
        source.seek(0)
        source.truncate()
        source.write((b"?? " + b"x" * 2044 + b"\0") * 4096)
        source.seek(0)
        with subprocess.Popen([*command, git], cwd=root, env=env, stdin=source,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            assert select.select([child.stdout], [], [], 5)[0]
            child.stdout.close()
            assert child.wait(timeout=5) == 0 and not child.stderr.read()
            assert 0 < source.tell() < 8 << 20
    assert not home.exists()

print("JSON Lines framing, record filters, bounded input and backpressure passed.")
