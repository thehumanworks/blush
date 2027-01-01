# Blush handover

Start with a [diagnostic handoff](#start-a-fresh-session) you can run
from one shell. Then try [a check from an agent tool](../README.md#run-a-check-from-an-agent-tool).
Some runners stop background work as soon as a command returns. The
[roadmap](../ROADMAP.md#priorities) lists the next proposals and their
acceptance checks.

## Which build to use

- **Development** · [MCP commands](mcp.md) need a build after rc.8.
  Check `blush help mcp` and `blush mcp servers` before starting an agent.
  The [interoperability check](mcp.md#try-the-official-python-sdk) includes
  both transports and needs no external service.
- **Prerelease** · [rc.8](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.8)
  targets x86-64 Linux and Apple Silicon. [Download or build the tag](install.md).
  Ordinary `-c` calls now use Bash. Change native lines to `--native -c`
  before upgrading. The [release record](release.md#prerelease-010-rc8)
  explains how to test both modes. The [live playbooks](../playbooks/)
  use real agents and are opt-in.
- **Earlier development** · [13 live playbooks with 17 agents](https://github.com/thehumanworks/blush/issues/20#issuecomment-8273133001)
  passed at [`1ab40de`](https://github.com/thehumanworks/blush/commit/1ab40de0bf465803a774845478117fe0fc7ed55a).
  That build added a [scope check](../README.md#check-a-saved-scope-before-acting),
  [command-specific diagnostics](../README.md#correct-a-rejected-command),
  [guest tasks that keep the receipt on the host](cells.md#keep-the-receipt-on-the-host)
  and guidance in `help tools` for [keeping a terminal across calls](../README.md#keep-a-terminal-across-tool-calls).
  Test a [live upgrade from rc.7](https://github.com/thehumanworks/blush/issues/152#issuecomment-8270837025)
  with the [release checks](#verify-and-deliver).
- **Older release** · [rc.1](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1)
  was Linux only. It predates the [directory fixes](release.md#directory-fixes).
  Use the reviewed source for scripts that write files.

## Start a fresh session

Read [open issues](https://github.com/thehumanworks/blush/issues) and
check `git status --short --branch` and `git log -1 --oneline`. From a
checkout where you can write `./blush`, [build for your platform](../README.md#take-it-for-a-spin).
On x86-64 Linux with Nix flakes, run
`nix develop -c ./scripts/with-source blood --frozen build -o "$PWD/blush"`.
On Apple Silicon with macOS 15+ and Xcode Command Line Tools, run
`./scripts/build-macos`.

From the repository root, run this in an ordinary shell with Python 3.
Each call starts a new client. Two labels share one private home.
The subshell prints its temporary directory and leaves it for inspection.

```sh
(
  set -eu
  BLUSH="$PWD/blush"
  work=$(mktemp -d)
  CDPATH= cd -P "$work"
  printf '%s\n' "$PWD"
  export BLUSH_HOME="$PWD/state" BLUSH_AS=build
  "$BLUSH" --version

  printf '%s\n' '{"price":}' > item.json
  "$BLUSH" --json --id before run -- python3 -m json.tool item.json </dev/null || test "$?" -eq 1
  printf '%s\n' '{"price":9}' > item.json
  "$BLUSH" --json --id after run -- python3 -m json.tool item.json </dev/null

  "$BLUSH" --json inspect --id before
  "$BLUSH" task before err > before.err
  cat before.err
  "$BLUSH" send-stderr @review failure.1 task:before failure
  BLUSH_AS=review "$BLUSH" read failure.1 stderr | cmp - before.err
  BLUSH_AS=review "$BLUSH" reply failure.1 seen.1 '{"line":1,"column":10}'
  "$BLUSH" read seen.1
  "$BLUSH" ack seen.1
)
```

Check the receipts for a finished program with exit 1 for `before` and
0 for `after`. The lookup succeeds for either job. The reviewer receives the
original “Expecting value” error. A silent `cmp` confirms the exact bytes.
The reply acknowledges the request. To try separate checkouts, follow
[the two-terminal cell drill](cells.md#try-two-terminals). On `main`,
`help mail` shows how to [link the task to the diagnostic](../README.md#name-the-task-that-produced-the-diagnostic).
Run `./scripts/playbooks handoff --binary ./blush --feedback` for
an opt-in test with two live Codex clients.

## Test recovery with a fresh agent

Read the [repair](../playbooks/repair.md) and [recovery](../playbooks/trace.md)
assignments. The [runner](../scripts/playbooks) checks for just two
executions, the right job and status, and the exact original diagnostic.
A third execution would invalidate the handoff. Use
`./scripts/playbooks list` offline. Running
`./scripts/playbooks repair --binary ./blush --feedback` starts real
Codex clients and consumes model usage. Check the
[requirements and trust boundary](../playbooks/README.md) first.

For an offline regression test, [tests/release.py](../tests/release.py)
disconnects a terminal before a compiler failure and verifies the
handoff, keyed retry and repair. On Linux run
`nix develop -c python3 tests/release.py ./blush`.

## Rules worth preserving

- Trace [admission](../jobs.blood) through [the launch boundary](architecture.md#the-launch-boundary).
  Validate before effects. Only the worker that commits `Queued → Running`
  may launch. Keep process and terminal waits outside the store lock.
  The [Blood lifecycle model](../lifecycle_tests.blood) checks that a
  lost receipt cannot authorize a second launch. Investigate external
  effects before acting on `Unknown`.
- The [mailbox model](../mailbox_model_tests.blood) checks that only
  one reply wins. Two readers can still act before either replies.
  Labels route mail in a trusted home. Arguments, captures and mail
  are plaintext. Keep secrets out of fixtures.
- The [first-use crash tests](../bootstrap_tests.blood) and
  [measurements](benchmarks.md#first-use-recovery) explain why Blush
  syncs the home's parents before opening a fresh store. Find the
  relevant Blood code and host test in the [architecture map](architecture.md#where-changes-belong).

## Verify and deliver

Use full Git history for upgrades. On Linux run `nix develop -c ./scripts/check`
and `nix develop -c ./scripts/check-upgrade`. The Ubuntu job adds
`--portable` to exercise the glibc archive. On macOS with Python 3.11+
run `./scripts/build-macos --with-upgrade --check`. Run `git diff --check`
and check [both native jobs](https://github.com/thehumanworks/blush/actions/workflows/check.yml)
for the exact revision. For discovery changes, compare
`./blush --json describe | python3 -m json.tool --indent 2` with
[the site catalog](../site/catalog.json).

Record the invariant, failure case, results and remaining limits in
[the issue](https://github.com/thehumanworks/blush/issues). Get an
independent review. Pin one verified revision. Wait for explicit owner
approval before running a manual release workflow, tagging or publishing.
Follow the candidate record in
[#51](https://github.com/thehumanworks/blush/issues/51).
