"""Save one check in an existing Bash, then recover it without a function."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve(strict=True)
bridge = Path(__file__).resolve().parents[1] / "scripts" / "blush.bash"


def run(*args, code=0, **variables):
    result = subprocess.run(args, env=dict(env, **variables), cwd=root, input=b"", start_new_session=True,
                            capture_output=True, timeout=15)
    assert result.returncode == code, result
    return result


def query(*args):
    return json.loads(run(blush, "--json", *args).stdout)


with tempfile.TemporaryDirectory() as directory:
    root = Path(directory).resolve()
    store = root / "private"
    store.mkdir(mode=0o700)
    blush = root / "blush $test"
    shutil.copy(binary, blush)
    key = "check." + secrets.token_hex(6)
    env = dict(PATH=os.environ["PATH"], HOME=str(root), TERM="xterm", BRIDGE=str(bridge),
               PROBE=str(bridge.with_name("blush-probe.sh")),
               BLUSH=str(blush), BLUSH_HOME=str(store), BLUSH_AS="builder", KEY=key)
    startup = r"""
alias kept='printf alias'
kept_function() { printf function; }
PS1='custom> '
PROMPT_COMMAND=': custom'
HISTFILE=$HOME/custom-history
history -s 'previous command'
bind '"\C-x\C-u": "kept"'
complete -W 'one two' kept
"""
    (root / ".bashrc").write_text(startup)
    (root / ".bash_profile").write_text("printf profile\n")
    assert run("bash", "-c", "type -t b", code=1).stdout == b""
    run("bash", "-ic", r"""
set -eu
export -n BLUSH
snapshot() {
    declare -p PS1 PROMPT_COMMAND HISTFILE PATH
    alias kept
    declare -f kept_function
    complete -p kept
    bind -s
    history
    jobs -p
}
sleep 30 &
pid=$!
trap 'kill "$pid" 2>/dev/null || :' EXIT
snapshot >before
[[ $PS1 == 'custom> ' && $(type -t kept_function) == function ]]
source "$BRIDGE"
source "$BRIDGE"
sh -c 'test "$BLUSH" = "$1"' child "$BLUSH"
snapshot >after
[[ $(type -t b) == function ]]
complete -p b
COMP_WORDS=(b --json ta)
COMP_CWORD=2
__blush_task_complete
[[ ${COMPREPLY[0]} == task ]]
ordinary=(one 'two words')
[[ ${ordinary[1]} == 'two words' ]]
kill -0 "$pid"
b >bare
"$BLUSH" home >direct
b -c 'a=("$@"); printf "%s\0" "$0" "${a[@]}"' name '' 'two words' '$(touch ran)' >args
"$BLUSH" -lc 'printf "%s" "$1"' name 'two words' >login
b --private --native -c 'printf ok | cat' >native
""")
    assert (root / "before").read_bytes() == (root / "after").read_bytes()
    assert (root / "bare").read_bytes() == (root / "direct").read_bytes()
    assert (root / "args").read_bytes() == b"name\0\0two words\0$(touch ran)\0"
    assert (root / "login").read_bytes() == b"profiletwo words"
    assert (root / "native").read_bytes() == b"ok" and not (root / "ran").exists()
    assert query("jobs", "--history")["jobs"] == []

    # Lose the launch response, including the job number. Keep only the key and scope.
    scope = query("home", "--scope")["scope"]
    run("bash", "-euc", r"""
source "$PROBE" >unloaded
source "$BRIDGE"
source "$PROBE" >loaded
b --json task "$KEY" --wait -- bash -c '
    printf "%s" "$1" >>effect
    printf "out\000%s\n\n" "$1"
    printf "err\377\000" >&2
    exit 23
' check "$KEY" >/dev/null
""", code=23)
    assert (root / "unloaded").read_text() == f"caller=bash binding=missing\n{scope}\n"
    assert (root / "loaded").read_text() == f"caller=bash binding=function\n{scope}\n"
    run("bash", "-euc", r"""
source "$BRIDGE"
COMP_WORDS=(b task check.)
COMP_CWORD=2
__blush_task_complete
[[ ${COMPREPLY[0]} == "$KEY" ]]
""")
    history = query("jobs", "--history")
    job, = history["jobs"]
    assert not history["more"] and job["owner"] == "builder" and job["code"] == 23
    cursor = query("home", "--cursor")

    # Filtering joined functions can expose a different executable with the same name.
    other = root / "b"
    other.write_text("#!/bin/sh\ntouch wrong-b\n")
    other.chmod(0o755)
    env["PATH"] = str(root) + os.pathsep + env["PATH"]
    for shell in ("bash", "sh"):
        run(blush, "join", "builder", "--", "env", "-u", "BASH_FUNC_b%%", shell, "-ec", r"""
test "$(command -v b)" = "$HOME/b"
. "$PROBE" >filtered
"$BLUSH" home --expect "$1"
"$BLUSH" --json inspect --id "$KEY" >receipt
"$BLUSH" task "$KEY" out >out
"$BLUSH" task "$KEY" err >err
""", "agent", scope)
        caller, selected = (root / "filtered").read_text().splitlines()
        assert selected == scope and caller.split()[-1] in ("binding=file", "binding=present")
        assert str(root) not in caller
        receipt = json.loads((root / "receipt").read_bytes())
        assert receipt["id"] == job["id"] and receipt["phase"] == "Done"
        assert receipt["outcome"]["reason"] == "finished" and receipt["outcome"]["code"] == 23
        assert (root / "out").read_bytes() == b"out\0" + key.encode() + b"\n\n"
        assert (root / "err").read_bytes() == b"err\xff\0"
    assert query("jobs", "--history") == history and query("home", "--cursor") == cursor
    assert (root / "effect").read_text() == key and not (root / "wrong-b").exists()

    for setup in ("", "alias b='printf kept'", "b() { printf kept; }",
                  "complete -W kept b", "__blush_task_complete() { :; }"):
        result = run("bash", "-euc", setup + r"""
bindings() {
    alias b 2>/dev/null || :
    type -t b || :
    declare -f b __blush_task_complete || :
    complete -p b 2>/dev/null || :
}
bindings >before
if source "$BRIDGE"; then exit 2; fi
bindings >after
"$BLUSH" --version
""", PATH=env["PATH"] if not setup else os.environ["PATH"])
        assert b'"$BLUSH"' in result.stderr and (root / "before").read_bytes() == (root / "after").read_bytes()
    for invalid in ("", "relative", str(root), str(root / "missing")):
        run("bash", "-uc", 'source "$BRIDGE"', BLUSH=invalid, code=1)
    assert (root / ".bashrc").read_text() == startup
    assert (root / ".bash_profile").read_text() == "printf profile\n"

print("Existing Bash state, collisions and filtered recovery of one failed check passed.")
