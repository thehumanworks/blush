# What to build next

An agent should be able to start twelve checks, lose its terminal, and
return with only the original plan. It should find the first failure,
send a teammate just the relevant evidence and finish the remaining
checks. Each admitted command should run at most once for its request key.

Blush already has [keyed launches](../README.md#retry-a-script-launch),
[single-stream waits](../README.md#wait-for-a-readiness-signal),
[job selection](../README.md#wait-for-any-selected-job) and
[diagnostic handoff](../README.md#send-just-one-stages-stderr).
Today the caller tracks keys, byte offsets and outstanding work.
The following features are **proposals**, in recommended build order.
The [command reference](https://thehumanworks.github.io/blush/#commands)
describes the current shell.

## Before adding features

Finish the first-launch recovery experiment in
[#86](https://github.com/thehumanworks/blush/issues/86). Keep the
current write path if a faster one cannot preserve acknowledged work.
The [handover](handover.md) records the evidence and the release decision
that is still pending. Feature work can proceed independently of publication.

## Priorities

| Order | Feature | What a new agent should be able to demonstrate |
| --- | --- | --- |
| 1 | [Machine-readable result descriptions](https://github.com/thehumanworks/blush/issues/87) | Discover the fields and possible states of a report before submitting work. Pick the failed job’s `err.ref` even when another job has empty stderr. |
| 2 | [Wait on several streams and jobs](https://github.com/thehumanworks/blush/issues/88) | Wait once for a readiness marker or a completion. Disconnect, then continue each stream from its own saved offset. Surface lost bytes explicitly. |
| 3 | [Resumable batches](https://github.com/thehumanworks/blush/issues/89) | Run twelve checks with a limit of three. Lose the reply halfway through and resume the same plan from another terminal without duplicating work. |
| 4 | [Reusable scripts](https://github.com/thehumanworks/blush/issues/90) | Search user and project scripts, distinguish two with the same name, inspect one and run exactly the reviewed contents with literal arguments. |
| 5 | [Storage and retention report](https://github.com/thehumanworks/blush/issues/91) | See which captures are protected or next to expire and what remains in mail. Keep private payloads out of the report. |

Start with report descriptions because every consumer needs to tell a
failed command from missing evidence. Combine waits before scheduling
batches so each caller can make progress with a single deadline.
Exercise batches with a checked-in script before designing a script
library. The storage report can be picked up independently.

## Decisions to defer

- **Undo and replay.** A receipt records what Blush observed. It cannot
  undo an arbitrary command or establish whether a lost worker finished
  a remote action. Start any future rollback work with one explicitly
  reversible operation and a test for concurrent edits.
- **Additional formats and plugins.** First prove that one external tool
  can publish a bounded result description and round-trip real data.
  Preserve ordinary byte pipes. Treat installation and execution as
  separate decisions.
- **Browser and model integrations.** Keep tools and agents independently
  replaceable. An ordinary command should work offline, without starting
  a model or connecting a browser account.

For every change, test the failure path with a second, independent caller.
Record behavior on Linux and macOS, review it in a fresh context and
update the [release checklist](release.md) when a new guarantee appears.
