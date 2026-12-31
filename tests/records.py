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


def run(data, *args, error=None, line=None):
    result = subprocess.run([*command, *args], env=env, cwd=root, input=data,
                            capture_output=True, timeout=10)
    assert result.returncode == (1 if error else 0), (args, result.returncode, result.stderr[:200])
    if error:
        expected = {"error": error}
        if line is not None:
            expected["line"] = line
        assert json.loads(result.stderr) == expected, result.stderr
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

    for args in [("get",), ("count", "x"), ("each", "x"), ("where", "x"), ("bad",)]:
        assert not run(b"bad\n", *args, error="usage")
    assert not run(b"bad\n", "where", "x", "bad", error="invalid_json")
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
    assert not home.exists()

print("JSON Lines framing, record filters, bounded input and backpressure passed.")
