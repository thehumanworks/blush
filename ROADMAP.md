# Blush roadmap

**Make Blush a dependable everyday shell for coding agents and the people
they work with.** Keep an existing Bash setup, save a Blood check and
leave the terminal. A new agent should be able to find the right checkout
and recover the original failure, even after the code has been fixed.

[Available today](README.md#features-on-main) · [Reproduce a handoff](README.md#try-a-handoff) · [Open issues](https://github.com/thehumanworks/blush/issues) · [Maintainer handover](docs/handover.md)

## Priorities

Today, run [Blush alongside your current shell](docs/install.md).
Use [native Blush](README.md#live-inside-blush) to keep ordinary command
results or [managed Bash](README.md#move-between-blush-and-bash) to
save selected work with `b task`. Blood programs run through the
external `blood` compiler. A `.blush` script uses Blush's own grammar.

The [next seven proposals](https://github.com/thehumanworks/blush/issues/20#issuecomment-8289040333)
are in priority order. The first two can ship independently.

| Work | How we'll know it works |
| --- | --- |
| [#169 · One shell executable](https://github.com/thehumanworks/blush/issues/169) | `blush` opens the native prompt. `blush -c` and `blush -lc` run Bash. Native command strings use `blush --native -c`. |
| [#170 · Blush in an existing Bash session](https://github.com/thehumanworks/blush/issues/170) | Load `b` and completion explicitly. A fresh agent recovers a check through `"$BLUSH"` even if its tool drops shell functions. |
| [#171 · Login and rollback](https://github.com/thehumanworks/blush/issues/171) | Login and SSH work on Linux and Apple Silicon during an interrupted upgrade and with unavailable job storage. **Pass this before recommending an account shell change.** |
| [#172 · Recording indicators](https://github.com/thehumanworks/blush/issues/172) | Before Enter, the prompt distinguishes recorded work, Bash, private commands and terminal apps. A rejected Bash pipeline explains both recording choices. |
| [#173 · Blood commands and diagnostics](https://github.com/thehumanworks/blush/issues/173) | Discover the compiler from either prompt. After a repair, an agent reads the original exit code from the receipt and the exact diagnostic from saved stdout without recompiling. |
| [#174 · Recover rejected input](https://github.com/thehumanworks/blush/issues/174) | After a rejected paste, Up then Enter cannot accidentally repeat an older command. Blush explains how to run the intended Bash or native script. |
| [#175 · Protect foreground jobs](https://github.com/thehumanworks/blush/issues/175) | Pressing Ctrl-Z leaves a recorded build intact. Ctrl-C still interrupts it, and attached programs still support suspension and `fg`. |

### One executable, explicit command languages

**#169 is a breaking change planned before 1.0.** Today these commands
both succeed on Linux and Apple Silicon.

```sh
bash  -c 'printf "%s\n" "$1"' tool value
blush -c 'printf "%s\n" "$1"' tool value
```

Bash prints `value`. Blush prints `tool`. After #169 both will print
`value`. To keep native argument binding and print `tool`, use
`blush --native -c 'printf "%s\n" "$1"' tool value` once the change ships.

Migrate native callers in the same change, including those using
`--json`, `--rows` or `--id`. For example, a saved stream query will use
`blush --json --native -c '%41.out | records count'`. Keep `blush script`
for native scripts, `blush bash` for managed Bash and `blush task` for
named work. No setting or failed parse will switch the language of `-c`.

Ordinary Bash commands will create no automatic Blush jobs.
[The native prompt keeps recording by default](https://github.com/thehumanworks/blush/issues/110#issuecomment-8262643703)
so an agent can recover a failure nobody planned to save.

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

## Other planned work

### Answer a request with one diagnostic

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

### Make the next build easy to install and safe to replace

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

### Measure parallel work under load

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

### Help a returning agent verify an uncertain result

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
