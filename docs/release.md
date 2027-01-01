# The Blush release test

**An independent coding agent can discover Blush, run ordinary tools and
verify what happened after its session ends.** A second agent or a person
at the terminal can pick up the same work. The shell owns execution and
evidence. Agents own their reasoning.

## Prerelease 0.1.0-rc.8

The [release page](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.8)
lists the source revision, native jobs, downloads and checksums. Follow
the [install guide](install.md) for Linux x86-64 and Apple Silicon.
The archives include Blood Browser 0.1.14 and its notices. The Mac
build has no Developer ID signature or notarization.

**Migrate native command strings before upgrading.** Plain `blush -c`
now runs Bash with its own argument binding and pipeline status. Use
`blush --native -c` for the old native behavior, or `blush script` for
whole-document preflight. The default prompt remains native. See the
[invocation table](../README.md#a-shell-you-can-script) and the
[interpreter selection checks](https://github.com/thehumanworks/blush/pull/176).
Keep your current account shell pending
[login and rollback testing](https://github.com/thehumanworks/blush/issues/171).

## Source candidate for 0.1.0-rc.7

Build [the reviewed revision](https://github.com/thehumanworks/blush/commit/83bfd06ded6dc1caafbecb0255a3fe54ab71160d)
with the [rc.7 install guide](https://github.com/thehumanworks/blush/blob/8fa70bef3bb85e3ca00e592cc73f419ef211c9e8/docs/install.md#build-the-reviewed-source). On
[x86-64 Linux](https://github.com/thehumanworks/blush/actions/runs/53062579481/job/164310863683)
and [Apple Silicon on macOS 15](https://github.com/thehumanworks/blush/actions/runs/53062579481/job/164310863341),
137 Blood tests and 56 integration suites passed. Both hosts exercised
the packaged shell, real compiler handoff, upgrade from rc.6 and rollback.
See [timings and limits](benchmarks.md#rc7-source-candidate) and the
[candidate record](https://github.com/thehumanworks/blush/issues/51).
There is no public rc.7 tag or binary download.

On a separate Linux host, [12 live playbooks](../playbooks/) passed with
16 Codex clients running `gpt-6.2-sol`. In [ten additional pairs](https://github.com/thehumanworks/blush/issues/51#issuecomment-8269070609),
every returning agent distinguished a known failure from lost supervision.
Ten refs had actually moved. The agents verified the destination before
deciding what to do. No one issued another delivery. This drill gave the
agents a visible destination and a reason to avoid duplicate requests.

### Follow one change from check to review

1. [Join an existing agent](../README.md#run-a-check-from-an-agent-tool).
   Use the native prompt for direct commands and `bash` for a persistent
   Bash session. A standalone `codex` gets the terminal. In a short-lived
   tool use `task KEY --wait -- PROGRAM`. It returns one receipt if the
   call survives. `task KEY -- PROGRAM` still returns early.
2. Start [two cells](cells.md#try-two-terminals) from the same commit.
   Run independent checks and send only an authorized diagnostic.
   Ordinary cells share host access. Optional [namespaces](namespaces.md)
   and [microVMs](microvm.md) isolate guest work with networking on by
   default. The launchers are separate from the shell archive.
3. Rejoin the same cell, home and identity. Use
   [`home --resume`](../README.md#come-back-to-a-workspace), read saved
   output by key and wait on work or mail. Check the stage outcome.
   A recorded plan alone cannot prove execution. Losing the entire
   process tree can leave `Unknown`. Investigate before retrying.
4. Review the edits, check the [frozen combination](cells.md#check-two-suites-on-one-commit)
   and offer a local branch only with authorization. Match the full
   branch tip to `observation.commit`. A second check of identical
   files can have a different commit.

### What to verify

Run the [native and package gates](#release-gates). In particular, exercise
[terminal ownership](../tests/interact.py), [concurrent retries](../tests/tasks.py),
[worker capacity](../tests/nested.py), [checked branches](../tests/cell_check.py)
and [rollback](../tests/upgrade.py). The opt-in [agent playbooks](../playbooks/)
use real Codex clients. A normal build or CI run requires no model.

[Web search and previews](../README.md#search-and-preview-the-web)
use an optional pinned Blood Browser. Searches visit Brave without an
API key. A link can require review and a saved page may be clipped.
Check the source before sharing a result. The [browser playground](https://thehumanworks.github.io/blush/#playground)
runs a small WebAssembly build for syntax inspection and JSON filtering.
The playground cannot start host jobs.

## Source candidate for 0.1.0-rc.6

The [reviewed revision](https://github.com/thehumanworks/blush/commit/2a3d410564499d4d9d25297fa660f8df5aa5b690)
passed [native and packaged checks](https://github.com/thehumanworks/blush/actions/runs/52943240611)
on x86-64 Linux and Apple Silicon on macOS 15. Each platform ran 115
Blood tests and 44 integration suites. Use the
[historical guide](https://github.com/thehumanworks/blush/blob/2a3d410564499d4d9d25297fa660f8df5aa5b690/README.md)
for that checkout. The [candidate record](https://github.com/thehumanworks/blush/issues/51)
tracks the measured timings, rehearsal checksums and publication decision.
The only public prerelease is still rc.1 for Linux.

An agent returning to an interrupted build can [recover jobs by key inside a script](../README.md#resume-a-script-from-request-keys).
The same [fixture](../tests/recover_names.py) runs on native builds and
extracted packages. It holds two checks open, loses both replies, recovers
their IDs and verifies a single handoff across retries.

An agent can also [read the failed program's stderr](../README.md#read-just-the-failed-stage)
directly by request key. The [stage tests](../tests/stage_output.py)
run against native and extracted builds. The release exercise uses the
preview's job and stage numbers to send the compiler diagnostic and
checks that the delivered bytes match.

The owner can [verify a saved invocation](../README.md#verify-a-saved-invocation)
even after the checkout is gone. The [restart test](../tests/invocation.py)
distinguishes a Python invocation with assertions from one using `-O`.
The [upgrade test](../tests/upgrade.py) reads a live request from each
supported baseline and checks the original fields again after completion.

### Directory fixes

Use the [tested revision](install.md#pin-a-tested-revision). Two scripts
reproduced unintended writes on x86-64 Linux with both the public rc.1 tag
and the rc.5 source candidate.

- An empty `cd "$1"` left the script in the previous package. A subsequent
  write succeeded there. [#80](https://github.com/thehumanworks/blush/issues/80)
  rejects the empty path before the first script effect.
- After the working directory lost search permission, an absolute `>`
  redirect truncated an existing file before the program failed to start.
  [#81](https://github.com/thehumanworks/blush/issues/81) checks directory
  traversal before opening the file. A subsequent failure can still leave
  redirect effects. Check the files before retrying.

The first fixes at f3d7271 still allowed a new checkout at the same
path to receive a command meant for the old one. The [directory tests](../tests/directory.py)
replace a checkout while a worker is queued. That worker must stop with
`directory_replaced` before either checkout is modified. A retry after
restoration must return the original failure. The [native race](../tests/pipe_race.c)
swaps the path after validation. Both stages and both redirects stay in
the original directory. Absolute operands, symlinks and files within the
checkout can still change.

If a caller loses its directory, a [fresh shell](../tests/stranded.py) can
read the original job and its arguments using the same home and identity.
It must refuse a new launch until the caller selects an absolute directory.
Keep the home separate from any checkout that might be moved or removed.

## Source candidate for 0.1.0-rc.5

**Withheld** because of the [directory bugs](#directory-fixes).

The [pinned revision](https://github.com/thehumanworks/blush/commit/454e284f2b87a20b5f14d2808a7a71e32a958b70)
passed [both native checks](https://github.com/thehumanworks/blush/actions/runs/52925547243).

It targeted x86-64 Linux and Apple Silicon on macOS 15 or
newer. Check [the candidate record](https://github.com/thehumanworks/blush/issues/51)
for the exact commit, native results and publication decision. The public
prerelease at the time was [0.1.0-rc.1](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1)
for Linux.

### Recover a disconnected agent's work

The candidate adds [inspection by request key](../README.md#recover-a-job-by-request-key).
The previous builds can create keyed jobs. Recovery by key alone
requires a newer reader. The [upgrade exercise](#upgrade-rehearsal)
looks up an old running job before completion and again after rollback
and reinstallation.

The same exercise checks [bounded waits for selected jobs](../README.md#wait-for-any-selected-job)
against the older supervisor before and after it commits a failure. The
extracted packages also run two readers concurrently and distinguish a
quiet timeout from a child exiting 124.

Scripts and prompts can now [name a launch](../README.md#name-a-job-in-a-script-or-prompt)
and [keep a selected result](../README.md#keep-the-first-result-in-a-script).
Both names are local. An [optional request key per launch](../README.md#retry-a-script-launch)
recovers the original job when a caller retries a partially submitted
pair. The extracted builds exercise concurrent retries after a disconnect.
Numeric receipts and request keys still work
across shells. An older shell can read the resulting job records.

With all slots occupied, the supervisor still checks for a free slot
every 40 ms. It [skips most quiet store reads](benchmarks.md#waiting-for-a-worker-slot).
The terminal test requires an interrupt received while waiting for the
store lock to leave a cancelled job with no recorded start.

### Share a selection of files

The [Git status filter](../README.md#filter-changed-git-paths) turns
porcelain v1 into JSON Lines. Both packages run a disposable Git fixture
with a conflict, rename, unusual paths, failed scans, saved selection
and handoff to another identity. The [benchmark](benchmarks.md#reading-git-status)
checks the decoded rows against a real checkout.

Use [scoped discovery](../README.md#discover-a-command) to find the
filter arguments and quoting examples. [Exporting selected paths](../README.md#pass-selected-paths-to-a-tool)
preserves filename bytes across shells. Check the selection job before
acting. A live producer can return a failure after writing valid rows.

### Replace an installation with an open shell

On Linux, a running rc.5 shell can start a new background job after its
executable has been replaced. Earlier builds could cancel the accepted
request before the worker launched. Check the [recovery guidance](install.md)
before retrying. The [upgrade exercise](#upgrade-rehearsal) now covers
launches after replacement and after rollback, in addition to jobs
already running at upgrade time.

## Candidate record for 0.1.0-rc.4

The [candidate commit](https://github.com/thehumanworks/blush/commit/0ea875e735e7c1a6b28f5e1b4939bb914fd12930)
passed [both native checks](https://github.com/thehumanworks/blush/actions/runs/52901750675).

This source candidate targets Apple Silicon on macOS 15 or newer and
x86-64 Linux. It includes two offline agent skills, stage-specific
diagnostic delivery, `failure_stage` on job reports, cursor-based job
queries, bounded JSON row results, multiline prompt editing and
standalone archives. See the
[install guide](install.md) for platform requirements.

Agents can [send a complete script on stdin](../README.md#send-a-script-from-an-agent)
and locate a failure by line, branch, job and stage. The shell checks
the full source before the first effect. Each job retains its own
durability boundary. Immediate foreground commands [reuse the open
store](benchmarks.md#reusing-the-store-for-an-immediate-reservation)
while reserving a slot. The candidate also corrects the cancellation
failure that held up rc.3.

The two native jobs for the same revision must pass before publication.
Each job tests the shell, runs the compiler handoff and measures the
executable from its own archive. Check the [candidate tracker](https://github.com/thehumanworks/blush/issues/51)
for the exact revision, native runs, timings, independent review and
publication decision. A passing Actions run does not create a tag,
attach a download or change which prerelease is public.

Both packages target a trusted local Blush home. Local processes choose
their own sender names without authentication. Jobs can outlive the
initiating terminal. A host failure can leave the outcome unknown.
Reusing a request key recovers the original receipt. Blush cannot undo
external effects or prove that an interrupted process made no changes.

## Why 0.1.0-rc.3 was withheld

The [tested revision](https://github.com/thehumanworks/blush/commit/313b5f478d75f7d3e51e551d642260f09cd03775)
passed [both native runs](https://github.com/thehumanworks/blush/actions/runs/52895958324).
Later review found a foreground cancellation bug. With an existing lock
on the new job's worker lease, this build can return status zero before
the queued job is cancelled. The [correction](https://github.com/thehumanworks/blush/issues/57)
records cancellation before returning. A prompt interrupt pending at
native launch also stops the command before redirection or process creation.

## Why 0.1.0-rc.2 was withheld

The [initial rehearsal](https://github.com/thehumanworks/blush/actions/runs/52894158760)
passed on both platforms. A subsequent
[Mac screen check](https://github.com/thehumanworks/blush/actions/runs/52894969178/job/163755822517)
showed that a resize in tmux 3.8a could erase the line of output above a
wide draft. The same case failed on Linux with 3.8a. Captured bytes were
unaffected. The next candidate accounts for the different reflow rules
and requires the narrow-screen test on both platforms.

## Candidate record for 0.1.0-rc.1

The [implementation tested before publication](https://github.com/thehumanworks/blush/commit/7303035f4373c14bb447f52940dde741d1c9f53a)
passed [hosted Linux checks](https://github.com/thehumanworks/blush/actions/runs/52868589494)
and a local clean checkout with 56 native tests and 18 integration suites.
The [published tag](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1)
points to `4c7c557`, which adds documentation and passed [the same checks](https://github.com/thehumanworks/blush/actions/runs/52869028598).
This tag predates the [directory fixes](#directory-fixes). Use the
[tested revision](install.md#pin-a-tested-revision) for scripts
that write files.

A separate temporary Nix profile upgraded from public revision `a43498d`
to the candidate, rolled back, upgraded again and removed the executable.
Both generations could read earlier and later captures. Pending mail and
job results survived removal. The [isolated grant check](grants.md#check-the-recipient-boundary)
also passed locally. Independent review caught a stage number in the
quickstart. Stage numbers start at 1. See the [package measurements](benchmarks.md#010-rc1).

This is a Linux release candidate. These checks cover a development-to-candidate
upgrade. They do not establish compatibility between two stable releases.
A Blush home is shared by trusted local processes. The two-pipe grant test
depends on isolation supplied by the owner.

## The test drive

Give two participants fresh terminals in a real repository. One uses the
prompt, the other uses the documented command line with JSON. Repeat with
their roles reversed.

1. Install from a clean checkout. Discover how to run a build and inspect
   its output without reading the implementation or invoking a model.
2. Run an interactive tool and a script. Leave a long, noisy build running
   and close its terminal. Work elsewhere in the meantime.
3. Reopen Blush. Find what changed, recover the failing stage, and read a
   small window around the last error. Switch readers without losing either
   position. A retry after a lost receipt must not launch the build again.
4. Share only the intended evidence. An offline recipient can examine the
   result and reply. No incoming message, path, webpage or completion should
   become executable input on its own.
5. Interrupt a command, drop a supervisor and fill the output quota.
   Distinguish cancellation, unknown outcomes and missing data. Verify a
   private task leaves no retained payload.
6. Apply a fix, run the tests again, upgrade Blush and verify that both
   people can still account for the old results. Remove the binary without
   touching the project or destroying the workspace.

## Run the handoff

The [release fixture](../tests/release.py) creates a temporary Git project.
A developer starts a three-stage build in a controlling terminal and leaves
before compilation. A second reader resumes by cursor. The compiler fails
between a noisy producer and a successful consumer. An agent receives the
stored reference, isolates the stage 2 diagnostic, reproduces the failure and retries a
lost receipt. A launch marker counts actual effects. The developer inspects
the reply and receives the complete compiler diagnostic once even if the
agent retries after losing the delivery receipt. The developer restores
the tracked source and acknowledges both messages. The
agent rebuilds, links and runs the program. The original diagnostic must
remain readable. Run the fixture on a local candidate with this command.

```sh
nix develop -c python3 tests/release.py ./blush
```

## Release gates

Current builds target trusted local participants on x86-64 Linux and
Apple Silicon macOS 15 or newer. The published 0.1.0-rc.1 was Linux only.
The following checks define what must work before a stable everyday release.
A passing test covers its stated boundary. Incomplete capabilities stay visible.

| Gate | Repeatable evidence | Still required |
| --- | --- | --- |
| Install, upgrade and remove | `tests/install.py`, [install guide](install.md) | Repeat with two published release versions |
| Choose the interpreter once | `entry_tests.blood`, `tests/dispatch.py`, `tests/bash_session.py` | Repeat with the installed Bash on both platforms. Keep [account login and rollback](https://github.com/thehumanworks/blush/issues/171) separate. |
| Discover without execution | `tests/discovery.py`, `tests/skills.py`, `suggestions_tests.blood`, `tests/terminal.py` | Expand real-world command coverage while retaining explicit opt-in for tool schemas |
| Run normal developer work | `tests/shell.py`, `tests/terminal.py`, `tests/notices.py`, `tests/interact.py`, `tests/release.py` | Repeat the [build](../scripts/build.blush) and [integration](../scripts/integration.blush) scripts on release candidates |
| Leave and resume | `lifecycle_tests.blood`, `tests/inputs.py`, `tests/changes.py`, `tests/tails.py`, `tests/stage_output.py`, `tests/pipe_race.py`, crash fixtures in `tests/shell.py` | Repeat the live upgrade drill across each supported data format |
| Exchange evidence | `mailbox_model_tests.blood`, `tests/handoff.py`, `tests/stage_handoff.py`, `tests/records.py`, `tests/record_pipelines.py`, `tests/nested_records.py`, `grant_tests.blood`, `tests/grants.py` | Repeat the [Bubblewrap exercise](grants.md#check-the-recipient-boundary) where user namespaces are available |
| Query recent and older work | `tests/job_queries.py`, `tests/history_queries.py`, `tests/query_races.py`, `rows_tests.blood`, `tests/rows.py`, `tests/upgrade.py` | Check each supported upgrade pair for request conflicts with a plain filter pipeline and run `scripts/bench-rows` |
| Keep work responsive | [Local measurements](benchmarks.md), `scripts/bench` | Repeat the [history probe](benchmarks.md) on release hardware |

## Native archive rehearsal

Use the same clean revision for both native jobs. Linux builds
`.#portable` during the upgrade drill below. On Apple Silicon use
`./scripts/build-macos --check`, or `--package NEW_DIR` to keep the
tested archive and checksum locally. Both paths use the same file list
and normalize ownership, modes and timestamps. Current archives include
Blush, Blood Browser, the installer, the guide and upstream notices.
On supported CPUs, verify that `env -i ./blush web status` reports both
services ready in the extracted directory.
Record each digest from the trusted job. A digest alone cannot identify
the publisher. Pushes and pull requests leave the files on the temporary
runner. A maintainer can manually dispatch the checks on an approved ref
to retain both tested archives and checksums as Actions artifacts for
three days. Before attaching them to a release, verify that both jobs
passed for the intended commit and compare the downloaded bytes with
the digests from that run. Release publication is separate.

On macOS, compare the extracted bytes with the tested build, measure the
extracted shell, remove the temporary Blood toolchain, then verify the
architecture, system libraries, installer, skills, row queries, stage
delivery, prompt and real compiler handoff again.

## Upgrade rehearsal

For [command strings](../README.md#a-shell-you-can-script), use the syntax
of the executable at the time of each call. Through rc.7, `-c` runs native
Blush. On current builds, `--native -c` runs native Blush and `-c` runs Bash.
Check callers again after rollback.

On both platforms [the installer check](../tests/install.py) holds an
installed shell open across replacement, then submits a new keyed
background pipeline through that shell. Verify its exact output, the job
ID on a fresh retry and a single line in the effects file. Run this with
the build and again with the extracted package.

The [rollback test](../tests/upgrade.py) starts a candidate script, replaces
the prefix with the older build, then submits the script through stdin.
The older client reads the new pipeline's output. After reinstalling
the candidate, the same key must recover the completed job.

Both platforms build [rc.6](https://github.com/thehumanworks/blush/commit/2a3d410564499d4d9d25297fa660f8df5aa5b690)
and [rc.7](https://github.com/thehumanworks/blush/commit/83bfd06ded6dc1caafbecb0255a3fe54ab71160d)
from source. Repeat each upgrade with the native build and the extracted package.
Leave a Clang diagnostic pending while the prefix changes. Check the
failed job's ID, arguments and exact diagnostic bytes after upgrade,
rollback and reinstallation. Keep the older shell open across reinstallation
and submit the repaired build through it. Both programs must recover the
same output on retry, reject conflicting keys and leave one launch per
build.

Start a keyed task under rc.7 with `--rows`. After each swap, look up
the task, check the captured rows against the installed shell’s result
schema and retry with the same key. The receipt must keep the original
job ID and a file outside the store must record exactly one launch.
For a comparison between published Linux versions, use the rc.1 and
rc.8 tags. The first Apple Silicon release has only source baselines.

On Apple Silicon, run `./scripts/build-macos --with-upgrade --check`
from a trusted clone with history. The Mac CI job uses
`--with-upgrade --package NEW_DIR` to check the same archive. The build
also compiles the [rc.3 source](https://github.com/thehumanworks/blush/commit/313b5f478d75f7d3e51e551d642260f09cd03775)
for this test. On SDKs that declare `pipe2`, the script renames the
private implementation in the temporary rc.3 and rc.6 checkouts.
The [upgrade test](../tests/upgrade.py) installs each older binary in a
temporary prefix, replaces it with the extracted build during a running
job, rolls back, upgrades again and removes the executable.
Both generations must agree about jobs, retries, mail and saved bytes.
The older binary must also read the output of a job from `script -`.
Ordinary source builds require no history.

On Linux, from a Git clone with history, run `nix develop -c ./scripts/check-upgrade`.
It builds the current Nix package, then builds the development baseline
at `787c3c0`, the public rc.1 at `4c7c557`, rc.6 at `2a3d410`
and rc.7 at `83bfd06` offline with pinned dependencies. In an isolated directory
a worker starts under the old executable. While it runs, the fixture
replaces the executable, retries the request, receives a message and replies. After
a deliberate build failure, both binaries must read the same outcome.
The new one must filter the old log and uninstall cleanly. A separate
marker counts launches independently.
The prerelease drill also checks completed and running pipelines, exact
per-stage stderr bytes, a pending saved-stream handoff, append and truncate
conflicts, and old-client reads of a newly created job. This exercises
one published release against development. Use the profile
exercise in the [install guide](install.md) to verify rollback separately.

On a supported glibc host, `nix develop -c ./scripts/check-upgrade --portable`
also checks the archive digest, loader, runtime dependencies and installer.
Add a new directory after `--portable` to keep the checked archive and
checksum after the upgrade drill.
Both builds must pass the live upgrade, roll back to each old version,
read the same job and stage mail, then upgrade again without redelivery.
The extracted binary also runs the terminal, agent skills, [stdin script](../tests/script_stdin.py), rows, stage
delivery and real compiler fixtures.

For a minimal filesystem test on Linux with unprivileged user namespaces,
run these commands from a checkout. The test mounts only the executable,
the loader, glibc, a disposable work directory, `/dev` and `/proc`. It
uses the build environment's glibc to exercise a filesystem without
`/nix` or Bash. Plain `-c` must report missing Bash and exit 127. The
same command must work with `--native -c`.

```sh
mkdir -p .blood
nix build --out-link .blood/portable .#portable
dir=$(mktemp -d) || exit 1
tar -xzf .blood/portable/*.tar.gz -C "$dir" --strip-components=1 --wildcards '*/blush'
nix develop -c python3 tests/portable.py "$dir/blush"
rm "$dir/blush"
rmdir "$dir"
```

For every release candidate run `nix develop -c ./scripts/check` on a clean
checkout, repeat the benchmark, and record the version, platform, review
findings and unresolved limitations. Keep timings separate from functional
gates. Verify the [safety assumptions](architecture.md) whenever changing
execution or storage. An incomplete proof is a failed check.

The [release tracker](https://github.com/thehumanworks/blush/issues/20)
holds current work. The [vision](../VISION.md) explores longer-term ideas.
