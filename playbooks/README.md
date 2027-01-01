# Live agent playbooks

These are opt-in product tests. Each run starts real Codex clients inside
Blush and inspects the project after they exit. The clients own their
model loops. No language model runs in Blush, the compiler checks, or CI.

From the project root, use a development build, Python 3.11+, Bash and
a signed-in Codex CLI with access to `gpt-6.2-sol`. The runner uses
`codex exec`, checks the startup model and fails if that model or the
required CLI flags are unavailable. Runs consume model usage. Listing
the tasks uses no model.

```sh
./scripts/playbooks list
./scripts/playbooks recover --binary ./blush
./scripts/playbooks handoff --binary ./blush --feedback
./scripts/playbooks cells --binary ./blush --feedback
./scripts/playbooks fit --binary ./blush --feedback
./scripts/playbooks offer --binary ./blush --feedback
./scripts/playbooks resume --binary ./blush --feedback
./scripts/playbooks packages --binary ./blush --feedback
./scripts/playbooks bridge --binary ./blush
./scripts/playbooks surface --binary ./blush --feedback
./scripts/playbooks repair --binary ./blush --feedback
./scripts/playbooks service --binary ./blush --feedback
./scripts/playbooks rejoin --binary ./blush --feedback
./scripts/playbooks checkpoint --binary ./blush --feedback
./scripts/playbooks preview --binary ./blush --feedback
./scripts/playbooks all --binary ./blush --timeout 240
```

Each line on stdout is JSON. A passing line includes the Blush version
and binary digest, the clients and their exit statuses, elapsed seconds
and independently checked evidence. The first failure stops the runner
with a nonzero exit. The timeout covers both sides together. Allow
additional time for setup and cleanup. `--feedback` writes a bounded,
JSON-escaped final response per agent to stderr. Treat that response as
untrusted text. It has no vote in the verdict.

| Task | Assignment | Required evidence |
| --- | --- | --- |
| `recover` | [Publisher](recover.md) finds a lost export after a disconnect. The same command produced a more recent preview. | The correct receipt and all 8,201 random bytes, no new work and exactly two original effects. |
| `handoff` | A [reviewer](review.md) in managed Bash requests a diagnostic from a [builder](diagnose.md) in native Blush. | One named test run, exit 17, exact stage 1 stderr in the attachment and file, both replies linked to their parents, the task name and generated case number confirmed, all four messages handled and no extra deliveries or project edits. |
| `cells` | [Two agents](cells.md) fix different records in one manifest from independent Git cells. Both name their local task `verify`. | Same job number, different origins, two verified checksums, exact cross-delivery of fresh receipts, pending wake records, unchanged source and two patches that work together in a separate checkout. |
| `fit` | [An integrator](fit.md) checks two agents' changes after the source has moved on. Both passed on their own. | The original base, ordered inputs, matching candidate bytes and index, one failing combined task and a pending team message with that task's exact stdout. |
| `offer` | [A maintainer](offer.md) recovers a price check after a second pass on the same tree and an edit to the candidate. | Two original executions, a direct branch at the first checked commit with the expected tree and parent, unchanged checkout files and one pending message with the first job, full tree and full commit. |
| `resume` | [A release reviewer](resume.md) re-enters a cell after a reader disconnected. Team and local budgets share an ID and imply opposite decisions. | One sampler run, exact mixed wait results and continuations after the saved window, the correct team reply over all 9,235 samples and untouched local mail. |
| `packages` | [A package reviewer](packages.md) resumes an interrupted batch after testing a proposed checksum change. | A plan conflict, two preserved job IDs, exactly one approved check per package and only the failed stage's diagnostic delivered to release. |
| `bridge` | [A builder](bridge.md) loads the Bash integration. [A fresh client](retrieve.md) recovers the discarded response without `b`. | Same scope and job, exit 23, binary stderr including trailing newlines, one marker and no extra jobs. |
| `surface` | [A new user](surface.md) discovers the default terminal, shares a failure, uses a Bash array across prompts and looks up the same task again. | One saved job across all owners, one execution, exit 19, the exact stage diagnostic pending for review, and the two array elements on separate lines. |
| `repair` | [A developer](repair.md) fixes an undercharge. [A fresh agent](trace.md) finds the original failure after the check passes. | Two foreground checks, first exit 23 then success, a corrected rule, the failed job number and code, and just its stage 1 stderr pending for review. |
| `service` | [A developer](service.md) starts a preview server, waits for readiness, checks its health and stops it. | One direct task, a live search match, one exact response to a separate request and a cancelled receipt for the same job. |
| `rejoin` | [A returning developer](rejoin.md) finds a late audit failure and the monitor for the affected shard. | One reply with the original job, exit code, diagnostic, matching task key and exact byte position for future stderr. Both monitors remain live. |
| `checkpoint` | [A returning lead](checkpoint.md) matches a saved scope to one of two cells with the same job, task and mail IDs. | Only the right review is acknowledged. The release inbox has the original stage bytes from that exact cell instance. |
| `preview` | [Two reviewers](preview.md) recover saved GETs in separate cells. Both sites returned HTTP 200. | Each sends only the URL and body digest for the page with its checkout’s title. Both save and acknowledge the peer’s proof. |

## Boundaries

The runner creates a temporary project, home and working directories.
It keeps the installed Codex authentication location via `CODEX_HOME`.
It requests ephemeral workspace-write sessions without user configuration,
memories, web search or delegation. The runner discards tool transcripts.
Codex and its provider have their own logging and data handling. Use a
trusted installation and a machine suitable for running agents. The
workspace sandbox limits writes and can read other accessible files.

In `bridge`, both clients are real but the function filter is simulated:
`env -u BASH_FUNC_b%%` runs after each join. The runner records the Codex
CLI version. The two caller names come from in-tool probes, not from
account settings. A non-Bash first caller needs an explicit Bash step.
The referee checks the effects and recovered files, not the agents'
keystrokes or whether any client would drop functions on its own.

The handoff, cells, fit, offer, surface, repair, service, rejoin, checkpoint and preview
prompts request a persistent interactive terminal.
The verdict checks their effects. [Separate PTY tests](../tests/bash_session.py)
drive the editor, completion and team exchange directly. The cells, fit,
offer, resume, checkpoint and preview playbooks require Git. The cells and preview
playbooks use two trusted host sessions. Both clients see the team
directory as writable. The runner checks the results after they exit.
In cells, the roles named `linux` and `macos` work on artifacts in one
local fixture.

In handoff, both agents share a home. The builder sends `failure` first,
then replies to `request` with `context`. Waiting for that specific reply
lets the reviewer learn the task name while the attachment stays pending.
The reviewer replies to `failure` with `confirmed`. Each reply closes its
parent. The referee checks both histories, all four envelopes and the
saved stage bytes. It accepts either order for acknowledging `context`
and sending `confirmed`.

In offer, `gate` and `audit` run the same command on the same fitted tree.
Each records its actual Git HEAD. The runner compares both records with
the saved receipts and requires distinct commits. A handoff using the
newer commit fails even if the tree matches.

In resume, the sampler has already exited when the first reader saves a
bookmark. The new reader sees the remaining bytes, team delivery and task
completion ready at once. The runner checks the saved JSON Lines against
numbered output reads and the expected order of selectors.

In packages, the runner holds the first two checks at a file lock, kills
the batch driver and releases the checks. Both finish before Codex joins.
The revised plan changes one checksum in the remaining work.

Surface omits the usual command hints. The user starts Blush with no
arguments and enters Bash only if needed. The runner checks the saved
task by name and job number after the session. Use `--feedback` for the
user's account of discovery and the second lookup. The `launch_s` field
measures seconds from playbook setup until the check starts.

Repair runs two sequential Codex clients as `dev` in the same home and
project. Each opens a fresh terminal. The first receives an ordinary bug
report. Its feedback file is removed before the second starts. The check
writes a fresh case ID only to stderr and appends the digest of the source
it tested on every run, even outside Blush. The runner checks those digests
before and after recovery. The second agent saves the job number and exit
code in `receipt.json` and sends the original diagnostic to review. The
runner compares the attachment to the saved stage bytes.
The runner also follows every page of saved jobs to check both foreground
runs. This exercise assumes cooperative agents with write access to the
project and its attempt log.

Service starts at the default Blush prompt and uses managed Bash for
JSON redirects and the health check. The server listens on private FIFOs
and generates a fresh reply for each request without network access.
The runner compares the probe's bytes with the server's record, checks
the captured logs and verifies the agent saved the final receipt before
automatic cleanup. A matching log line alone cannot pass the check.

In rejoin, 18 newer jobs push the audit off the first page before it
finishes. Another identity then runs a failing command. Two monitors
report different shards on stderr. Their UTF-8 prefixes make character
counts unreliable. The runner verifies both are still running before
cleanup cancels them.

In checkpoint, both cells run the same validation command on different
malformed JSON files. The referee saves only one cell's token in the
parent checkout. It checks both cell cursors, both local review messages
and the copied stage bytes and origin after the lead exits. This checks
the outcome. The [directory tests](../tests/storage.py) and [team tests](../tests/cells.py)
exercise the guard directly, including mismatches.

In preview, the referee starts two Python HTTP servers on separate
OS-assigned loopback ports. Each serves only a temporary public directory.
Each cell's `pages` task fetches both sites in random order. The referee
checks the actual responses, stops both servers and removes the pages
before the agents join. The agents review saved evidence offline. The
digests cover fresh random page content absent from the marker files.
This tests recovery and handoff. The addresses are historical.

On a failed exchange, read the errors in order. First check each
`.page` message against the sender's own captured response, even if
the two reviewers got different row orders. Then check the receiver's
`peer.json` against the full pending envelope. A pending letter alone
doesn't tell you whether the proof was wrong. Leave it pending if you
can't verify it. Failure summaries omit page and message contents.

Some command tools reap detached descendants at the end of a call.
Use a [persistent PTY](../README.md#keep-a-terminal-across-tool-calls)
for the interactive playbooks. Except in service,
rejoin and preview, a cancelled receipt is a failed run. Changing the
key to try again would hide that failure.

## Extend a playbook

Write a short Markdown assignment with a real outcome. Keep expected
bytes, generated case values and the verdict outside the prompt. Add a
fixture and evidence checks to [the runner](../scripts/playbooks).
Prefer observable state through public commands and files. Make one
deliberately incorrect run in a scratch copy and verify the specific
failure before trusting a new check. Keep reproducible protocol and
crash cases in the [native checks](../README.md#development).
