# Blush

Blush is a shell for a terminal where people and coding agents work side by side.
The name combines **Bl**ood and **sh**ell.

[Read the design sketch](VISION.md) to see how a failed command from yesterday
might become the input to a conversation today.

![Prompt concept showing a handoff between two terminals](docs/terminal.svg)

## What works today

A [Blood](https://github.com/anomalyco/blood) executable gives independent local
processes named mailboxes. A recipient can be offline. A new process can come
back under the same name, read a message, and reply. This is the first shell
primitive. There is no interactive shell, background supervisor or model runtime
in the executable.

### Build and try it

On x86-64 Linux with Nix and flakes enabled, run these commands from this directory.
The shell supplies Clang and Blood 0.0.28. Blood is pre-alpha, so the package
and development environment pin the same release.

```sh
nix develop -c blood build -o ./blush
export BLUSH_HOME="$(mktemp -d)"
BLUSH_AS=tomas ./blush send lin build-41 '{"failed":["cancel_after_flush"]}'
BLUSH_AS=lin ./blush home
BLUSH_AS=lin ./blush read build-41
BLUSH_AS=lin ./blush reply build-41 fix-42 '{"patch":"fix.diff","tests":50}'
BLUSH_AS=tomas ./blush inbox
BLUSH_AS=tomas ./blush ack fix-42
```

Each command is a separate process. To use different terminals, point both at
the same absolute `BLUSH_HOME` or leave it unset in both. The default is
`$XDG_STATE_HOME/blush` or `$HOME/.local/state/blush`. Use a trusted local
directory private to your OS account. Names in `BLUSH_AS` are routing labels.
Anyone with access to the directory can assume any label. Payloads remain on disk
in plaintext and command arguments may be visible to other processes. Keep secrets out.

### Delivery semantics

- `home` shows up to 16 pending IDs, oldest first. `inbox` includes their bodies.
  When `more` is true, handle some messages and read again. Neither command consumes mail.
- `read ID` returns the original envelope and its pending status to either participant,
  even after acknowledgement. The prototype retains messages indefinitely.
- `reply ORIGINAL_ID NEW_ID JSON` posts a reply and acknowledges the original in
  one stable [Blood KV](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/kv)
  write batch. Only the first reply wins. Use `ack ID` to finish without replying.
- Choose a unique ID for each new message in a home. A lost response or
  `commit_unknown` can be reconciled by retrying with the same ID and content.
  A repeated request returns `duplicate: true`. Changing the participants, reply
  target or body conflicts. JSON member order and numeric spelling matter.
  These rules cover delivery. They cannot prevent two readers from separately
  acting on the same message before replying.
- Names and IDs use 1–96 ASCII letters, digits, dots, underscores or hyphens.
  The JSON argument is limited to 16 KiB and 32 levels of nesting. Successful
  mailbox commands print JSON on stdout. Terminals get syntax highlighting.
  Pipes, `NO_COLOR=1`, `TERM=dumb` and `./blush --json inbox` give plain JSON.
  Errors print JSON on stderr and exit nonzero.

### Test

```sh
nix develop -c ./scripts/check
```

The check runs Blood's type checker, linter and native tests, then builds a
fresh binary for the cross-process tests. For a focused run, use
`nix develop -c blood test --engine native mailbox_model_tests.blood`.

The [mailbox model](mailbox_model_tests.blood) uses
[Blood verify](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/verify)
to exhaustively explore one request, two competing replies and their
acknowledgements. It checks that at most one reply wins and a reply consumes
its parent. A deliberately broken model must violate the first invariant.
The test replays all 42 transitions from seven reachable states against the
real dispatcher and KV engine on an in-memory filesystem, checking outcomes
and stored delivery states. The model assumes serialized, atomic operations.
It does not establish filesystem crash safety or exactly-once external effects.

The [handoff test](tests/handoff.py) starts fresh processes, loses confirmations,
races two replies, exercises concurrent sends, checks ordering across pages
and verifies color handling in a pseudo-terminal.
The [process tests](process_tests.blood) cover literal arguments, failed launches
and retaining a 64-byte preview while a child writes 1 MiB and exits with code 17.

The prototype opens the store under an exclusive lock for each command. It tests
recovery across invocations and serializes writers. Power-loss recovery and
throughput under sustained load remain unverified.
