# MCP commands in Blush

[Issue #177](https://github.com/thehumanworks/blush/issues/177) gives an agent with
an ordinary shell the same tools as a person at the prompt. The user picks the
server names. Each name is an executable command. Server-reported names, tool
descriptions and result text are data. They never install commands or run code.
Use a development build after rc.8. Check `blush help mcp` or
[try the example server](#try-the-official-python-sdk) with no account or API key.

## Configure a server

Add a local program after `--`, or give the URL of a remote endpoint. Neither
command contacts the server. Both print a JSON receipt with the file they changed.

```sh
blush mcp add notes --transport stdio --env 'NOTES_DIR=${HOME}/Notes' -- /opt/notes/serve --format mcp
blush mcp add tracker --transport http https://tracker.example.org/mcp \
  --header 'Authorization: Bearer ${TRACKER_TOKEN}' --timeout-ms 15000
blush mcp servers
blush mcp rm notes
```

| Option | Applies to | Value |
| --- | --- | --- |
| `--transport` | Both | `stdio` or `http`. Optional, and must agree with the target |
| `--env` | stdio | `NAME=VALUE`, once per variable |
| `--cwd` | stdio | An absolute directory |
| `--header` | http | `NAME: VALUE`, once per header |
| `--timeout-ms` | Both | 1 to 300000 |
| `--protocol` | Both | `auto` or `legacy` |

Put options before `--`. Every later word belongs to the program. Single quotes
keep a `${NAME}` reference literal, so the secret stays out of the file, shell
history and process list. At the native prompt these commands are recorded jobs.

`add` refuses a name that exists, ignoring case. Run `rm` first to replace it.
It warns on stderr when a program or Blush command already has the name.
Edits take a lock beside the file, validate the whole document, then replace
it atomically with mode `0600`. Other definitions keep their values, but the
file is reformatted. A malformed file or a final symlink is left untouched.
If a tool such as Home Manager owns the file, change it there.

### Configuration file

You can also edit the file yourself. Put a UTF-8 JSON document at `$XDG_CONFIG_HOME/blush/mcp.json`, defaulting
to `$HOME/.config/blush/mcp.json`. Set `BLUSH_MCP_CONFIG` to an absolute
filename for a separate set of servers. Set it to an empty string to opt
out. Blush never searches the working directory or a checkout. Treat the
file like an executable startup file. Own it, keep it private and use a
trusted parent directory. Use a regular file you own, without group or world
write permission or a final symlink. Mode `0600` is recommended. A missing
default file means no servers.

```json
{
  "mcpServers": {
    "notes": {
      "command": "/opt/notes/serve",
      "args": ["--format", "mcp"],
      "env": {"NOTES_DIR": "${HOME}/Notes"}
    },
    "tracker": {
      "type": "http",
      "url": "https://tracker.example.org/mcp",
      "headers": {"Authorization": "Bearer ${TRACKER_TOKEN}"},
      "timeoutMs": 15000
    }
  }
}
```

- Use an ASCII letter followed by letters, digits, dots, hyphens or
  underscores, up to 64 characters. Keep names distinct ignoring ASCII
  case. Avoid shell builtins and existing programs. The names `b`, `blush`,
  `bash` and `mcp` are reserved.
- Give one `command` (stdio) or one `url` (Streamable HTTP). The optional
  `type` must agree. A command is an absolute executable or a name on the
  host PATH. Only absolute PATH entries participate in lookup. An `env.PATH`
  override applies to the child. Arguments are separate literal strings. A local server starts
  in the caller's directory unless you supply an absolute `cwd`. It gets
  basic home, path, temporary directory and locale settings, plus `env`.
- In `env` and `headers`, `${NAME}` takes a value from the invoking
  environment. Expansion is single pass and happens only for the selected
  server. A missing variable fails before launch. Use environment references
  for credentials. Blush owns framing, routing and session headers.
- Use HTTPS for remote servers. Plain HTTP is for loopback development.
  HTTP uses the host's `curl` executable, proxy environment and normal certificate checks.
  Redirects and automatic retries are disabled. Stdio needs no HTTP client.
  For an authenticated endpoint, provide headers. Blush does not start an
  OAuth flow, store tokens or refresh them.
- `timeoutMs` bounds the whole operation, including negotiation and all
  pages. The default is 30,000 ms, with a range of 1 to 300,000.
  `protocol` defaults to `auto`. Set it to `legacy` to start with the
  handshake when an old server cannot tolerate a probe.
- The document is limited to 256 KiB and 128 servers. Reject duplicate keys,
  unknown options, conflicting transports, NULs in OS strings and invalid
  headers. Malformed configuration fails explicit MCP commands. It must
  never turn an ordinary command into an MCP call.

## Discover and call

The native prompt finds new names at the next line. A Bash session or agent
that is already running keeps its PATH, so use `blush NAME` there or start a
new session. No activation command, daemon, per-agent connector or
login-shell change is necessary.

```sh
blush help mcp
blush --json describe mcp
blush mcp servers
blush mcp tools notes
blush mcp schema notes search
blush mcp call notes search '{"query":"release","limit":3}'
```

A server name also works straight after `blush`, from any shell. Blush commands
such as `jobs` keep their meaning. Use `blush mcp call` for a server with one
of those names. At the native prompt omit the `blush` prefix.

```sh
blush notes tools
blush notes search --query release --limit 3
```

Inside Blush, the server names work from the native prompt, Bash, scripts,
tasks and arbitrary programs started by `blush join dev -- PROGRAM`.
A program can find a server with the usual PATH lookup and execute it with
an argument vector.

```sh
notes --help
notes tools
notes schema search
notes search --help
notes search --query release --limit 3
printf '%s\n' '{"query":"release"}' | notes search -
notes call search '{"query":"release"}'
```

| Operation | Network or child process | Standard output |
| --- | --- | --- |
| `help mcp`, `describe mcp`, `NAME --help` | None | Local command contract |
| `mcp add NAME ...`, `mcp rm NAME` | None | JSON object with `status`, `name`, `transport` and `config` |
| `mcp servers` or `mcp` | None | JSON object with a `servers` array of `name` and `transport` |
| `mcp tools NAME` or `NAME tools` | One server | JSON object with `server`, `protocolVersion` and the complete `tools` array |
| `mcp schema NAME TOOL`, `NAME schema TOOL` or `NAME TOOL --help` | One server | A tool definition including `inputSchema`, optional `outputSchema` and extensions |
| `mcp call NAME TOOL`, `NAME call TOOL` or `NAME TOOL` | One server | The entire MCP call result as JSON |

Use `call` when a tool name overlaps a subcommand. Operations accept
`--json` immediately after `mcp` or the alias. JSON is the default.
Calls accept one of the following inputs.

1. Omit arguments for `{}`.
2. Pass one JSON object as one literal argument, or `-` to read a bounded
   object from a pipe or file. Blush rejects a terminal or the source of a
   native `script -` as argument input. Under another interpreter that
   reads commands from stdin, such as `bash -s`, supply a separate pipe or
   redirect the file explicitly.
3. Pass pairs of `--property VALUE`. A schema string takes its literal
   value. For other types use JSON values, including arrays and objects.
   Use the object form for complex schemas, unusual keys or ambiguous
   types. Reject repeated options. Never evaluate shell text.

Use `blush mcp ...` directly for an unrecorded request. In a native
pipeline, `mcp` and server commands are ordinary stages. Job receipts,
arguments, captures and history can contain plaintext. Use a private
launch for sensitive work. No automatic credentials enter saved command
arguments. Servers see the values you pass them and may return them.
Review the server and the intended effect before calling a tool.

## Execution contract

1. Resolve the user configuration locally. Expose aliases in a private
   directory **after** the caller's existing PATH entries. Never modify
   the caller's startup files. Keep existing programs and builtins in
   control of conflicting names. Use `blush mcp call NAME TOOL ...` or
   `"$BLUSH" mcp call NAME TOOL ...` to name a configured server explicitly.
   No configured servers means no new PATH entries, startup hooks or cache.
   A program that replaces its environment or enters an isolated guest
   needs its own configuration. Blush uses `$XDG_CACHE_HOME/blush-mcp-v1`
   (by default `~/.cache/blush-mcp-v1`) for the links and a Bash hook to
   restore PATH after login. An existing `BASH_ENV` takes precedence.
   Agents with read-only access can reuse the inherited command directory
   when the binary, configuration path, server names and directory identity
   still match. They need read access to the config and permission to run
   the chosen program or contact the endpoint.
   If the cache is unavailable or a program resets PATH, use the explicit
   form. The config file is read afresh for each command.
2. Validate the operation and JSON input before contacting the chosen
   server. One CLI invocation owns one connection to one server. An HTTP
   connection here means a logical exchange of requests to the same URL.
   Do not cache schemas across invocations, users or credentials.
3. Negotiate the [current MCP revision](https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning),
   `2026-07-28`. Start with [server/discover](https://modelcontextprotocol.io/specification/2026-07-28/server/discover).
   Carry version, client information and empty client capabilities in
   `params._meta`. Require compatible versions and the tools capability.
   Modern requests are stateless.
4. For [handshake servers](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle),
   fall back **only while probing**. Offer `2025-11-25` in `initialize`,
   check the negotiated version, then send `notifications/initialized`.
   Never treat a modern protocol error, authentication failure, rate
   limit or failed tool request as permission to switch protocols. The client
   accepts handshake revisions `2025-11-25`, `2025-06-18`, `2025-03-26`
   and, over stdio only, `2024-11-05`. Legacy HTTP+SSE with a separate
   POST endpoint is outside this interface.
5. Follow [tools/list](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
   cursors until absent, including an empty string. Bound pages (128),
   total tools (4,096) and catalog bytes (8 MiB). Reject cycles, duplicate
   names, malformed frames, wrong IDs and broken pages. Publish no partial
   catalog. Preserve schemas, unknown extensions, exact numbers and JSON
   types. Do not resolve external schema references. Validate arguments
   as objects and leave complete JSON Schema validation to the server.
6. For a call, require the exact tool in the discovered list. Send at most
   one `tools/call`. Preserve all result fields, including text, images,
   arbitrary structured JSON, `isError` and further input requests. Advertise
   no interactive client capabilities. Never answer a request for user
   input, invoke another tool, follow a link or replay a call automatically.
7. Close the transport on every path. A lost reply after sending the call
   means the effect is uncertain. Inspect the destination before retrying.
   A new invocation is a new request. Use a keyed Blush task if you need
   a durable local receipt.

### Transport requirements

[Stdio](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio)
uses one UTF-8 JSON-RPC message per line with no embedded line breaks.
Keep child stderr separate. Ignore notifications while waiting for the
matching reply. On timeout try to cancel outstanding work, close stdin,
give the server a bounded chance to exit, then stop and reap it. A local
group leader watches the client even after a launcher hands its pipes to
a child. Programs that leave their process group can escape that cleanup.

[Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
uses one POST per message and accepts JSON or SSE. Parse a stream
incrementally until the matching response, including split lines, comments,
priming events, notifications and multiline data. Close the stream on
completion or cancellation. Set `MCP-Protocol-Version`, `Mcp-Method` and,
on modern calls, `Mcp-Name`. Project `x-mcp-header` annotations reachable
through object properties into `Mcp-Param-*` headers. Reject invalid
annotations per tool. Listing tools reports a warning on stderr with the
number excluded. Use the specified Base64 envelope for unsafe or
ambiguous values. On a legacy session carry its ID only to the original
endpoint. On interruption, try to cancel a pending legacy request before
a bounded best-effort DELETE on exit. Keep secrets out
of subprocess argv, server listings and transport diagnostics.

The message limit is 8 MiB and the argument limit is 1 MiB. Success exits
0. A tool result with `isError: true` exits 1 and still goes to stdout.
A result needing further input exits 3 with the result on stdout.
Usage, configuration, RPC or transport failures produce a diagnostic on
stderr and a nonzero exit. No automatic retry follows any of these exits.

## Try the official Python SDK

From a checkout with `./blush` already built, install the example server in
a disposable environment. The SDK is only for this test. It starts local
servers and exercises stdio, HTTP JSON and HTTP event streams, with both
modern discovery and the older handshake.

```sh
demo=$(mktemp -d)
python3 -m venv "$demo/env"
"$demo/env/bin/python" -m pip install 'mcp==2.4.1'
"$demo/env/bin/python" -I tests/mcp_sdk.py ./blush
```

To try the same server by hand, point just one shell at a temporary config.

```sh
"$demo/env/bin/python" - "$demo/mcp.json" <<'PY'
import json, pathlib, sys
server = {"command": sys.executable,
          "args": ["-I", str(pathlib.Path("tests/mcp_sdk.py").resolve()), "--serve", "stdio"]}
pathlib.Path(sys.argv[1]).write_text(json.dumps({"mcpServers": {"sample": server}}))
PY
chmod 600 "$demo/mcp.json"
BLUSH_MCP_CONFIG="$demo/mcp.json" ./blush -c '
  sample tools &&
  sample echo --help &&
  sample echo --message "hello world" --count 2
'
```

The final result includes `"structuredContent":{"message":"hello world","count":2}`.
The shell starts a fresh server process for each of those three commands.
For an offline check with no SDK, run `python3 tests/mcp_commands.py ./blush`,
`python3 tests/mcp_stdio.py ./blush` and `python3 tests/mcp_http.py ./blush`.

## Verification obligations

| Invariant | Evidence required |
| --- | --- |
| A name resolves to one interpreter and one server | Existing Bash comparisons, PATH shadowing, aliases through independent agents, joins, private and durable pipelines |
| Discovery cannot submit a call | Count starts and JSON-RPC methods for every discovery operation, including completions and a paginated list |
| An invocation cannot submit a second call | Explore the production transition rules exhaustively with an unsafe retry mutation. Count real requests after disconnect, timeout and tool failure |
| A result belongs to its request | Reject mismatched IDs, ambiguous envelopes, truncated or oversized frames and malformed cursors |
| No credentials appear in local discovery | Sentinel values in local environment and headers, stderr and subprocess argv inspection |
| A new agent can use the interface | Give an agent only shell access and a task. Verify its discovery path, exact inputs and outputs against a server log |
| Both published host targets can run it | Offline fixtures on Linux and Apple Silicon plus separate interoperability checks against a real SDK |

### Fresh agent check

During development, six fresh agents used only a joined shell and its
built-in help to find one shipment. Each pair used a local stdio server
and a loopback HTTP server built with the Python SDK. The first pair used
the explicit `blush mcp call` form. The second pair used server names and
typed flags. The last pair repeated that task in read-only Linux user
namespaces with the literal docket `F-119 | spare`.

All six inspected the schema first, returned the correct storage bay and
matched a separately generated receipt. Each server recorded exactly one
lookup with the expected string, integer and Boolean. These checks exercise
discovery and argument handling. They do not measure third-party service
latency or availability.
