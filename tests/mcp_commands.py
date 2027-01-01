"""Exercise MCP configuration and command lookup from independent processes."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time


def serve():
    # This file doubles as the selected command. Record even an unused launch.
    log, server, *words = sys.argv[2:]
    with open(log, "a") as out:
        print(json.dumps(dict(server=server, words=words, cwd=os.getcwd(),
                              home=os.getenv("HOME"), value=os.getenv("VALUE"),
                              leaked=[k for k in ("SOURCE", "UNRELATED") if k in os.environ])), file=out)
    for line in sys.stdin:
        request = json.loads(line)
        method = request["method"]
        if method == "server/discover":
            result = dict(supportedVersions=["2026-07-28"], capabilities=dict(tools={}))
        elif method == "tools/list":
            schema = dict(type="object", properties=dict(text=dict(type="string")))
            result = dict(tools=[dict(name="echo", inputSchema=schema)])
        else:
            assert method == "tools/call" and request["params"]["name"] == "echo"
            result = dict(content=[dict(type="text", text=server)],
                          structuredContent=request["params"]["arguments"])
        print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=result)), flush=True)


if sys.argv[1] == "--serve":
    serve()
    sys.exit()

binary = Path(sys.argv[1]).resolve(strict=True)
alias = "blushNotes_7.test"
secret = "private-sentinel"
words = ["", "two words", "*", "${HOME}", "$(touch wrong)", "; touch wrong", "雪\n'\""]


def run(*args, program=binary, data="", fail=False, **changes):
    p = subprocess.run([program, *args], env={**env, **changes}, cwd=work,
                       input=data, text=True, capture_output=True, timeout=10)
    assert secret not in p.stdout + p.stderr, p
    if fail:
        assert p.returncode > 0 and p.stderr and not p.stdout, p
    else:
        assert p.returncode == 0, p
    return p.stdout


def configure(servers, path=None):
    path = path or config
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(mcpServers=servers)))
    path.chmod(0o600)


def stdio(name):
    return dict(command=sys.executable, args=["-I", str(Path(__file__).resolve()),
                "--serve", str(log), name, *words], env=dict(VALUE="prefix:${SOURCE}"))


def listed(*args, **changes):
    return json.loads(run("mcp", *args, **changes))["servers"]


def check(output, server=alias, starts=1, **arguments):
    result = dict(content=[dict(type="text", text=server)], structuredContent=arguments)
    assert json.loads(output) == result, output
    # Each invocation must choose exactly one server and preserve its entire argv.
    launch = dict(server=server, words=words, cwd=str(server_cwd if server == alias else work),
                  home=str(root), value="prefix:" + env["SOURCE"], leaked=[])
    launches = [json.loads(line) for line in log.read_text().splitlines()]
    assert launches == [launch] * starts, launches
    log.unlink()


with tempfile.TemporaryDirectory(prefix="blush mcp ") as directory:
    root = Path(directory).resolve()
    work, server_cwd, host = root / "client", root / "server cwd", root / "bin"
    for folder in (work, server_cwd, host):
        folder.mkdir()
    config, cache, log = root / "chosen.json", root / "cache", root / "starts"
    env = dict(HOME=str(root), PATH=f"{host}:{os.environ['PATH']}", BLUSH_AS="ada",
               BLUSH_HOME=str(root / "state"), XDG_CACHE_HOME=str(cache),
               SOURCE=secret + "${UNRELATED}", UNRELATED="do not inherit")
    curl = f"echo attempted >> {shlex.quote(str(root / 'http'))}\nexit 1"
    for name, body in [("blushHost", "echo ordinary"), ("curl", curl)]:
        executable = host / name
        executable.write_text("#!/bin/sh\n" + body + "\n")
        executable.chmod(0o700)

    # A checkout cannot opt the user in. Neither an absent nor an explicitly
    # disabled configuration should have an observable effect on Bash startup.
    configure({"checkout": stdio("checkout")}, work / "mcp.json")
    configure({"checkout": stdio("checkout")}, work / ".blush" / "mcp.json")
    startup = 'printf "%s/%s" "$PATH" "${BASH_ENV-unset}"'
    assert run("-c", startup) == env["PATH"] + "/unset"
    assert listed() == []
    configure({})
    assert run("-c", startup, BLUSH_MCP_CONFIG=str(config)) == env["PATH"] + "/unset"
    config.unlink()
    configure({"defaultName": stdio("defaultName")}, root / ".config" / "blush" / "mcp.json")
    assert listed("servers", BLUSH_MCP_CONFIG="") == []
    assert run("-c", startup, BLUSH_MCP_CONFIG="") == env["PATH"] + "/unset"
    assert not cache.exists()
    assert listed() == [dict(name="defaultName", transport="stdio")]
    env["XDG_CONFIG_HOME"] = str(root / "xdg")
    configure({"xdgName": stdio("xdgName")}, root / "xdg" / "blush" / "mcp.json")
    assert listed() == [dict(name="xdgName", transport="stdio")]
    run("mcp", "servers", BLUSH_MCP_CONFIG="mcp.json", fail=True)
    env["BLUSH_MCP_CONFIG"] = str(config)
    run("mcp", "servers", fail=True)

    # Malformed files fail as a whole, even if the first server is valid.
    good = stdio(alias)
    for name in ["", "-bad", "5bad", "a/b", "a b", "a$", "é", "A" * 65,
                 "b", "blush", "bash", "mcp", alias.upper()]:
        configure({alias: good, name: good})
        run("mcp", "servers", fail=True)
    for bad in [{}, dict(command="./relative"), dict(command="bad\0name"),
                dict(args=[1]), dict(env={"X": 3}), dict(cwd="relative"),
                dict(timeoutMs=0), dict(timeoutMs=300001), dict(unknown=True),
                dict(type="http"), dict(url="https://example.invalid/")]:
        configure({alias: good, "invalid": {**good, **bad} if bad else {}})
        run("mcp", "servers", fail=True)
    configure({f"test{i}": {"command": "test"} for i in range(129)})
    run("mcp", "servers", fail=True)
    for content in ['{"mcpServers":{},"mcpServers":{}}', '{"mcpServers":{}}' + " " * 262144, "{"]:
        config.write_text(content)
        run("mcp", "servers", fail=True)
    assert run("-c", "blushHost") == "ordinary\n"
    configure({alias: good})
    config.chmod(0o666)
    run("mcp", "servers", fail=True)
    config.chmod(0o600)
    link = root / "link.json"
    link.symlink_to(config)
    run("mcp", "servers", BLUSH_MCP_CONFIG=str(link), fail=True)

    servers = {alias: dict(good, cwd=str(server_cwd)),
               "blushHost": dict(stdio("blushHost"), command="python3",
                                 env=dict(VALUE="prefix:${SOURCE}", PATH="/nonexistent")),
               "printf": stdio("printf"), "missing": dict(good, env=dict(X="${ABSENT}")),
               "cloud": dict(url="http://127.0.0.1:1/mcp", headers={"Authorization": secret})}
    configure(servers)
    listing = listed("servers")
    assert sorted(listing, key=lambda s: s["name"]) == [
        dict(name=k, transport="http" if k == "cloud" else "stdio") for k in sorted(servers)]
    assert "mcp" in run("help", "mcp")
    assert json.loads(run("--json", "describe", "mcp"))["name"] == "mcp"
    json.loads(run("--json", "complete", "mcp "))
    assert "tools" in run("-c", f"{alias} --help")
    run("mcp", "tools", "missing", fail=True)
    run("mcp", "call", alias, "echo", "[]", fail=True)
    run(alias, "echo", fail=True)

    # Check both directions of dispatch. A renamed Blush is still Blush.
    # An alias that loses its configuration cannot become a Blush launcher.
    renamed = root / alias
    renamed.symlink_to(binary)
    assert run("--version", program=renamed) == run("--version")
    run("-c", f"BLUSH_MCP_CONFIG='' {alias} run -- touch wrong", fail=True)
    run("-c", f'{alias} -c \'touch "$1"\' driver wrong', fail=True)
    assert run("-c", "blushHost && printf builtin") == "ordinary\nbuiltin"
    assert run("--private", "--native", "-c", "blushHost") == "ordinary\n"
    assert not log.exists() and not (root / "http").exists()
    for name in ("blushHost", "printf"):
        check(run("mcp", "call", name, "echo"), name)

    # The alias must be an executable on PATH, including for non-shell agents.
    agent = """
import json, os, shutil, subprocess, sys
name, original = sys.argv[1:]
path = os.environ["PATH"]
assert path.startswith(original + ":") and path.count(":") == original.count(":") + 1, path
directory = path.split(":")[-1]
assert not os.stat(directory).st_mode & 0o077
assert shutil.which(name) == os.path.join(directory, name)
nested = subprocess.check_output([os.environ["BLUSH"], "-c", 'printf %s "$PATH"'], text=True)
assert nested == path, (path, nested)
disabled = subprocess.check_output([os.environ["BLUSH"], "-c", 'printf "%s/%s" "$PATH" "${BASH_ENV-unset}"'],
                                   env=dict(os.environ, BLUSH_MCP_CONFIG=""), text=True)
assert disabled == original + "/unset", disabled
def request(*args):
    return json.loads(subprocess.check_output([name, *args]))
tool = request("tools")["tools"][0]
assert request("schema", tool["name"]) == tool
assert tool["inputSchema"]["properties"]["text"]["type"] == "string"
print(json.dumps(request(tool["name"], "--text", "$(touch wrong)")))
"""
    output = run("join", "dev", "--", sys.executable, "-I", "-c", agent, alias, env["PATH"])
    check(output, starts=3, text="$(touch wrong)")

    # A Linux agent may inherit the validated directory through a read-only
    # mount, with root-owned ancestors now reported under an unmapped uid.
    # Some hosts disable unprivileged user namespaces.
    bwrap = shutil.which("bwrap") if sys.platform == "linux" else None
    if bwrap:
        box = [bwrap, "--unshare-user", "--die-with-parent", "--ro-bind", "/", "/",
               "--dev", "/dev", "--proc", "/proc", "--"]
        probe = subprocess.run([*box, sys.executable, "-I", "-S", "-c", "pass"],
                               env=env, capture_output=True, timeout=5)
        if probe.returncode == 0:
            for args in [(alias, "--help"), (binary, "-c", f"{alias} --help")]:
                assert "tools" in run("join", "dev", "--", *box, *args)
            print("Read-only agent namespace inherited MCP commands.")

    check(run("-c", f"{alias} echo --text bash"), text="bash")
    profile = root / ".bash_profile"
    profile.write_text('export PATH="$HOME/bin"\nexport XDG_CACHE_HOME="$HOME/other"\nexport PROFILE=login\n')
    check(run("-lc", f'{alias} echo --text "$PROFILE"'), text="login")
    hook = root / "custom.sh"
    hook.write_text("export CUSTOM=custom\n")
    check(run("-c", f'{alias} echo --text "$CUSTOM"', BASH_ENV=str(hook)), text="custom")
    check(run("--private", "script", "-", data=f"{alias} echo --text script | cat\n"), text="script")
    check(run("--native", "-c", f"mcp call {alias} echo | cat"))
    for bridge in ("b ", "blush ", ""):
        check(run("--private", "--native", "-c", f"""printf '{{"text":"pipe"}}' | {bridge}mcp call {alias} echo -"""),
              text="pipe")
    run("task", "saved", "--wait", "--", alias, "echo", "--text", "job")
    run("task", "saved", "--wait", "--", alias, "echo", "--text", "job")
    check(run("task", "saved", "out"), text="job")
    # A bad command anywhere in a native script must fail before the first
    # local effect. A stdin script cannot feed subsequent lines as arguments.
    for tail in ("mcp tools", f"mcp schema {alias}", f"mcp tools {alias} extra",
                 f"mcp call {alias} echo '[]'", f"mcp call {alias} echo -"):
        run("--private", "script", "-", data=f"touch wrong\n{tail}\n", fail=True)
    assert not log.exists()
    assert not (root / "http").exists() and not list(root.rglob("wrong"))


# A package runner and the server it spawned both ignore EOF. Neither
# may outlive a supervisor deadline or a timeout inside the MCP client.
with tempfile.TemporaryDirectory(prefix="blush mcp deadline ") as directory:
    root = Path(directory).resolve()
    config = root / "slow.json"
    env = dict(HOME=str(root), PATH=os.environ["PATH"], BLUSH_MCP_CONFIG=str(config),
               BLUSH_HOME=str(root / "state"))
    delayed = """import pathlib, subprocess, sys, time
assert sys.stdin.readline()
subprocess.Popen([sys.executable, '-I', '-S', '-c', '''
import pathlib, time
pathlib.Path("started").touch()
time.sleep(1.6)
pathlib.Path("late_child").touch()
'''])
if len(sys.argv) > 1:
    sys.exit(0)
time.sleep(1.6)
pathlib.Path('late').touch()
"""
    wrapper = dict(command=sys.executable, args=["-I", "-S", "-c", delayed])
    configure({"slow": wrapper, "limited": dict(wrapper, timeoutMs=950),
               "delegated": dict(wrapper, args=[*wrapper["args"], "exit-early"])})
    commands = [(124, ["--timeout-ms", "950", "task", "stop", "--wait", "--", "slow", "tools"]),
                (124, ["--timeout-ms", "950", "--private", "--native", "-c", "slow tools"]),
                (124, ["--timeout-ms", "950", "--private", "--native", "-c", "delegated tools"]),
                (1, ["-c", "limited tools"]),
                (1, ["task", "limited", "--wait", "--", "limited", "tools"])]
    for i, (expected, command) in enumerate(commands):
        place = root / str(i)
        place.mkdir()
        child = subprocess.run([binary, *command], cwd=place, env=env, capture_output=True, timeout=8)
        assert child.returncode == expected and (place / "started").exists(), child
    # A package runner can hand its streams to the server, then exit.
    # Kill the client while that descendant is the only process replying.
    with subprocess.Popen([binary, "mcp", "tools", "delegated"], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            until = time.monotonic() + 3
            while not (root / "started").exists():
                assert time.monotonic() < until and proc.poll() is None
                time.sleep(0.01)
            time.sleep(0.1)
        finally:
            proc.kill()
            proc.wait(timeout=3)
    time.sleep(1.65)
    assert not list(root.rglob("late*")), "A child outlived a timed-out MCP stage."

print("MCP configuration, local discovery, shell and independent agent execution passed.")
