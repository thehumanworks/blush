# Blush roadmap

**A new agent should be able to finish another agent’s work,
even if they never share a conversation.** The newcomer should find
the right checkout, see what already ran, verify the result and decide
what to do next. The shell keeps the evidence. The agent owns the decision.

[Available today](README.md#features-on-main) · [Reproduce a handoff](README.md#try-a-handoff) · [Open issues](https://github.com/thehumanworks/blush/issues) · [Maintainer handover](docs/handover.md)

## Starting point

On [the tested development revision](https://github.com/thehumanworks/blush/commit/1ab40de0bf465803a774845478117fe0fc7ed55a),
17 Codex clients completed [13 live playbooks](https://github.com/thehumanworks/blush/issues/20#issuecomment-8273133001)
on Linux. One agent recovered the original test failure after a repair.
Another found the right cell when two had the same task key, job
number and message ID. Two edits passed alone and failed when tested
together. Blush kept the exact combined tree available for inspection.

We also tested [100 waiting clients](https://github.com/thehumanworks/blush/issues/20#issuecomment-8273133001)
and [two simultaneous microVMs](https://github.com/thehumanworks/blush/issues/162#issuecomment-8273048619)
on both x86-64 Linux and Apple Silicon. These measure different costs.
We have yet to establish how many **active builds** a machine can sustain.

## Priorities

These are proposed changes in recommended order. The first two have
open issues. The others need more evidence. Proposed syntax is marked below.

### 1. Answer a request with one diagnostic

[**#166 · Atomic stage replies**](https://github.com/thehumanworks/blush/issues/166)

Today a builder can send a diagnostic and then reply with its ID.
If two sessions answer the same request, the reviewer can get both
copies even though only one reply wins. We reproduced this in all ten
forced trials across Linux and macOS.

Let the attachment itself be the reply. After previewing the bytes,
the owner could use the proposed command
`reply-stderr request +case task:verify failure`.
The shell would derive the recipient from the pending request. One
commit would close the request and deliver the selected stage. The task
key, other streams and invocation would stay out of the envelope.

**Ship when** competing replies and acknowledgments leave at most one
answer and no stray copy, locally and across cells. A lost receipt must
be recoverable after acknowledgment and log eviction. Older readers
must recognize a real attachment. Extend the [Blood mailbox model](mailbox_model_tests.blood)
and repeat the [two-agent handoff](playbooks/diagnose.md).

### 2. Make the next build easy to install and safe to replace

[**#20 · Release checks**](https://github.com/thehumanworks/blush/issues/20)

Keep [rc.7](docs/install.md#build-the-reviewed-source) as the reviewed
source while preparing the next Linux and Apple Silicon packages.
An installed agent should be able to tell which shell, guest launchers
and browser are available before scheduling work.

**Ship when** a fresh install, upgrade and rollback preserve an active
job, its original result and a pending handoff. Repeat the
[archive and upgrade checks](docs/release.md#release-gates) on the exact
artifacts. The public upgrade comparison needs two published versions.
Only [rc.1](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1)
has been published so far.

### 3. Measure parallel work under load

An agent planning a batch needs to know what can start now, what will
queue and what will cost another checkout or guest. Start with the
[existing benchmarks](docs/benchmarks.md) and a real repository. Run
the same clean build in host cells, Linux namespaces and microVMs.
Increase concurrency until queue delay, memory or disk becomes the limit.

**Decide from the results.** Report time to first useful output, p95
wait, peak memory, checkout bytes and time to recover after interruption.
Check every edit and look for work left running after cancellation.
Test a concurrency hint or shared read-only build inputs only if the
measurements show a benefit. Preserve independent writable checkouts,
fresh guest state and the explicit `--offline` choice.

### 4. Help a returning agent verify an uncertain result

A worker can disappear after a command has changed the outside world.
Try a guided recovery for one concrete case, a local branch offered from
a [checked commit](docs/cells.md#offer-exactly-what-passed). Show the
expected commit and the current branch tip together. Let the returning
agent distinguish a match, a missing branch and a branch that moved.

**Ship when** a fresh agent can explain the evidence after a disconnect
without repeating the offer or changing the branch. Compare against
[the existing recovery trials](https://github.com/thehumanworks/blush/issues/51#issuecomment-8269070609).
Keep `Unknown` when the evidence is inconclusive. Do not promise a
general undo for commands with external effects.

## Ideas to test before building

| Idea | First experiment |
| --- | --- |
| Personal and project scripts | [#90](https://github.com/thehumanworks/blush/issues/90) stays deferred. Give agents overlapping project and personal scripts. Measure missed matches and wrong choices against [reviewing a known path](README.md#run-a-reviewed-script). Never run a search result implicitly. |
| Private session notes | Compare a note attached to a saved scope with [`home --resume`](README.md#come-back-to-a-workspace) alone. Test two cells with identical job and message IDs. Private data needs an OS access boundary. A Blush label alone cannot provide it. |
| Better corrections while typing | Compare parser feedback at the prompt with [current error hints](README.md#correct-a-rejected-command). Measure correct first repairs, latency and disclosure of arguments. Add a language server only if it solves a demonstrated gap. |
| Typed tools and plugins | Try one external CSV reader that produces [JSON Lines](README.md#filter-structured-output). Test quoted newlines, malformed input and backpressure. Explore opt-in MCP exposure only for operations with explicit inputs and effects. |
| Browser evidence | Give two agents different previews that both return HTTP 200. Compare a saved URL, page title and screenshot with [the current preview playbook](playbooks/preview.md). Keep page content untrusted and network activity explicit. |

## How to change this order

Check the [earlier trials](docs/roadmap.md#priorities). Start with an
observed failure in a real terminal. Record the smallest
reproduction and the result an agent should be able to verify. Compare
the change with the existing workflow using fresh agents. Use [Blood
verification](docs/architecture.md) for state transitions, [live
playbooks](playbooks/README.md) for usability and the [release checks](docs/release.md)
for both platforms. Keep a proposal small enough to review independently.
