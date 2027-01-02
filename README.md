# Blush

**Blush is a terminal shell for coding agents, written in [Blood](https://github.com/anomalyco/blood).**
One agent can run a failing check, fix the bug and leave. The next agent can
read the original failure, see which stage produced it and send that stage
to a reviewer without running the check again.

[Install](docs/install.md) · [Try the playground](https://thehumanworks.github.io/blush/#playground) · [Guide](https://thehumanworks.github.io/blush/) · [Roadmap](ROADMAP.md) · [Handover](docs/handover.md)

Start `./blush` for the native prompt, `./blush bash` for a persistent Bash
session, or `./blush join ada -- codex` to bring an installed agent into a
named session. Blush runs the commands. Your agent chooses what to do next.

**Breaking change in [0.1.0-rc.8](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.8)** · `blush -c` now runs the Bash on `PATH`.
For native command strings, change `-c` to [`--native -c`](#a-shell-you-can-script)
when upgrading. Check `blush --help` for the syntax your build accepts.
Native scripts still use `blush script`.

## Try a handoff

These examples use [a local build](#build-from-a-checkout). If you installed
Blush on your PATH, use `blush` in place of `./blush`. With the
[Linux pin](docs/install.md#pin-a-tested-revision), use `"$pin/bin/blush"`.

Open `./blush join build` in a terminal. Use the default native prompt
and a fresh home or unused IDs. Enter one line at a time. The check
deliberately exits with status 23.

```text
task check.1 -- sh -c 'echo "expected 2, got 1" >&2; exit 23'
task check.1 wait
stderr task:check.1 failure
send-stderr @review failure.1 task:check.1 failure
```

The third line previews the diagnostic. The last line copies it into
mail. Only send bytes the recipient may keep. The builder can leave now.

Open `./blush join review` in another terminal with the same Blush home.

```text
inbox
read failure.1
reply failure.1 seen.1 '{"received":true}'
```

The reviewer sees `expected 2, got 1` and its job and stage. The reply
acknowledges `failure.1` and puts a new message in the builder’s inbox.
Rejoin as `build`, run `read seen.1` and then `ack seen.1` to mark it
handled. Acknowledged messages stay readable.

For two agents editing the same files, use
[separate checkouts and team mail](docs/cells.md#try-two-terminals).

## Features on main

| When an agent needs to… | Start here |
| --- | --- |
| Pick up an interrupted session | [`home --resume`](#come-back-to-a-workspace) shows live work, recent results and mail. [`home --expect TOKEN`](#check-a-saved-scope-before-acting) checks the home, identity and team before acting. |
| Find a failure it never planned to save | [Search captured output](#find-a-diagnostic-by-text), open a saved stream like [`%41.err`](#jobs-and-saved-bytes) or inspect [one stage](#read-just-the-failed-stage). |
| Run independent checks in parallel | Name [tasks](#start-a-task-and-return-by-name), [resume a batch](#resume-a-batch-of-checks) and [wait for output, completion or mail](docs/cells.md#wait-for-a-teammate-or-local-output). An identical keyed retry returns the original job. |
| Coordinate across terminals | Discover peers, [send a diagnostic](#send-just-one-stages-stderr), [link its task name](#name-the-task-that-produced-the-diagnostic) or [grant a bounded read](docs/grants.md) to an isolated client. |
| Check two agents’ edits together | [Create cells](#give-each-agent-its-own-checkout), combine their changes, test the combined tree and offer the exact commit that passed as a local branch. |
| Isolate a build | Use [namespaces on Linux](docs/namespaces.md) or a [microVM](docs/microvm.md) on x86-64 Linux or Apple Silicon. [Keep the receipt on the host](docs/cells.md#keep-the-receipt-on-the-host) across disconnects. |
| Inspect a command before running it | Discover [schemas](#learn-the-result-before-launching-work), [built-in skills](#read-a-built-in-agent-skill) and [suggested corrections](#correct-a-rejected-command). [Review a script](#run-a-reviewed-script) and run the checked bytes. |
| Work with structured data | [Filter JSON Lines](#filter-structured-output), [select Git paths](#filter-changed-git-paths) and [read rows with a receipt](#read-a-small-result-with-its-receipt). |
| Use existing tools | [Keep Bash functions and arrays](#move-between-blush-and-bash), [give an app the terminal](#give-a-program-the-terminal) or [launch from an agent tool](#run-a-check-from-an-agent-tool). |
| Give every agent the same MCP tools | [Configure a server once](#use-an-mcp-server-as-a-command), inspect its schemas and invoke tools by name from a shell or program. |
| Search or inspect a preview | With the bundled [Blood Browser](#search-and-preview-the-web), search Brave without an API key, read pages and take PNG screenshots. |

**What gets saved.** Native Blush records ordinary foreground pipelines
by default. Arguments, output and mail are plaintext. Use a trusted
private home and keep secrets out. A receipt can outlive its [saved
bytes](#save-evidence-before-a-job-loses-its-output). If the result is
`Unknown`, [check for effects](#reliability-and-trust) before trying again.

**Where commands run.** A cell gives an agent a checkout and a job
history. It still has host access. The optional isolation launchers
keep checkout edits and allow networking by default. Use `--offline`
to disconnect a guest.

## Choose a build

- **Prerelease** · [Download 0.1.0-rc.8](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.8)
  for Apple Silicon (macOS 15+) or x86-64 Linux (glibc 2.39+). Check
  [the installation requirements](docs/install.md) and the archive digest.
  The Mac build has no Developer ID signature or notarization.
- **Source** · [Build the release tag](docs/install.md#build-the-reviewed-source),
  [run the Linux pin](docs/install.md#pin-a-tested-revision) or
  [build `main`](#build-from-a-checkout). Build any optional guest
  launchers from the same revision.
  On [an earlier revision](https://github.com/thehumanworks/blush/commit/1ab40de0bf465803a774845478117fe0fc7ed55a)
  with command diagnostics, scope checks and host receipts for guest tasks,
  [13 live playbooks with 17 agents](https://github.com/thehumanworks/blush/issues/20#issuecomment-8273133001)
  passed on Linux. The same report covers 100 waiting clients per platform.
- **Older versions** · [rc.1](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1)
  is Linux-only. It and the withheld rc.5 candidate predate the
  [directory fixes](docs/release.md#directory-fixes). An empty `cd` can
  leave a script writing in the previous directory. On Linux a redirect
  can truncate a file after the directory loses search permission.
  Use rc.8 or newer for scripts that write files.

See the [architecture](docs/architecture.md), [release criteria](docs/release.md)
and [design sketch](VISION.md) for the reasoning behind Blush.

## Live inside Blush

Start `./blush` in a terminal or use `./blush join ada` to choose a name.
Type one line at a time. In **native Blush** the agent commands are shell
words. Tab completes commands, local task keys and saved references.

```text
task tests.1 -- make test
task lint.1 -- make lint
await 30000 task:tests.1 task:lint.1 mail
tasks
task tests.1 wait
task tests.1 err | tail -n 20
```

**Recording is on by default.** Ordinary foreground jobs and pipelines
save arguments and output in plaintext. Look for the
job number and exit code in the next prompt, for example `%41` and `[23]`.
The prompt shortens on narrow screens. Job numbers can skip as other
events enter the same log. Use `jobs` to find older receipts.
Remember an error but lost the job number? Try [`search 'failed'`](#find-a-diagnostic-by-text).
To look up a public source or inspect a local preview, use [`help web`](#search-and-preview-the-web).
Type `b --private run -- PROGRAM ARG...` for an unrecorded foreground command.
Only run trusted programs and keep secrets out of saved commands and output.

Before Enter, the prompt predicts the automatic capture route: `native·rec`
for a recorded pipeline or task, `native·private` for an explicit private
run, `native·tty` for a terminal handoff, `native·bash` for Bash, `native·op`
for a native operation without a new automatic job, and `native·?` for an
incomplete or uncertain draft. A child can create its own jobs. Native
operations can write mail, files or state; these labels are not privacy or
security guarantees.

Type `codex` to open the agent in this terminal. Blush skips recording and
prompt history for a [direct terminal app](#give-a-program-the-terminal).
Run `interact PROGRAM` to give any other app the same treatment.

A detached task can outlive a terminal. In a short-lived agent tool,
[wait in the same call](#run-a-check-from-an-agent-tool). Rejoin the same home and
identity and run [`home --resume`](#come-back-to-a-workspace) to find it again. A job number is scoped to the home. The prompt can
notify you about new mail and completed background work while you type.

If Blush rejects a command, [read the correction](#correct-a-rejected-command)
and check what ran before retrying.

Type `help` for runnable examples, `help commands` for native spellings and
agent guides, `help mail` for replies or `b --help` for every CLI option. Keep the prefix on CLI
commands such as `b start -- printf 'ready\n'`. Bare `start` looks for
an executable with that name.

To leave the native prompt, type `exit` or press Ctrl-D on an empty line.
The caller receives the last status, initially 0. Use `exit STATUS` to report
your own result. For example, after `task site.1 wait` confirms a deliberate
cancellation with 130, `exit 0` tells the caller your assignment succeeded.
The saved task still reports 130. Detached tasks continue after you leave.

The status must be decimal digits from 0 through 255. A typo like `exit 256`
keeps the prompt open with status 1. Use `exit` on its own line at the
prompt. Native scripts and `--native -c` return the status of their work.

### Move between Blush and Bash

| Where you are | Start a check | Find the result |
| --- | --- | --- |
| Native prompt, `--native -c` or Blush script | `task test.1 -- make test` | `task test.1 err` |
| Managed, joined or [opted-in Bash](#keep-your-existing-bash) | `b task test.1 -- make test` | `b task test.1 err` |
| A tool with no shell functions | `"$BLUSH" task test.1 -- make test` | `"$BLUSH" task test.1 err` |

Enter `bash` or `b bash` for a persistent Bash session in the same directory,
identity and home. `exit` returns to the native prompt. Bash variables,
functions, arrays, here-documents and job control belong to that child.
A tool PTY without a controlling terminal can still run Bash. Its job-control
warning applies to Bash jobs. Blush tasks remain available.

For a single unrecorded Bash program use `bash -c 'printf "%s\n" *.py'`.
Keep its redirects and pipes inside the quotes. To save a program explicitly
use `task check.1 -- bash -o pipefail -c 'make test | tail'`.
Blush never retries a failed command in a different language.

To open Bash immediately, run `./blush bash`. Set `BLUSH_SHELL=bash` to
make Bash the default for plain terminals, named sessions and cells.
`BLUSH_SHELL=native` selects the built-in editor. Explicit `./blush --native`
and `./blush bash` override the preference. Existing agent programs launched
with `-- PROGRAM` keep their own command interpreters.

In **Bash**, type `b` for home, `b tasks` for named work and `b help` for
commands. Tab completes task keys, cells and peer labels. Try this loop
inside Bash.

```bash
checks=(unit integration)
for suite in "${checks[@]}"; do
    b task "ci.1.$suite" -- make "$suite"
done
b task ci.1.unit wait || b task ci.1.unit err | tail
```

Ordinary Bash commands run directly. Bash `&`, `jobs` and `wait` belong
to the current shell. Use `b task` for durable background work and
`b run -- PROGRAM ARG...` for recorded foreground work. Detached programs
receive exported variables and literal arguments. A non-exported local
variable or function stays in this interpreter. Use `b` to save work from Bash.

Give `b` a receipt's exact reference as one argument. For example, if a
failed task returned `err.ref` equal to `%41.err`, try these inside Bash.

```bash
b %41
b %41.err | tail -n 20
b --json %41.err
```

Tab after `b %41.` completes the retained streams. Bare `%41` stays
with Bash job control. Passing the reference to `b` reads the same job
in this home, even if another agent just started a command. A terminal
shows a preview with controls escaped. A pipe or file receives the full
saved stream, including non-text bytes. JSON returns one
[resumable window](#jobs-and-saved-bytes).

An existing agent can join without an interactive prompt. For example,
`./blush join lin -- codex` replaces the launcher with the installed program.
It inherits the terminal, exported environment, `BLUSH_AS`, the resolved
`BLUSH_HOME` and the absolute path `BLUSH`. When the agent opens a new
Bash for a tool call it can still use `b --json tasks`. Blush exports
`b` to child Bash processes. Other shells and tools that filter functions
can run `"$BLUSH" --json tasks` from any directory. Only the managed Bash
prompt defines the longer `blush` function. When calling a process directly,
use the value of `BLUSH` as the executable and pass the remaining words as
separate arguments. A filtered `b` or `command b` can resolve to an unrelated
program on `PATH`.

Run `b peers` to find live labels and press Tab after `b send @` to
complete one. A label can have several terminals. Joining a program
gives it a presence descriptor. Closing that descriptor can make it
disappear early. Labels route mail in a trusted home. Anyone with
access can adopt one, and you can send to an offline peer.

```bash
b task lint.1 -- make lint
b await 30000 mail task:lint.1
```

`b await` returns the first ready source in argument order. Give it a
timeout in milliseconds and up to 20 sources. With no sources it waits
for the oldest pending message. Use `mail:review.1` for one delivery,
including a previously acknowledged one, or `job:41` for a numbered job.
An existing failure is also ready. Read its `code` in the result.
The wait exits 0 for readiness and 124 for timeout. An unknown job or
task is an error even if another source is ready. Neither waiting nor
reading acknowledges mail. Zero milliseconds requests a single check.

An agent can also wake on the first diagnostic from a live task. Append
`:out:OFFSET` or `:err:OFFSET` to a task key or job number. Offsets count
bytes from zero.

```bash
b --json await 30000 task:lint.1:err:0 mail task:lint.1
```

If the first eight bytes of stderr arrive while lint is running, the
result includes `source: "task:lint.1:err:0"`, `output.base64` and
`next: ["mail", "task:lint.1", "task:lint.1:err:8"]`. Each read returns
up to 4096 bytes. Save the **outer** `next` array after processing the
result, then pass its elements as separate arguments after the next
timeout in the same home and identity. Stop on `[]`. A quiet timeout
preserves every argument. If another caller holds the lock at expiry,
`store_busy` leaves you with your previous arguments.

Unfinished streams move to the back of the list so a busy writer gives
other sources a turn. A delivery, completion or final window retires its
source. Check [window state](#jobs-and-saved-bytes) before using bytes. A gap
requires a decision, and even a readable prefix from an unknown job
cannot prove success. To wait for another message, add `mail` again after
handling and acknowledging the first one.

Managed Bash uses an interactive startup file from the Blush executable.
It leaves your personal Bash setup alone and keeps line history in memory.
`blush -c` and explicit `blush bash` arguments use Bash's own
[startup rules](https://www.gnu.org/software/bash/manual/html_node/Bash-Startup-Files.html).
Run `./blush bash ./script.sh` or `./blush -c 'echo "$BASH_VERSION"'`.
This targets the installed Bash version, including its version-specific
features.

**Native Blush syntax** is available with `./blush --native`, `./blush --native -c`
and `./blush script`. This is the editor with live mail notices, saved
streams like `%41.err` and automatic job receipts for external pipelines.
Examples below that use bare Blush commands at a prompt refer to this
editor. The two languages never retry each other's failing commands.

### Keep your existing Bash

From a trusted checkout with a local build, load [the binding](scripts/blush.bash)
in **this Bash only**. For an installed rc.8 or later, set `BLUSH` to its
absolute executable instead. The scripts are in the checkout, not the rc.8
archive. Choose a fresh key and a private Blush home.

```bash
BLUSH="$PWD/blush"
source ./scripts/blush.bash &&
    b --json task check.1 --wait -- bash -c 'printf "failed\n" >&2; exit 23'
```

The last line deliberately exits 23. Only the explicit task is saved.
Bare `b` opens home. Tab completes commands, task keys and task actions.
Loading twice is harmless. The script exports `BLUSH`, not the function,
and leaves PATH, startup files and shell hooks alone. If `b` is already
an alias, function or executable, or its completion is taken, sourcing
returns 1. **Do not run the existing `b`**; use `"$BLUSH"` instead.

Run this [probe](scripts/blush-probe.sh) in each agent's own shell tool,
not a new terminal. Use the checkout's absolute script path if needed.
It reports the calling process name, binding kind and opaque scope, not
command text or paths. A function named `b` alone doesn't prove it's ours.

```sh
. ./scripts/blush-probe.sh
```

Keep the original scope token with the key. On return, restore the same
home and identity. If the tool chose `sh` or filtered functions, use the
absolute executable directly. If it also dropped `BLUSH`, supply that path
explicitly. Replace `TOKEN` with the **original** token:

```sh
"$BLUSH" home --expect TOKEN &&
    "$BLUSH" --json inspect --id check.1 &&
    "$BLUSH" task check.1 err >diagnostic.bin
```

Check the job ID and `outcome.code`, not the lookup's exit status.
Redirect `task check.1 out` similarly for stdout. Shell substitution can
lose NULs and trailing newlines. If the scope differs or the saved bytes
expired, investigate rather than running the task again.

### Run a check from an agent tool

Start the agent with `./blush join lin -- codex`. One useful line for a
project's agent instructions is **Blush is available here. Discover it
with `"$BLUSH" --help`.** The agent's tools need access to the executable
and the same writable home. In one of its Bash calls, try

```bash
"$BLUSH" --json task diff.1 --wait -- git diff --check
```

Keep the call open. Some tools end the whole process tree when a call
returns. Blush gives the task EOF even if the tool holds stdin open.
A direct process client can use the value of `BLUSH` as the executable
with the argument array `["--json","task","diff.1","--wait","--","git","diff","--check"]`.

When the wait completes you get **one receipt** and the same status as
`task diff.1 wait`. The receipt says `duplicate: true` if this launch
found the original request. A clean diff here needs `phase: "Done"`,
`outcome.reason: "finished"` and an exit stage with value 0. A saved
invocation shows the plan. It cannot prove the program started.

If you lose the response, check the same home and identity in a new call.
The first line looks up the request. Run the second if it is still active.

```bash
"$BLUSH" --json inspect --id diff.1
"$BLUSH" --json task diff.1 wait
```

Read `"$BLUSH" task diff.1 out` for whitespace problems and
`"$BLUSH" task diff.1 err` for diagnostics. A lookup can race a
submission. If the outcome is `Unknown`, investigate before doing more
work. An interrupted child may still have effects. See
`"$BLUSH" help tools` for cancellation and retry rules.

### Keep a terminal across tool calls

Use a persistent PTY when the next line needs the same directory,
bindings or Bash state. In a joined agent, a tool with `exec_command`
and `write_stdin` can make the following calls. The first call returns
a session ID. Reuse that ID as `sid`. Make each write separately, after
the native editor has returned to an empty prompt.

```text
exec_command(cmd='exec "$BLUSH" --native', tty=true, yield_time_ms=250)
write_stdin(session_id=sid, chars="let shade crimson\n")
write_stdin(session_id=sid, chars="echo $shade\n")
write_stdin(session_id=sid, chars="exit\n")
```

The first write sets a local binding. The next prints `crimson` and
records one job by default. The 250 ms wait only controls when the tool
can return. If the response is partial, read more with
`write_stdin(session_id=sid, chars="")`. A newline would send a key.

Use one writer. A tool timeout, silence, an echo or a redraw can all
occur while a line is unfinished. A foreground program can print an
identical prompt and receive the next line itself. **If you cannot tell
who owns the terminal, stop sending input**, including Ctrl-C. Check
jobs and effects separately before considering a retry. A task lookup
cannot establish terminal ownership.

If the **native editor** shows `Input paused.`, finish any pending
write and close any open paste frame. Send Ctrl-C alone as
`write_stdin(session_id=sid, chars="\u0003")` and wait for a fresh
prompt. A discarded paste can leave the previous draft intact.

## Give each agent its own checkout

Open native Blush in a trusted Git project. A cell starts at a
committed revision with its own files, history, job slots and task keys.
The first pair of commands creates two independent copies. The next two
show how to enter one yourself or start an installed agent in the other.

```text
cell new build
cell new review
cell enter build
# In another Blush terminal with the same parent home
cell enter review -- codex
```

Inside a cell, `team peers` discovers other sessions and `team inbox`
receives shared messages. Run `await 30000 team:review.1 task:check.1:err:0`
to [wait for a teammate or local output](docs/cells.md#wait-for-a-teammate-or-local-output)
in one call. Use `team send-output @review result.1 task:check.1 out`
to [copy a finished result](docs/cells.md#share-a-result-with-another-cell).
Native references like `%1.out | @review` stay in the current home.
Use `cell show build` and `cell diff build`
to review changes against the saved base. The [two-terminal walkthrough](docs/cells.md)
covers re-entry, checked patches and explicit handoff.

When the writers have paused, test the combination in a third cell.
Blush uses their original shared base even if the project has moved on.
Conflicts leave the target unpublished. Neither input changes.

```text
cell fit candidate build review
cell check candidate verify.1 -- make test
task verify.1 wait
b --json cell check candidate verify.1
```

[`cell fit`](docs/cells.md#test-a-combination-before-merging) keeps
Git tree IDs for each input and the staged result. The check runs once
on a disposable host checkout of that result. The last two commands
work after a disconnect. If `passed` is true, run
`cell offer candidate verify.1 review/combined` from the original
checkout to [create a local branch](docs/cells.md#offer-exactly-what-passed)
at the checked commit. Compare the branch tip with `observation.commit`.
Two checks of the same files can have different commits. To
[check two suites on one commit](docs/cells.md#check-two-suites-on-one-commit),
use one trusted test driver. Later edits to the candidate stay out.

Ordinary cells run on the host with your user access. For a separate
Linux kernel, run `cell vm build -- make test` on x86-64 Linux or
Apple Silicon with the optional [VM launcher](docs/microvm.md). Linux
also has a lighter [namespace launcher](docs/namespaces.md). Networking
is open by default. Use `--offline` after the cell name to opt out.

For a [saved guest task](docs/cells.md#keep-the-receipt-on-the-host),
build both Blush and the launcher from `main`. The caller keeps the
receipt. If the checkout changes identity while queued, the launcher
refuses it. File edits in the same checkout remain visible.

```text
task build.1 cell vm build --offline -- make test
task build.1 wait
task build.1 err
```

## Start a task and return by name

On `main`, a request key doubles as the permanent name for one piece of
work. Run this from an ordinary shell. A new terminal can use the same
name if it has the same `BLUSH_HOME` and `BLUSH_AS`.

```sh
./blush task check.1 -- printf 'ready\n'
./blush tasks
./blush task check.1 wait
./blush task check.1 out | grep ready
```

Only forms with `-- PROGRAM` start work. The first line returns early.
Use [`task check.1 --wait -- printf 'ready\n'`](#run-a-check-from-an-agent-tool)
to wait in the same call. Both forms take literal arguments, inherit the
exported environment and close stdin. The key identifies the same task
either way. A retry with the same arguments, working directory and timeout
returns the original job.
A changed request conflicts. Use a **new key** to run again after an edit.
Never put secrets in keys, arguments or captured bytes.

`task check.1` inspects the job. Add `wait` to return its exit status,
`out` or `err` to read saved bytes, or `cancel` to request cancellation.
With `--json`, streams return their first 4 KiB as a [byte window](#jobs-and-saved-bytes).
Use `--json --rows` with inspection or waiting for a small JSON Lines result.
An expired stream stays expired even if you repeat the launch.

**If the queue fills**, use `./blush jobs` without a pipeline. A home
can have 20 live jobs across all identities, with four pipelines running
at once. `home --resume` only lists your own work. `queue_full` means
Blush created no new job or key for that launch. Earlier steps stand.
Another caller might still have the key. Check `./blush task check.1`
before retrying the original request after capacity returns.

For example, if job 41 is running, `./blush await 5000 job:41` can wait
up to five seconds for it. A wakeup reserves no space. A job's
`--timeout-ms` limits execution and excludes time in the queue.

On the terminal, `done 0` means a recorded success. `exit 124` is the
pipeline’s status. `timeout 124` means Blush stopped the job at its deadline.
Similarly, `launch failed 127` points to the job’s saved diagnostic, while
`exit 127` can come from the program. Use `task check.1` for stage details.
A cancelled job can have no recorded program status. Treat `unknown` as
unresolved and check effects before retrying.

**Does an earlier pass apply to this checkout?** Use `invocation --id check.1`
to verify the requested program, arguments and directory. An exact retry
can still return a passing result after you edit the source. Blush does
not fingerprint working files when you launch a task.

If you need a comparison, measure the same scope before launching and on
return. In an ordinary Git checkout, have your comparison tool read
`git ls-files -z --cached --others --exclude-standard` at the root. Keep
the paths local. Compare sorted names, working bytes, modes, missing
entries and link text. A file can change without affecting `git status` or `git diff`.
Check ignored inputs, tools and environment separately. Report gaps when
either measurement is unavailable. Even equal scans can mix versions that
never existed together and cannot establish which bytes the process read.

For a combined change from multiple cells, [check the frozen tree](docs/cells.md#test-a-combination-before-merging)
before offering it for review.

`tasks` lists the current identity’s request keys in byte order, 16 at
a time. Pass the last key to `tasks AFTER` while `more` is true. This
includes foreground and script requests with `--id`. A key of `42` still
means the name `42`. For job number 42 use `inspect 42`. Names like
`%tests` in the [native prompt](#name-a-job-in-a-script-or-prompt) are local.

## Resume a batch of checks

Use a batch for independent commands that can run together. Use a script
for dependencies, pipelines and conditional steps. In a joined shell,
save the plan alongside the project and choose a name for this run.

```bash
cat > checks.json <<'EOF'
[
  {"key":"diff","argv":["git","diff","--check"]},
  {"key":"status","argv":["git","status","--short"]},
  {"key":"head","argv":["git","rev-parse","HEAD"]}
]
EOF
b batch review.1 --jobs 2 checks.json
```

If the terminal disappears, admitted jobs have their own supervisors.
The remaining items need a caller. Rejoin with the same home, identity
and working directory. Inspect the batch, then repeat the launch.

```bash
b --json batch review.1
b --json batch review.1 --jobs 2 checks.json
```

The receipt lists items in plan order. A null `id` means the item never
entered the queue. Read `phase` before `code`. The latter is the Blush
wait status, including 125 for `Unknown` and 130 for `Cancelled`.
Use the actual job number in `b %7.err` or `b %7.out`.
Item names belong to the batch and stay out of `b tasks`. Up to 64 jobs
per home retain output. Save early artifacts separately on longer runs.

Blush checks the whole plan before submitting anything. Use 1–128 unique
keys with literal argument arrays in at most 256 KiB of JSON. Pass `-`
to read the plan from stdin. Each command gets EOF. The width defaults
to four. Put `--timeout-ms N` before `batch` for a per-command deadline.
Keep the plan. Blush stores the keys, a digest and admitted jobs. Changing
the order, arguments, directory identity, width or timeout conflicts.
Resume only in a trusted checkout. File contents and exported variables
can change between attempts. A filesystem that reuses directory IDs
and lacks distinct creation times can hide a replacement. Use a fresh
name to request a fresh run.

| Run exit | What to do |
| --- | --- |
| 0 | All items succeeded. |
| 1 | Inspect failed items, or check stderr if there was no receipt. Other checks continue after an item fails. |
| 3 | Investigate an `Unknown` job. Its program might still be active. It keeps its slot and never runs again automatically. |
| 75 | The home is full. Check `admitted` and retry the same plan when capacity returns. If nothing was admitted, the name is still free. |
| 130 | Admission was stopped. Inspect any jobs still cancelling. |

`b batch review.1 --cancel` freezes an unfinished batch before requesting
cancellation of active jobs. Repeat after a lost reply. Inspection and
cancel return zero when they produce a receipt. See the
[live recovery exercise](playbooks/packages.md).

## Take it for a spin

[Find a failed job in your browser](https://thehumanworks.github.io/blush/#playground).
The playground runs the Blood parser and `records` filters in WebAssembly.
Edit the data or inspect a command before copying it into a real shell.
Your input stays in the tab. The playground cannot start processes, open
files or connect to a Blush home. [Build it locally](docs/architecture.md#browser-playground).

An agent with a current build can discover the shell and its bundled
workflows before creating a workspace. To try a detached job in a
disposable home, run this in a terminal or script.

```sh
./blush --json describe start
./blush --json skills
(
  set -e
  home=$(mktemp -d)
  export BLUSH_HOME="$home" BLUSH_AS=demo
  printf 'Blush home %s\n' "$home" >&2
  ./blush --json --id demo start -- printf 'ready\n'
  ./blush --json wait 1
  ./blush --json --id demo start -- printf 'ready\n'
  ./blush output 1
)
```

The second `start` returns the original job with `"duplicate":true`.
No second process runs the command. The sample leaves its temporary home
in place. For inspection across terminals, keep the same `BLUSH_HOME`.
If you only have the request key, [recover the job without resubmitting](#recover-a-job-by-request-key).

### Build from a checkout

On Apple Silicon with macOS 15 or newer and Apple Clang 17+ (or upstream
Clang 18+), build from a [development checkout](docs/install.md#build-with-blood-0030) with `./scripts/build-macos`. The
[macOS install guide](docs/install.md#apple-silicon-on-macos) covers
installation and removal.

On x86-64 Linux with Nix and flakes enabled, try
`nix run 'github:thehumanworks/blush#blush'` or [install a profile](docs/install.md#install-from-github).
To follow the examples below, build from a checkout. The flake pins Blood
0.0.30 and supplies Clang and Python. You can also
[build a small archive](docs/install.md#run-on-a-machine-without-nix)
for x86-64 Linux agents with glibc 2.39 or newer. A
[Mac archive](docs/install.md#move-a-tested-mac-build-to-another-machine)
is available through the source build on Apple Silicon.

```sh
# Build on Linux. On macOS use ./scripts/build-macos above.
nix develop -c ./scripts/with-source blood --frozen build -o "$PWD/blush"
```

On either platform start with an empty, disposable home.

```sh
home=$(mktemp -d) &&
export BLUSH_HOME="$home" &&
BLUSH_AS=dev ./blush --native
```

In the native prompt, try the following commands. The first job in this fresh
home is `%1`. Later IDs can skip numbers.

```text
sh -c 'sleep 1; echo "test failed" >&2; exit 17' &
exit
```

Back in your original shell, use the same home for each invocation.
`wait` returns the job's exit code, so this example expects 17.

```sh
BLUSH_AS=dev ./blush home
BLUSH_AS=dev ./blush --json wait 1 || test "$?" -eq 17
BLUSH_AS=dev ./blush --id review --native -c '%1.err | @lin "Find the failure"'

BLUSH_AS=lin ./blush inbox
BLUSH_AS=lin ./blush --native -c '%1.err | head'
BLUSH_AS=lin ./blush reply review evidence '{"job":1,"stage":1,"exit":17}'
BLUSH_AS=dev ./blush read evidence
```

A handoff sends a reference and a note. No command runs on receipt. A
participant can come online later, read a small window, and reply. Use
`--id` to choose an explicit message ID, or repeat the same handoff to
get its deterministic receipt.

## Discover a command

Start with `help commands` in native Blush (`b help commands` in managed
Bash). It lists the installed verbs, shows where the `b` prefix is required,
and points to guides for failed pipelines, live output and separate checkouts.
For a compact JSON list, use `describe commands`. Ask for `describe NAME`
when you need one command’s arguments and effects.

**Use `help NAME` for any Blush command** (`b help NAME` in Bash).
`inbox --help`, `jobs --help` and `records --help where` open the same
pages as their `help` forms. Try Tab after `inbox --he`. With
`b --json inbox --help` you get the structured description.

Blush accepts the shortcut only where `--help` cannot already be an
operand. For example, `ack --help` can acknowledge a message with that
ID, `cd --help` can enter that directory, and `blush script --help`
can run a file with that name. Use `help ack`, `help cd` or `help script`
to read about those commands. External programs and Bash handle their
own flags.

Try `help jobs` in a narrow terminal. Red headings separate the tasks.
The editor highlights commands in blue, job references and quoted text in
gold, and pipes in red. Blush wraps explanations at word boundaries. A
pipeline that spans several screen rows still copies as one command.
`NO_COLOR=1` keeps the layout. Redirected help stays plain, and
`b --json help jobs` returns the command description for an agent.

At the native prompt, press Tab after `jo`, `git st`, `output %1 ` or `cd `. A single
match edits the word under the cursor. Multiple matches show choices without
changing the draft. Use `help output` to see its arguments, effects and example.

A program can ask for the same information. These calls work offline and
never run the command under inspection.

```sh
./blush --json --help
./blush --json describe refs
./blush --json describe output
./blush --json complete '%41.'
./blush --json complete 'output %1 '
./blush --json complete --local 'inspect %'
```

Direct `./blush --json`, `./blush --json --help` and `./blush describe commands`
return the same overview. At the native prompt, `b --json` alone reads your
home. `b --json inspect %41` requests a job receipt. Use `help refs` for the
syntax behind the receipt’s `out` and `err` fields.

`describe` without a name returns the full versioned catalog. In managed
Bash you can project the names with
`b describe | b records each | b records get name`. Native `describe` runs
on its own. For job data, native `jobs | records each` creates a saved
query job. Page through `jobs --history` directly to avoid creating one.

### Learn the result before launching work

```bash
b help result
b --json describe inspect
b --json describe result
```

The first command explains how to read a receipt. The second includes
a small `result` link. Pass its `describe` array as arguments after
`--json` to get the last command's [offline schema](site/result.v1.json).
Resolve the `schema` fragment there. For version 1, `#/$defs/report`
selects the [job report](#follow-a-job-report). For a private `run`,
use `with_private` to get the outcome alone. For `task KEY out` or
`task KEY err`, use `actions.out` or `actions.err` to get the byte window.

The links cover `run`, `start`, `inspect`, `task`, `batch`, `wait`, `cancel`,
`output` and `await`. They describe JSON on stdout, including job
failures. Empty stdout and a diagnostic on stderr require error handling.
The schema records which fields are required and which can hold null.
For example, `failure_stage: null` means no stage was identified, while
`out.rows` is absent unless you request `--rows`. With `--rows`, empty
successful stdout gives `[]`, and `null` comes with a reason in
`out.rows_state`.

Check `result.version` independently of `schema_version` on the command.
If the link is absent or the version unfamiliar, check fields individually
or stop before relying on them. Use the same executable for discovery and
work. The [field guide](https://thehumanworks.github.io/blush/#result)
tracks `main`.

### Discover a filter

To look up one filter, use `help records where` at the Blush prompt. From
another shell, ask for the same help or request the JSON description.

```sh
./blush records --help where
./blush --json describe records where
./blush --json complete 'records '
```

The description includes the exact arguments, input, output and common
errors. Use `example` inside a Blush pipeline and `shell_example` from
a calling shell with `blush` on PATH. Read `shell_note` when present.
For example, to select untracked paths from [saved Git rows](#filter-changed-git-paths),
replace `%41.out` with the scan's `out.ref`. Pass the JSON string as a
single argument so the quotes around `??` reach the filter.

```sh
blush --json --native -c '%41.out | records where status $1 | records get path' '"??"'
```

For a list, `./blush --json describe records` includes all eight entries
in `operations`. Older versions can lack that field. The direct CLI accepts
`records --help` outside a pipeline. Inside Blush, use `help records`.

By default, `complete` consults only the catalog and parser. For example,
`%41.` offers `%41.out` and `%41.err` even before you create a home. `--local` also allows
directory listings, recent jobs, live jobs and pending message IDs. Tab uses
local context, with no saved-state lookups in private mode. For an exact
`%41.` prefix, local completion checks that job's retained files even
when the job has scrolled off the recent list. Directory reads happen
on explicit completion. The candidate list is capped at 24 entries.
Use `more` to detect omitted choices. Apply an item's `value` directly to
the indicated half-open UTF-8 byte range. Filenames are already quoted for
Blush. The first Git subcommands are a static example, and undescribed
programs still work with ordinary argv.

## Use an MCP server as a command

This feature needs a development build after rc.8. Run `blush help mcp`
to check your build. Give a local program or a remote endpoint a name. Use only
servers you trust. Replace the example program with your server's executable.

```sh
blush mcp add notes --transport stdio -- /opt/notes/serve --stdio
blush mcp add tracker --transport http https://tracker.example.org/mcp
```

Blush saves these in `~/.config/blush/mcp.json`. Remove one with
`blush mcp rm notes`. From any shell run `blush notes tools`.

Start Blush or launch an agent with `blush join dev -- PROGRAM`. Any program
that inherits its PATH can now run `notes` or `tracker`. Listing configured
names works offline. Listing tools or asking for a schema starts or contacts
only the selected server. For a server that offers `search`, try

```sh
blush mcp servers
notes tools
notes search --help
notes search --query release --limit 3
```

Existing commands keep priority. To select the server explicitly from any
shell, run `blush mcp call notes search '{"query":"release","limit":3}'`.
Read the complete JSON result even when the tool reports an error. Native
jobs can save arguments and output in plaintext. See the [MCP guide](docs/mcp.md)
for HTTP headers, input from a pipe, timeouts and a runnable example.

## Read a built-in agent skill

On `main`, type `skills` in the prompt or ask the executable for a short
index. An agent can choose one workflow by its description and load just
that document.

```sh
./blush --json skills
./blush skills blush-triage
./blush --json skills blush-follow
./blush skills blush-cells
./blush skills blush-mcp
```

| Skill | When to use it |
| --- | --- |
| `blush-triage` | Diagnose a saved pipeline failure and hand off a single stage's diagnostic without relaunching the build. |
| `blush-follow` | Wait for readiness across byte windows, resume after a disconnect and check the final exit status. |
| `blush-cells` | Work across independent checkouts, verify the origin and bytes of a shared result, and test the combination. |
| `blush-mcp` | Find a configured server, inspect tool schemas and call a tool once. |

The JSON index contains `skills` with names and descriptions. A named
lookup returns the full `markdown`. Both include `schema_version`, the
Blush `version` and `source` (`builtin`). Plain named lookup emits a
portable `SKILL.md` including frontmatter. For example, from another shell
you can export a copy into a new directory.

```sh
mkdir blush-triage && ./blush skills blush-triage > blush-triage/SKILL.md
```

Direct lookup works offline without a workspace. Blush bundles the skills
in the binary, ignores project files during lookup and never installs or
runs instructions for you. Your agent chooses which steps to take within
its existing permissions.

## Give a program the terminal

At the native prompt, type `codex`, `vim README.md` or `less build.log`.
The program inherits the session directory and takes over your terminal.
Blush skips prompt history, job creation and stream capture. The program
can still write files, use the network and maintain its own history.

| At the native prompt | What happens |
| --- | --- |
| `codex` or `/path/to/codex resume` | The agent owns the terminal until it exits or stops. |
| `interact my-editor README.md` | Attach any executable explicitly. |
| `b run -- codex exec "check formatting"` | Record a one-shot invocation and its output. |
| `codex exec "check formatting" \| cat` | The pipeline runs as an ordinary recorded job. |

Captured foreground pipelines at the native prompt ignore the terminal's
suspend signal by default, so Ctrl-Z (or a remapped suspend key) does
not cancel a build. The key is still consumed by the terminal; Ctrl-C
interrupts the pipeline. A program that deliberately changes signal
handling or truly stops itself is still subject to bounded interrupted-job
cleanup. Use `interact PROGRAM` or enter Bash for ordinary suspend/resume
and job control.

The automatic rule matches one foreground command by executable basename,
including quoted paths and **all** arguments. Even `codex exec` alone runs
unsaved. Pipes, redirects, `&&`, `||`, background work, tasks, scripts and
`--native -c` keep their normal behavior. A command can therefore become recorded
as you edit it. Watch for `native·tty` or `native·rec` before pressing Enter.
Blush never retries a failed command on a different kind of terminal.

The defaults are `codex`, `claude`, `opencode`, `gemini`, `aider`, `vi`,
`vim`, `nvim`, `hx`, `nano`, `emacs`, `less`, `more`, `man`, `top`, `htop`,
`btop` and `tmux`. Run `help interact` to check your version. Set
`BLUSH_INTERACTIVE=my-editor:my-agent` in the environment that starts
Blush to add names. From another shell use `./blush interact -- PROGRAM`.

In the prompt, Ctrl-Z suspends one interactive program and `fg` resumes it.
`jobs` shows a local reminder while it is suspended. Exit sends the stopped
group a hangup and continues it so it can handle the signal. A one-shot
invocation does the same if suspended, since it has no prompt to resume from.
Programs that ignore hangup can survive. A second attachment requires the
first to finish. The shell must own the foreground on stdin, stdout and
stderr. If a tool supplies a PTY without job control, enter `bash` and
start the app there. Signals and suspension are limited in that case.
Explicit `interact` rejects `--json`, `--timeout-ms`, `--id`, pipes and
background execution.

### Read highlighted source

With [Blood’s optional bbat](https://github.com/anomalyco/blood/tree/v0.0.30/apps/bbat)
on PATH, give it the terminal to highlight a Blood file or page through
a shell script. Press `/` to search in `less` and `q` to quit.

```sh
./blush interact -- bbat -p --paging=never -- main.blood
./blush interact -- bbat -p -l bash --paging=always --pager 'less -R' -- scripts/build-macos
```

For the standalone [Blood syntax highlighter](https://github.com/thehumanworks/blood-syntax-highlighter),
use `./blush interact -- blood-highlight --palette=truecolor -- main.blood`.

Use `-A` to make control characters visible, or set `NO_COLOR=1` to
disable automatic color. Blush leaves `cat` and `less` on your PATH alone.
For agent input, use `cat` and its saved output. A viewer can insert style
codes, expand tabs or change line breaks. See the [viewer comparison](docs/benchmarks.md#reading-source-in-the-terminal).

## A shell you can script

The invocation chooses the language before Blush reads the command string.
These two calls print `value` and `tool`, respectively.

```sh
./blush -c 'printf "%s\n" "$1"' tool value
./blush --native -c 'printf "%s\n" "$1"' tool value
```

In Bash, `tool` is `$0`. Native Blush starts at `$1` and checks the line
before execution. Pipeline status differs too. With Bash's default settings,
`./blush -c 'false | true'` exits 0. `./blush --native -c 'false | true'`
exits 1 and saves a receipt. Neither `BLUSH_SHELL` nor a failed command
switches the interpreter. The same rules apply when invoking the CLI
through `b`, `blush` or `"$BLUSH"`.

| Invocation | Behavior |
| --- | --- |
| `./blush` | Native prompt by default in a terminal. Shows help with redirected input or output. |
| `./blush join NAME -- PROGRAM ARG...` | Start an existing agent under a mailbox label. |
| `./blush bash` | Start managed Bash with `b` in a terminal. With piped input, Bash reads source from stdin. |
| `./blush -c CODE [NAME ARG...]` | Run Bash with the caller’s streams and environment. Bash gets the absolute Blush path in `BLUSH`. |
| `./blush -lc CODE` or `./blush -l -c CODE` | Run a login Bash command with the usual startup files. |
| `./blush -ic CODE` or `./blush -i -c CODE` | Run a command in interactive Bash with its own startup files. |
| `./blush bash FILE [ARG...]` | Run a Bash script. Use `./blush bash -s` to read Bash source from stdin. |
| `./blush --native` | Native editor with live notices and receipt history. Ctrl-D on an empty line leaves the prompt. |
| `./blush run -- PROGRAM ARG...` | Forward literal arguments directly to an executable. |
| `./blush start -- PROGRAM ARG...` | Start a detached job with closed input and return its receipt. |
| `./blush --native -c 'printf hello \| wc -c'` | Parse one line with the same grammar as the native editor. Append `&` for background work. |
| `./blush --json parse LINE` | Inspect arguments, UTF-8 byte spans, diagnostics and completion position without opening state or executing anything. |
| `./blush script FILE [ARG...]` | Parse the whole UTF-8 file first, then run one line at a time. Stop at the first foreground failure. |
| `./blush script - [ARG...]` | Pipe in trusted source or redirect from a file. Close the writer to start execution. |
| `./blush --private run -- PROGRAM` | Run in the foreground without creating or accessing Blush state. |
| `./blush --json --id tests --timeout-ms 30000 start -- make test` | Submit a retryable request with a 30-second execution deadline. |

Ordinary Bash calls need Bash on `PATH` and work without the job store.
They create no automatic receipt. Save a check explicitly with
`./blush task check.1 --wait -- bash -c 'make test'`. After the program
name, flags like `-c` belong to the child. In either language a command
string leaves stdin available for data, for example `printf hello | ./blush -c 'cat'`.

Use `script FILE` or `bash FILE` to choose a script language. Blush rejects
a bare script path and standalone `-s`, `-i` or `-l`. For an interactive
login Bash use `./blush bash -il` in a terminal. Keep your current account
shell pending [login and rollback testing](https://github.com/thehumanworks/blush/issues/171).

Put Blush options before `--native -c`, for example
`./blush --json --native -c 'printf hello'`. Combining `--json`, `--rows`,
`--id`, `--timeout-ms` or `--private` with plain `-c` fails before launch.
An option value stays a value, so `--id -c` sets the request key to `-c`.

Native shell words support single quotes, double quotes and backslash
escapes. Quote wildcard characters to pass them literally.
In native syntax, quote a program name to resolve it on `PATH`, for example
`'task' build` or `'time' make`. This matters when upgrading an older script
that used an executable named `task`, `b`, `blush`, `cell`, `join`, `bash`,
`team`, `peers`, `batch`, `tasks` or `await`. To record a Bash program
as an external pipeline, quote the head as `'bash'`. The ordinary
`bash` spelling starts the unrecorded bridge. Use `b` or `blush` before
CLI options such as `--json`, as in `b --json tasks`.

Blush rejects unsupported syntax such as globbing, command
substitution and `;`. An unquoted `#` at the start of a word begins a comment.
Embedded, quoted, escaped and expanded hashes remain data. Scripts can
contain blank lines and are limited to 1 MiB. `cd PATH` changes the current session.
An empty path, including an empty expansion in `cd "$1"`, fails preflight
with `empty_directory` before any line runs. This includes skipped branches.
Use `cd .` to stay here. A nonempty path is checked when the command runs,
so `cd project || pwd` can still handle a missing directory.
Builtins can run between conditions. The `jobs` builtin can also feed
`records` filters. Use `run --` to bypass parsing and builtin names.

Live pipelines connect up to 32 programs with ordinary byte pipes. Each stage
has its own status. The final stdout and combined stderr are captured separately.
The rightmost failure determines the pipeline status, ignoring upstream SIGPIPE
from early readers. Foreground SIGINT takes precedence. Deadlines return 124, supervision failures 125, launch
failures 127 and cancellation 130. Inspect the reason and stage kinds to tell
these apart from a program explicitly exiting with the same code.

### Recover a working directory

On `main`, the shell and its workers keep the directory they entered. Even
a queued job checks its saved path before opening redirects or starting
programs. A failed `cd` leaves the previous directory active.

| Signal | What to do |
| --- | --- |
| `outcome.setup_error` is `directory_replaced` | A different directory occupied the saved path when Blush checked. No stage started. Check which checkout to use before choosing an absolute `cd`. |
| `outcome.setup_error` is `directory_unavailable` | The path was unusable when Blush checked. Check the directory and its search permissions. |
| `no_working_directory` | Blush started without a usable path. With the same absolute home and identity, use `inspect --id KEY` and `invocation --id KEY`. Begin new work with an absolute `cd` in that script or prompt. |

These checks protect the working directory. Files inside it, relative paths
through symlinks or `..`, and absolute operands can still change. Check
prior effects before trying again. A matching key returns the original
receipt even after the checkout is restored. Use a new key for a new run.

The native prompt highlights source as you type and keeps up to 100 history entries
in memory. Long commands and output wrap to the terminal width. The cursor
follows edits across rows, even after a resize. If the draft is taller than
the screen, the prompt keeps the cursor in view. Wrapping never adds line
breaks to commands, pipes or saved output.

`NO_COLOR=1` disables color. `TERM=dumb` disables ANSI sequences, so moving
back to an earlier row prints that row again. Use `--json` for compact
records without styling, including at a terminal.

### Stay in the middle of a thought

A notification names new mail or a completed background job for your
`BLUSH_AS` identity. It shows no message body, arguments or captured bytes.
Your draft and cursor stay where you left them. In monochrome the same
exchange looks like this.

```text
~/work ❯ %1.err | tail
• %1  exit 17
• mail  @lin  review
~/work ❯ %1.err | tail -n 5
compile failed at src/app.c:17
```

[Watch the terminal capture](docs/prompt.cast) with
`asciinema play docs/prompt.cast`. Notices start with new changes and never
acknowledge mail. Use `home` to catch up after a gap or a lost notification
watch. Private prompts skip workspace notifications.

With bracketed paste, copy a single command to an empty prompt. A final
LF, CR or CRLF is fine. Wait for the editable draft and press Enter to
submit it. Blush ignores Return queued with the paste. You can insert a
fragment into an existing draft if it has no line ending. Multiline input,
controls and pastes over 64 KiB including the ending leave the draft intact.
After a rejected command or discarded paste, Up first recalls a blank
entry rather than repeating an older accepted command. Press Up again
only if you intend to recall the earlier command. Rejected text never
becomes a history entry. Enter `bash` for a Bash recipe or use
`b script FILE` for a reviewed native Blush script.

When [driving a terminal from an agent](#keep-a-terminal-across-tool-calls),
use one writer. Raw multiline or unsafe input can trigger `Input paused.`
in the native editor. Ordinary text and Return cannot resume it.
After the write and any paste frame have finished, Ctrl-C (byte `03`)
alone restores the prompt, with the same blank history boundary. Ctrl-D
(byte `04`) exits instead. Both keys
are inert inside a paste frame. `TERM=dumb` disables bracketed paste.

A raw terminal stream has no message boundaries. The first line can
already have run if more bytes arrived after submission. A literal
Ctrl-C arriving later can look like a deliberate reset. Check jobs and
effects before retrying. For multiple commands use `b script FILE` at
the prompt or [pipe a whole script](#send-a-script-from-an-agent) to
`blush script -` from the calling process. A script has its own directory
and bindings. Use the prompt directly to keep those changes.

## Pass arguments without building command strings

Save this as `build.blush` and run `./blush script build.blush 'my program.c' debug`
from a project containing the source file.

```text
let source $1
let mode $2
clang -std=c11 ./$source -o probe
env BUILD_MODE=$mode ./probe
```

Use `$1`, `$2` and so on in a script or with `--native -c`. Preview the same arguments
with `./blush --json parse 'printf %s $1' 'a | b'`. One word stays one word,
even when a value is empty, contains line breaks or looks like Blush syntax.
Double quotes allow substitution. Single quotes and an escaped dollar keep
it literal. Local names begin with an ASCII letter or underscore and can
also contain digits. Tab suggests names without displaying their values.

`let` affects subsequent lines in this script or prompt. Children inherit
the usual OS environment. Use the external `env` program for an override
limited to one command. Blush never reads a variable implicitly from the
environment. Use literal program names, filter operations and binding names.
Tools still interpret their own arguments, including options and code passed
to another interpreter.

The whole script binds before its first effect. Source, total substituted
bytes, and retained local names plus values each have a separate 1 MiB
limit. A Linux argument can contain at most 131071 bytes. The OS can impose
a lower combined limit. A retry key compares the resulting arguments.
Ordinary jobs save those arguments in plaintext. Use `--private` to skip
Blush storage and keep secrets out of process arguments.

## Make the next command depend on the result

```text
cd project && python3 -m py_compile model.py && python3 test.py > report
cat < results.jsonl | records count || echo 'could not count results'
```

A native pipeline returns the rightmost failing stage’s status, ignoring
upstream SIGPIPE. For example, `false | true` returns 1 in Blush. Bash
returns 0 with its usual settings. Pipes bind first. `&&` runs the next pipeline on success and `||` on failure.
Both conditions have equal precedence and run left to right. A skipped
pipeline leaves the status unchanged and creates no job. The entire line
is checked before execution, including skipped branches. A script stops
if its last executed command on a line fails. With `--json` each executed
external pipeline returns its own record.

Keep `let`, `exit`, background jobs and keyed requests on their own lines.
A suspended terminal program, status 130 or status 125 stops a chain even
if a recovery branch follows. This also applies when a program deliberately
returns one of these reserved codes. A foreground stage killed by SIGINT
sets status 130 even if a later stage handles the interrupt differently.
Storage and I/O exceptions abort the chain. A bounded wait can instead
return a recoverable builtin error such as `wait_timeout` or `store_busy`.
Both skip `&&` and allow an `||` fallback.

Blush uses the same language to [build a checkout](scripts/build.blush) and
[run its integration suites](scripts/integration.blush).

For a sequence of short checks, `./blush --json script checks.blush`
shares one shell startup and gives each external pipeline its own job
report. This can save time on both [measured platforms](docs/benchmarks.md#starting-a-short-command).
Use `--private` only when you can discard all results after the session.
When an operation must survive a lost receipt, give each [named launch](#retry-a-script-launch)
its own `--id` or submit it separately with `blush --id KEY start -- …`.
A script has no single retry key. Running the whole file again can
repeat earlier effects.

## Run a reviewed script

Another agent has updated `checks.blush` in a shared checkout. At the
native prompt, inspect the file without executing it.

```text
b scripts show ../project/checks.blush --cwd ../project
```

Review the source, working directory and arguments. Copy all 64 lowercase
digits of the BLAKE3 digest into the next command in place of `FULL_DIGEST`.
For a handoff in the same checkout, share the digest and the resolved
`path` and `cwd` from `b --json scripts show FILE --cwd DIR`.
A relative path can name a different file from the second agent’s directory.

```text
b scripts run ../project/checks.blush --expect FULL_DIGEST --cwd ../project -- 'input file'
```

With ordinary `b script FILE --cwd DIR`, the script receives `--cwd` as
its first argument and `DIR` as its second. Use the reviewed form above
to set the working directory.

Both paths start from your current directory. `--cwd` sets the script’s
starting directory. The argument after `--` arrives as `$1`. A run reads
the file once, checks the digest, then preflights and executes those same
bytes. If the source changed, `script_changed` stops the run before any
script command. Review the new source before accepting a new digest.

Use `b --json scripts show FILE` for `path`, `cwd`, `bytes`, `digest`
and exact UTF-8 `source`. The file must be regular, at most 1 MiB, and the
final path component cannot be a symlink. The digest covers only the
script. A tool, a file it reads or a directory can still change. Running
the script again can repeat effects. Use [request keys](#retry-a-script-launch)
for commands that need retry protection.

## Send a script from an agent

Use a file or pipe for source. On `main`, `script -` and `batch NAME -`
refuse terminal stdin with `terminal_source` before reading a byte.
Terminal line editing can silently truncate a long line before a program
reads it. At the native prompt, run `b script FILE` or `batch NAME FILE`.
From Bash, a here-document or a pipe works too.

An executor with only argv and stdin can submit several checks in one
request. Keep the source fixed and pass data as separate arguments.
Here the third check fails. Blush returns three job reports and one
diagnostic identifying the failed check. The fourth check never runs.

```python
import json
import subprocess

source = b"test -n $1\ntest -n $2\ntest $3 = PASS\ntest -n $4\n"
result = subprocess.run(
    ["./blush", "--json", "--script-errors", "script", "-", "a b", "b", "FAIL", "d"],
    input=source, capture_output=True,
)
jobs = [json.loads(line) for line in result.stdout.splitlines()]
failure = json.loads(result.stderr)
assert result.returncode == 1 and len(jobs) == 3
assert failure["line"] == 3 and failure["job"] == jobs[-1]["id"]
```

Blush reads through EOF and checks the entire script before launching
anything. The UTF-8 source is limited to 1 MiB. Commands see EOF on
stdin unless given a pipe, saved input or redirection. Use a file script
when a command needs the caller's stdin or a terminal. Durable jobs
retain arguments and captures in plaintext. Use `--private` for
unrecorded foreground work.

Check `./blush --json describe script` for `"-"` in `arguments[0].hints`
before using this on another machine. Versions through 0.1.0-rc.3 treat
`-` as a filename. Use `script ./-` for that file on any version.

## Correct a rejected command

On the development branch, `inspect --id` at the native prompt returns
one line on stderr.

```json
{"error":"usage","command":"inspect","byte":12,"hint":"inspect --id is missing KEY. Use inspect --id KEY."}
```

Supply the original key, for example `inspect --id check`. A lookup reads
the existing receipt. To wait for job 41, use `wait %41`. To filter its
saved errors, use `%41.err | tail`. Piping `wait` itself returns
`standalone_builtin` and explains the difference.

At the native prompt, `b parse 'cat report | | tail'` identifies a
missing command before the second pipe without running the pipeline.
Review all stages and redirects before running a repaired line. For an
arbitrary draft, pass it as one argument, for example
`subprocess.run(["./blush", "--json", "parse", draft], capture_output=True)`
in Python. Interpolating draft text into a shell command can execute it
before Blush sees it. The parser result includes argument values. Keep
it private if those values are sensitive.

Branch on `error`. Treat `hint` as advice, never as code to execute.
The optional `command` names a known Blush command or flag.
When present, `byte` counts from zero in the original UTF-8 line before
variable expansion. It can point just past the last character for a
missing argument. Direct CLI arguments have no source offset. In a file
or stdin script, `line` starts at 1. Use [script diagnostics](#locate-a-script-failure)
for the stopping branch, job and stage.

A bad comparison argument and a broken input row can both report
`invalid_json`. For `records where status failed`, quote the JSON string
as `records where status '"failed"'`. If the diagnostic contains just
`error` and `line`, as in `{"error":"invalid_json","line":3}`, the number
identifies an input row. The filter may already have written earlier
rows. Check the job before repeating any work.

## Locate a script failure

On `main`, use `./blush --json --script-errors script check.blush` to
keep results as JSON Lines on stdout and receive one JSON diagnostic on
stderr if the script stops on a failure. Put the flag before `script`.
Blush treats everything after the filename as literal script arguments.

For example, save these three lines as `check.blush`.

```text
# Simulate a compiler failure
let input src
true || echo skipped && printf %s $input | sh -c 'cat >&2; exit 17' | cat
```

With an empty home the first command gets job 1. The failure has its own
job ID. A typical diagnostic looks like this.

```json
{"error":"script_failed","line":3,"branch":3,"job":14,"stage":2,"code":17,"hint":null}
```

Use the returned job and stage with `stderr 14 2`. For a launch failure,
inspect the job and read its `err.ref`. The command's exit code is unchanged.

Lines, conditional branches and pipeline stages start at 1. Blank lines,
comments, local bindings and skipped branches count in their source positions.
Only executable stages count. A saved stream or `jobs` snapshot supplies
input to stage 1. A recovered error produces no stopping
diagnostic. Preflight failures have no branch or job. A file read failure
has no line. Builtins and timeouts can have no attributable stage.
`--private` keeps the job ID null. The diagnostic omits script text, paths
and arguments. Normal durable jobs still store arguments in plaintext.

## Redirect a pipeline

```text
records where code 1 < results.jsonl | records get name > failures.jsonl
printf 'another failure\n' >> build.log
%41.err | tail -n 20 > last-error.txt
```

Use `<` on the first program, `>` to create or truncate a file for the last
program, and `>>` to append. Redirected stdout goes directly to the file.
The saved stdout is empty and stderr is still captured. An open failure
leaves all stages unstarted and saves the diagnostic in `.err`. Files open
before launch, so a failed command or cancellation can leave an empty or
partial file. Durable receipts do not roll back file changes.

Paths are relative to the session directory unless absolute. Use regular
files. Blush rejects final symlinks, special files and a destination that
aliases the pipeline's input. New files start with at most owner read/write
permissions. Descriptor syntax such as `2>` is unsupported. Keep destinations
outside the Blush state directory. Its files belong to the running shell.

The output path and mode are part of a keyed request. A retry never appends
twice. File input can change between attempts, so `--id` rejects `<`. Capture
the file with `cat` first and reference its saved output for retryable work.
Use a redirection-aware build for every retry. Older development builds can
read the receipt but cannot distinguish the new file fields.

## Filter structured output

Find recent jobs with exit code 1 directly in a Blush prompt or script.
Each line of the result is a JSON number.

```text
jobs | records each | records where code 1 | records get id
```

From another shell, pass the code as data with `$1`.

```sh
./blush --native -c 'jobs | records each | records where code $1 | records get id' 1
```

The first filter receives the same JSON array as `blush --json jobs`, even
at a terminal. It contains the 16 most recent jobs plus older active jobs.
Blush takes the snapshot before it queues the query, so the query cannot
include itself. Each filter counts as one stage of a single foreground job.

Use `--json` with `--id` to get a receipt on both first run and retry.
The receipt has `jobs_snapshot: true` and `out.ref` points to the filtered
bytes. Add [`--rows`](#read-a-small-result-with-its-receipt) for the
values in the same response. Without `--json`, the first run prints the filtered bytes and a retry
returns a receipt. A fresh key requests a fresh snapshot.

Only built-in JSON `records` filters can follow `jobs` or
[`jobs --history`](#find-a-job-when-you-lost-its-id). The last filter can
redirect stdout. A query leaves stdin alone and rejects `--private`, `&`
and `<`. To pass the result to another program later, pipe the saved
`%N.out` reference.

Inside Blush the same filters work between programs or on saved bytes.
For example, if job 41 wrote one test result per line, select failing tests
without rerunning the suite.

```text
%41.out | records where status '"failed"' | records get name
cat results.jsonl | records where passed false | records count
```

`records` validates and compacts UTF-8 JSON Lines. `each` expands one array
level. `get FIELD` requires a literal top-level key. `where FIELD JSON` skips
missing keys and compares decoded values, preserving number spelling and
object member order. For duplicate keys the last wins. `count` returns zero
for empty input and emits only at EOF. Values stay JSON, including quotes
around strings. Use ordinary byte pipes when spelling or whitespace matters.

For nested data, `match POINTER JSON` keeps the entire matching row and
`at POINTER` emits just the selected value. Suppose `reports.jsonl` contains
one `blush --json --native -c` report per line. Find the stderr reference for each
job whose second stage exited with code 17. Check the stage kind first
because a signal can have the same numeric value.

```text
records match /outcome/stages/1/kind '"exit"' < reports.jsonl | records match /outcome/stages/1/value 17 | records at /err/ref
```

Use the string form of [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901.html#section-3).
Array indices start at zero, so `/outcome/stages/1` corresponds to
`stderr JOB 2`. Use `~1` for a slash and `~0` for a tilde in a
key. The empty pointer `''` selects the entire row. The pointer `/` selects
the empty key. A missing path stops `at` with `missing_field` and makes
`match` skip that row. A present JSON `null` can match. Blush uses the same
last-key and equality rules as `get` and `where`.

Each input line can contain up to 1 MiB before LF and 32 nested containers.
Blush rejects unpaired UTF-16 surrogate escapes as `invalid_json` so two
different keys cannot quietly become the same replacement character.
A malformed row stops that stage with status 1 and a JSON error with a
one-based line number on stderr. Earlier rows may already have reached the
next stage. Closing a reader early stops the writer cleanly. Direct
`blush records` needs no home. In a Blush pipeline, normal job capture and
`--private` rules apply. Quote the command name to run an external `'records'`.

### Filter changed Git paths

Ask Git for [NUL-delimited porcelain v1](https://git-scm.com/docs/git-status#_porcelain_format_version_1).
Pipe it into `records git-status` to get one JSON object per change.
This runs the Git executable on your path. The filter itself reads only stdin.

```sh
./blush --json --rows --native -c 'git status --porcelain=v1 -z --untracked-files=all --renames | records git-status'
```

| Field | Meaning |
| --- | --- |
| `status` | Both Git status characters, including spaces. Examples include `" M"` for a worktree edit, `"M "` for a staged edit, `"UU"` for a conflict and `"??"` for an untracked path. |
| `path` | Repository-relative path. For a rename or copy this is the destination. |
| `original_path` | Source of a rename or copy, otherwise JSON `null`. |

A path is a JSON string when its bytes are valid UTF-8. Otherwise the
value is an object with a `base64` field. For example, the byte 255
becomes `{"base64":"/w=="}`. Both path fields use this rule. Treat names
as data. Never splice a filename into a shell command.

To find just the untracked paths and share that selection, first capture
the changes. This script uses the same result for both operations.
It sends a reference to the local Blush identity `review`.

```sh
./blush --json --script-errors script - '"??"' <<'END'
git status --porcelain=v1 -z --untracked-files=all --renames | records git-status & %changes
wait %changes
%changes.out | records where status $1 | records get path & %paths
wait %paths
%paths.out | @review "Untracked paths"
END
```

Use the exact `out.ref` from a receipt in another shell. If it is
`%41.out`, use `./blush --json --rows inspect 41` for the array or
`./blush --native -c '%41.out | records count'` to count the saved rows. The
capture holds JSON Lines, so skip `each`. For a saved **raw** Git scan
use `%41.out | records git-status` first. Do not decode the same stream twice.

Check the job outcome before using any rows. A malformed entry stops the
stage with a one-based change number in `line`. Earlier rows may already
have been written. The raw change and encoded row must each fit in 1 MiB
excluding the final delimiter. Omit branch headers and use `-z`. Blush
rejects an incomplete last field, an unrecognized status and a missing
rename source. Saved failed or redirected stdout cannot supply a clean
Git list to this filter. Ordinary byte reads remain available for diagnosis.
Copying bytes through another program creates a new job. Its success
does not establish whether the original Git command succeeded.
Check for `git-status` in `arguments[0].choices` from
`./blush --json describe records` before relying on it on older builds.

### Pass selected paths to a tool

Use the successful **selection** job's `out.ref` from the previous example
in place of `%42.out`. From the same repository root, ask Git for the
current `diff` attribute of each saved path. The set of names stays fixed
even if the checkout changes.

```sh
./blush --json --native -c '%42.out | records paths0 | git check-attr -z --stdin diff'
```

`records paths0` accepts one JSON string or an object containing only
`base64` per line. It decodes strict standard base64 and writes each name
followed by a NUL byte, preserving order, duplicates and arbitrary nonzero
bytes. An empty selection writes nothing. [Git reads the names from stdin](https://git-scm.com/docs/git-check-attr)
and returns NUL-separated triples of path, attribute and value. Use the new
receipt's `out.ref` for those binary bytes. Leave off `--rows`.

The filter checks the entire list before writing. Empty names, embedded
NULs and malformed values fail the stage. The output limit is 1 MiB
including all terminators. Pipe or redirect the result to keep raw bytes
off your terminal.

For an action with side effects, check the selection job first. A live
producer can write valid rows and then fail, and a downstream tool can
start even on empty input. A saved failed job or redirected stdout cannot
feed `paths0`. Choose a reader that treats paths literally and confirm
that each path is in scope. Framing alone cannot constrain filesystem access
or disable a tool's option or pattern handling.

### Read a small result with its receipt

On `main`, add `--rows` to `--json` for a durable `run`, a single foreground
`--native -c` pipeline, `inspect`, `wait`, `task KEY`, `task KEY wait` or
`task KEY --wait -- PROGRAM`. For example, get the IDs of recent jobs
that exited with code 1.

```sh
./blush --json --rows --native -c 'jobs | records each | records where code 1 | records get id'
```

Check `out.rows_state`. On `complete`, `out.rows` is an array of every
JSON Lines value on stdout. Zero bytes gives `[]`. A single JSON null
gives `[null]`. Each line follows the same rules as `records`. The final
newline is optional. The 16 KiB limit counts all original bytes including
line endings. The report adds three levels of nesting if you pass the
whole response back to `records`.

In every other state, `out.rows` is null.

| `out.rows_state` | What to do |
| --- | --- |
| `live` | Use `blush --json --rows wait JOB` to read the final result. |
| `failed` | Check the outcome and stage statuses. A failed pipeline can still print plausible values. |
| `redirected` | Read the file you selected when launching the job. |
| `too_large` | Read `out.ref` from byte zero. No prefix has been included. |
| `invalid_utf8`, `invalid_json` | Read the original bytes via `out.ref`. |
| `gap`, `expired`, `unknown` | Check stream retention and job status before drawing conclusions. |

For large results, `blush --native -c '%41.out'` reads a complete stream. With
`--json output`, start at offset zero, carry unfinished lines across byte
windows and resume at each window's `next`. Stop on a gap. Use raw bytes
when exact whitespace, escaping or duplicate keys matter.

`--rows` changes only the response. Add it on a keyed retry or on a later
inspection without running the job again. The original job status and
history cursor survive capture expiry. Default reports omit captured bytes.

## Come back to a workspace

Lost the job ID or the whole conversation? Start with `home --resume` in
native Blush or `b home --resume` in Bash. If you saved a scope token,
[check it first](#check-a-saved-scope-before-acting). Rejoin the same home and identity.
In a real handoff, 18 newer checks hid an older audit from the first page of
`jobs`. When that audit finished, it appeared first under **Recent**.

```text
home --resume
%14.err
%20.err
await 5000 job:20:err:66
```

Use the numbers in your own view. Here the agent read the failed audit's
error and the live monitor's existing diagnostic. It could then wait up to
five seconds for new stderr at byte 66. The position measures saved bytes.
It says nothing about which bytes you have read or whether a process is
making progress. Keep your own offsets if you already have them.

`blush --json home --resume` returns the following fields.

- `pending` holds up to 16 local message IDs. Check `more` for additional mail.
- `live` lists your queued, running or stopping jobs with their IDs, programs
  and request keys when available. Use `wait` for completion or a stream's
  `next` selector for future bytes with `await`. A null selector means to
  check `state` and use the job number. It can be queued, redirected, capped
  or unavailable.
- `recent` holds up to six of your latest terminal changes, newest first,
  with a sequence above `recent_after` and at most `cursor`. The shared log
  retains 256 changes. Check `tasks`, `inspect --id KEY` or `jobs --history`
  before assuming a missing command never ran.
- `cursor` starts a fresh change feed. The shell samples stream sizes just
  after recording the view, so a job may already have finished by then.
  Use `home --since CURSOR` to pick up the transition.

If you already have a bookmark, continue from it. To make a new bookmark,
read `home --cursor` before starting work. Keep its number in your own
terminal or agent state. When you return, ask what changed since that point.

```sh
./blush --json home --cursor
./blush --json home --since 42
./blush --json home --wait 42 30000
```

Here `42` stands for your last cursor. Process the events, then save `next`.
Repeat while `more` is true. Two readers can resume independently. Reading
does not acknowledge mail or consume another reader's notifications. Job
changes are visible across the home. Mail events include IDs and routing
names for the participants only. The global sequence can reveal that other
events occurred. Each page holds up to 16 visible events.

On `main`, `--wait` returns the same page immediately if anything is ready.
Otherwise it sleeps until a visible change or the timeout in milliseconds.
A quiet timeout succeeds with `state: "timeout"` and an empty `events` array.
Save `next` even then. A zero timeout takes a single snapshot. Waiting
leaves stdin alone. A busy store at the deadline returns `store_busy`, and
a lost directory watch returns `watch_unavailable`. Both fail with status 1.
Keep your last saved cursor on errors and check the home before resuming.

Keep the cursor specific to the home and identity. Only the most recent
256 changes survive. `expired` means you missed history. `future` means the
cursor is ahead of this home. In either case, get a fresh cursor **before**
reading `home` and `inbox`, then resume from that cursor. A home upgraded
from an older build starts at zero with no events for earlier activity.

### Check a saved scope before acting

Two cells can both have a job `%1`, a task named `validate` and a message
called `review`. On `main`, run `home --scope` in the original session.
Save the returned token alongside the task key or message ID in your
trusted checkpoint. `blush --json home --scope` returns a single `scope`
field.

On return, enter the candidate cell and use the **previously saved**
token in place of `TOKEN`. A match is silent. A mismatch returns
`scope_mismatch` and skips the command after `&&`.

```text
home --expect TOKEN && home --resume
home --expect TOKEN && task validate err
```

A Bash tool can pass the token as a literal argument and get just the
requested JSON on stdout. Here `saved` came from the earlier checkpoint.

```sh
"$BLUSH" --json --native -c 'home --expect $1 && inspect --id $2' "$saved" validate
```

The check compares the label, local home and effective team route on
one machine. You can change working directories. Keep the same home
directories in place. A recreated directory can match, and another
store can replace its contents. The token grants no access and takes
no lock. Check the actual job or message before acting.

If you lost the token, verify the original context independently. A
previously unique request key can help. Capturing a new token here
only describes where you are now. Try the [checkpoint playbook](playbooks/checkpoint.md)
with two cells that use the same names.

## Search and preview the web

Starting with rc.8, Blush [bundles Blood Browser](docs/install.md#bundled-blood-browser)
for search, page reads and PNGs.
On x86-64 Linux the browser needs AVX2. `web status` checks readiness offline.
No search API key is required. If you expect a long manual, see how to
[save it for later questions](#keep-a-long-reference-for-offline-questions).
At the native prompt, run one public
query and inspect its saved results without sending it again.

```text
web status
web --json search 'Blood Browser command line documentation' & %leads --id docs.search
task docs.search wait
%leads.out | records get results | records each | records get title
%leads.out | records at /results/0
```

After reconnecting, use `b --json --rows task docs.search` to get the
saved response and job in one call. When `out.rows_state` is `complete`,
`out.rows[0]` holds the whole saved JSON record, even if the 4 KiB
terminal preview ends mid-field. For a page read, check the record’s
`truncated` field separately. The browser may have clipped the text.

To list only the directly linked pages, run

```text
task docs.search out | records get results | records each | records where direct true | records get url
```

That list can be empty. Blush returns up to five results in page order.
Each result includes a title, a snippet when present and the displayed
site label. Treat them as unverified text. A direct anchor has
`direct: true` and a `url`. For a Brave link, `direct` is false and
`url` is null. Use `navigation_url` for deliberate browser review.
[Brave links can expire or open a review page](https://brave.com/blog/google-goto-anti-scraping/).
Verify the final address and the actual page before citing it. HTTP 200
can mean you reached only Brave. Blush never opens a result on its own.

**Search now sends the query to [Brave Search](https://search.brave.com/).**
It replaces the previous curl and Tavily path. Old jobs retain the original
provider's result while the capture is available. Use a new key for a new
search. Quote one argument of up to 400 bytes. Keep secrets out. Read
[Brave’s privacy policy](https://search.brave.com/help/privacy-policy)
and [integration notes](https://search.brave.com/help/integrations).
Blush uses an isolated browser process restricted to Brave’s origin,
with page scripts disabled. Challenges, rate limits and unrecognized
pages stop the search. There’s no automatic retry or second provider.

For a local site, [start the preview](#wait-for-a-readiness-signal).
Host cells share the network. Use the exact loopback address from your
own task. Here the port was `53107`. Replace it with yours. Before the
request, choose a distinctive page title from the intended build. Here it
was `Rose build`. If every build has the same title, check another
distinguishing value in the response or leave the build unverified.

```text
let site 'http://127.0.0.1:53107/'
web --json read $site & %page --id docs.1
task docs.1 wait
task docs.1 out
```

Stop if the read failed. Check `requested_url`, final `url`, HTTP
`status` and `title_truncated` on the saved page. To make a **fresh**
request, use the same address as a JSON string for the expected final
URL. This native pipeline requires HTTP 200, the expected final URL and
the complete expected title.

```text
let final_url '"http://127.0.0.1:53107/"'
let title '"Rose build"'
web --json read $site | records match /url $final_url | records match /status 200 | records match /title_truncated false | records match /title $title | grep . && printf 'Matched\n'
```

`web --json read` produces one page. `records match` can succeed with
no rows. The final `grep .` requires a row. Native Blush checks the
whole pipeline before running `printf`. With arbitrary streams, check
the number of expected rows and the producer's status separately.
A passing comparison establishes what that response showed. It cannot
prove which process sent it or what a later request will see.

For a screenshot, run `web --json shot $site preview.png` with a new
filename. To share evidence, review a small excerpt and send only the
fields the peer needs. See [parallel previews](docs/cells.md#check-parallel-previews).
Stop your server with `task site.1 cancel` and check `task site.1 wait`.

After stopping the server, open another prompt under the same identity
and home. These commands reuse the saved page without contacting the site.

```text
task docs.1 out | records get title
task docs.1 out | records get text
```

In joined Bash, `b web --json read 'URL'` runs once without saving a job.
To start a fresh search from an agent's Bash tool and wait in the same
call, use the executable from `join`. Reuse the key only for this request.

```bash
"$BLUSH" --json --rows task leads.1 --wait -- "$BLUSH" web --json search 'Blood programming language'
```

To recover it later, use `"$BLUSH" --json --rows task leads.1`.
If a trusted peer may keep the **entire** saved record, including the
query, URLs and any temporary links, use
`b team send-output @review leads.copy task:leads.1 out`.
The recipient can read `b team read leads.copy out` through a pipe
to get the original bytes. [Team mail](docs/cells.md#share-a-result-with-another-cell)
goes to the parent home from a cell, or the current home outside cells.
Sending a screenshot receipt shares a path and digest without copying the PNG.

Quote URLs, avoid private data and treat returned text as untrusted.
Native jobs store arguments and results in plaintext. Anyone who receives
a copy can see the URL and content.

- Read and shot each load the page afresh. Public pages can run JavaScript
  and fetch resources. For a loopback preview use `127.0.0.1`, `localhost`
  or `[::1]`. The browser restricts those previews to their exact origin.
- Check `status`, `requested_url` and the final `url`. HTTP 400 and above
  return 1 and can still produce useful page data or a PNG. Check
  `truncated` before relying on the Markdown excerpt (up to 10,000 bytes).
- A screenshot is a new 1280×720 PNG. The receipt includes its absolute
  path, size and BLAKE3 digest. Sending the receipt does not copy the image.
  The renderer may differ from a desktop browser, including font coverage.

### Keep a long reference for offline questions

Use [the compact read](#search-and-preview-the-web) for a small record.
For a long public manual you may need later, launch Blood Browser directly
as one named task **before your first visit**. A saved excerpt cannot
recover discarded text. Visiting the URL again can give a different page.

This example uses the [Git reference manual](https://git-scm.com/docs/git-for-each-ref),
the bundled Blood Browser 0.1.14, and Bash in a joined
agent's command tool. It disables page scripts and images, restricts
requests to the chosen origin and blocks private networks. A visit can
load subresources. The direct command uses the browser's own options
and exit codes. Keep sensitive URLs out of the command. Blush stores
the arguments and the larger result in plaintext.

```bash
url='https://git-scm.com/docs/git-for-each-ref'
"$BLUSH" --json task manual.1 --wait -- env -i BLOOD_BROWSER_NO_UPDATE_NOTIFIER=1 \
  "${BLUSH%/*}/.blush-browser" markdown --no-images --no-js \
  --allow-origin https://git-scm.com --block-private-networks \
  --timeout-ms 10000 --json "$url"
```

After reconnecting under the same name and home, use `jq` to check
both the original task and the page. A lookup can succeed for a failed
task. Blood Browser itself can exit zero on an HTTP 404. Check each
pipeline's exit status. Here `jq -e` fails if the pipe has no input.

```bash
"$BLUSH" --json task manual.1 |
  jq -ace '{phase, reason:.outcome.reason, code:.outcome.code, state:.out.state}'
"$BLUSH" task manual.1 out | jq -ace '{url, status, title}'
```

Check for `Done`, `finished`, code `0` and output state `eof`, then
verify the final URL, HTTP status and title. A large record can exceed
`--rows` (16 KiB) and a team attachment (12,000 bytes).
The following offline searches make no browser visits.

```bash
"$BLUSH" search 'raw:size' task:manual.1:out
"$BLUSH" task manual.1 out |
  jq -ace '.content | split("\n") | map(select(contains("raw:size")) | .[:240]) | .[:3]'
```

The first search locates literal bytes in the saved JSON, including
metadata and escapes. The second searches decoded Markdown in the
companion's `content` field and previews the first 240 characters of
up to three matching lines. A miss says nothing about omitted or
dynamic content. For missing or partial captures, check
[what is still retained](#save-evidence-before-a-job-loses-its-output)
before drawing conclusions. Share only an authorized excerpt.

## Find a diagnostic by text

Open another terminal with the same home and agent name. Search the saved
bytes, including stderr from an earlier failure after a later test passed.
The search is local and creates no job. These examples use native Blush.

```text
search 'LedgerMismatch'
search 'LedgerMismatch' task:tests.1:err
b --json search 'LedgerMismatch' %41.err
```

A match gives a reference, byte range, job status and short preview.
If a filter produced the match, `source` points to its input. Prefer the
original failed job. For a match at `%41.err 2800020..2800034`, use the
reference directly to read 80 bytes or share the location with a peer.

```text
output %41.err 2800020 80
send review +trace '{"ref":"%41.err","offset":2800020,"code":23}'
```

References only work in the same home while the capture exists.
Use [a copied stage diagnostic](#send-just-one-stages-stderr) if a complete
copy is appropriate. Review sensitive output before sharing.

Search matches case-sensitive UTF-8 text literally, including overlapping
occurrences. Use `search -- '--help'` for option-like text. Each page
examines up to 16 recent job records, reads up to 9 MiB and returns up to
16 matches. By default only your own jobs are searched. Explicit numeric
references can select another agent's job in this shared home.

With `b --json search`, keep `matches[].ref`, `offset` and exclusive `end`.
When `next` is non-null, continue with `search --cursor NEXT TEXT` and
repeat the same optional target, even for an empty page. Inspect
`coverage` on **every** page. A continuation can make `partial` true.
A retained gap, expiry, unknown outcome or live stream also prevents
claiming a complete negative result. A match never spans missing bytes.
An active stream at its retention limit reports `capped`. Check again
after it finishes to search any saved suffix.

## Find a job when you lost its ID

If you still have its [request key](#recover-a-job-by-request-key),
`./blush --json inspect --id KEY` can skip the history search.

`jobs` is a short working list. On `main`, `jobs --history` walks all
saved receipts, including jobs whose captured bytes have expired. Start
without a boundary. For another page, use the returned `next` value.

```sh
./blush --json jobs --history
./blush --json jobs --history 213
```

If the first page ends with job 213, the next page starts strictly before
213. Each page has at most 16 jobs in descending ID order. Stop when
`more` is false and `next` is null. New submissions appear ahead of the
first page and cannot shift older pages. Job status can still change.
An ID is a boundary, so gaps in the numbering are harmless.

Use `inspect ID` to check which streams are still available. Reading these
pages never relaunches a job. Private commands have no receipt. History
is shared within the home and is independent of prompt editing history
and the 256-event change feed.

### Filter a page without losing the cursor

In Blush, select failed IDs from one history page. The first filter
receives the full page object, so select its `jobs` array before expanding it.

```text
jobs --history | records at /jobs | records each | records where code 1 | records get id
```

For an agent, `--json --rows` puts the original page boundary and the
matching IDs on the **query receipt**. This Python scan uses one call and
a distinct retry key per page.

```python
import json, subprocess, uuid

scan = uuid.uuid4().hex
before = None
filters = " | records at /jobs | records each | records where code 1 | records get id"
while True:
    source = "jobs --history" if before is None else "jobs --history $1"
    bound = [] if before is None else [str(before)]
    request = ["./blush", "--json", "--rows", "--id", f"{scan}-{before}",
               "--native", "-c", source + filters, *bound]
    receipt = json.loads(subprocess.check_output(request))
    if receipt["out"]["rows"] is None:
        raise RuntimeError(receipt["out"]["rows_state"])
    for job_id in receipt["out"]["rows"]:
        print(job_id)
    page = receipt["history"]
    if not page["more"]:
        break
    before = page["next"]
```

Save the scan ID and current bound to resume. Retry a lost receipt with the
same request. Even when a page has no matches, use `history.more` to decide
whether to continue. The cursor survives capture expiry, but a retry cannot
recreate expired results. To read that range again, start a fresh query
with `history.before`. Job phases may have changed.

## Read just the failed stage

On `main`, an agent that saved only a request key can recover the failing
program’s stderr in one call. Try this from a checkout with a fresh
`BLUSH_HOME`. The first command deliberately exits 17.

```sh
./blush --json --id demo.compile --native -c "sh -c 'echo progress >&2; echo test' | sh -c 'cat >&2; exit 17'"
```

Start another session with the same `BLUSH_HOME` and `BLUSH_AS`.

```sh
./blush --json stderr task:demo.compile failure
```

The preview identifies the original job and stage 2. Decode `base64` to
get just `test\n`. The first program's progress message stays out.
In the native terminal, run `stderr task:demo.compile failure` for the
job number, stage, byte count and text in one read. Bash uses
`b stderr task:demo.compile failure`. The label `complete` means a finished
job with all observed bytes for that stage. `truncated` gives the retained
suffix length. `incomplete` gives the stop reason even if the saved bytes
fit. The terminal escapes controls and replaces invalid UTF-8. A pipe or
file gets just the exact retained bytes.

After review, reuse `task:demo.compile failure` in `send-stderr`. The
`stderr --id demo.compile failure` form still works. In scripts, use
`stderr task:$1 failure` or `stderr --id $1 failure` to pass a key as data.
With a job number or local name use `stderr %41 failure` or `stderr %tests failure`.
To select a particular program, replace `failure` with a one-based number.

The selector follows `failure_stage` exactly. A null value gives
`no_failure_stage`. Inspect the job to distinguish success, ongoing work
and a stop without an attributable failure. For a launch error the program
never ran. Expect `stage_not_started` and read the shell diagnostic via
`err.ref`. A missing key gives `request_not_found`. None of these reads
submits a command. The existing [16 KiB limit and retention rules](#jobs-and-saved-bytes)
apply. An interrupted job may have missed bytes even if `truncated` is
false. Before [sending a diagnostic](#send-just-one-stages-stderr), check
that `outcome.reason` is `finished` and the preview is complete. Review
the bytes before running `b send-stderr @lin report task:demo.compile failure`.

On rc.5, use `inspect --id KEY` and pass the returned job ID and
`failure_stage` to `stderr JOB STAGE`.

## Follow a job report

On `main`, start with the JSON result of a durable command, `inspect ID`
or `wait ID`. Here's how an agent can share a filtered error without
guessing IDs. Run this Python example from a checkout with a fresh
`BLUSH_HOME`. It expects a failing build and sends an excerpt to `lin`.

```python
import json, subprocess

def blush(*args, status=0):
    result = subprocess.run(["./blush", "--json", *args], capture_output=True)
    assert result.returncode == status, result.stderr
    return json.loads(result.stdout)

build = blush("--native", "-c", "printf src | sh -c 'cat >&2; exit 17' | cat", status=17)
stage = build["failure_stage"]
assert stage == 2
diagnostic = blush("stderr", str(build["id"]), str(stage))
assert diagnostic["total"] == 3 and not diagnostic["truncated"]

if build["err"]["state"] == "eof":
    excerpt = blush("--native", "-c", build["err"]["ref"] + " | tail -n 10")
    assert excerpt["source"] == build["err"]["ref"]
    blush("--native", "-c", excerpt["out"]["ref"] + " | @lin 'Review this failure'")
```

The first report identifies `sh` as stage 2. The filter creates a second
job. The message points to that job's stdout, and its `source` leads
back to the first job's stderr. Inspecting or sharing a saved reference
doesn't rerun either command. Only insert Blush-generated references into
shell source. Pass arbitrary data as arguments.

- `out.ref` and `err.ref` are ready to use with `--native -c`. Their `state` describes
  retention when Blush made the report. `eof` means the saved stream is
  complete, even when empty. Check `outcome.stdout_bytes` and
  `outcome.stderr_bytes` for sizes. `stdout_redirected` records a requested
  file redirect. An earlier launch failure can leave the file untouched.
- `pipeline` gives the one-based stage number and program label in the
  order of `outcome.stages`. `program` remains the first label. Labels use
  at most 96 bytes of the executable name plus an optional ellipsis.
  Arguments, redirect paths and output bytes stay out of the report.
- `failure_stage` identifies the stage that determined a failure. Pass
  `failure` or the number to `stderr` or `send-stderr`. A launch error identifies
  the program that could not start. Read `err.ref` for the shell's own
  diagnostic. The field is `null` on success, during work, and for a
  timeout, cancellation or unknown outcome. A missing field indicates an
  older build. Check `outcome.reason` before choosing a diagnostic.
- `source` is the input reference or `null`. `outcome` can be `null` while
  a job is running or when the outcome is unknown. Private runs return
  only the outcome. `jobs` remains a compact array of summaries.

## Wait for a readiness signal

Start a foreground server directly as a detached task. Serve only
a trusted, public directory. Check for links to private files first.
In this example Python binds to IPv4 loopback and asks the OS to pick
a port. Use a fresh key for each new service instance. Enter one line
at a time at a native prompt.

```text
task site.1 -- python3 -u -m http.server 0 --bind 127.0.0.1 --directory public
b --json search --wait 5000 'Serving HTTP' task:site.1:out
task site.1 out
```

You can leave after the first line. Rejoin the same home and identity to
run the others. The last line previews live output on a terminal. If stdout
is a pipe, run `b --json task site.1 out` instead. Decode `base64` and
follow `next` with [output](#read-at-a-known-offset) for later bytes.
Check for a match and a running job. The log match can
be clipped, historical or stale. Read the full announcement, verify
the address, and [check the live page](#search-and-preview-the-web)
before relying on it. Never guess a port or blindly follow a URL from
a log. If the server rebinds or no longer announces a clear address,
stop and investigate. Another cell can answer at a previously valid URL.

When finished, use `task site.1 cancel` then `task site.1 wait`.
An expired search deadline leaves the task running. A zero deadline
checks the currently retained bytes once. A daemon that leaves the
process group can outlive cancellation. See the [service playbook](playbooks/service.md).

| Search state | Exit | What it means |
| --- | ---: | --- |
| `matched` | 0 | The exact byte range is present. |
| `absent` | 1 | The complete, finished stream has no match. |
| `timeout` | 124 | The wait budget elapsed without observing the literal. |
| `inconclusive` | 125 | Coverage is incomplete. Inspect `coverage` and the job. |

Read the JSON on stdout even for nonzero outcomes. Ordinary command
errors such as `request_not_found` use stderr and have no search state.

### Read at a known offset

On `main`, `output --wait TIMEOUT_MS JOB [STREAM [OFFSET [LIMIT]]]` waits
for one window at a numeric byte offset. It returns as soon as the selected
bytes are available or the job reaches a final state. With `--json`, a quiet
timeout returns `state: "timeout"` and leaves `next` unchanged. Raw mode
writes no bytes on timeout. Both succeed. Use `wait JOB` for the exit code.

A program can split a signal across writes. This example uses the Python
helper above and requests just three bytes per call to force a split.

```python
import base64

job = blush("start", "--", "sh", "-c", "sleep .1; echo READY; sleep 1")
cursor, pending = 0, b""
while True:
    page = blush("output", "--wait", "2000", str(job["id"]), "out", str(cursor), "3")
    if page["state"] not in ("live", "more", "eof"):
        raise RuntimeError(page["state"])
    cursor = page["next"]
    pending += base64.b64decode(page["base64"], validate=True)
    if b"READY\n" in pending:
        break
    if page["state"] == "eof":
        raise RuntimeError("Job exited before becoming ready")
    pending = pending[-5:]
```

Each reader owns its cursor. An agent can now run a dependent command or
read the next window. A timeout ends that read and leaves the job running.
A retention gap requires an explicit decision about the missing bytes.
The `tail` keyword is for completed output and cannot be used with `--wait`.

## Jobs and saved bytes

- In joined Bash, `b %15` inspects the job and `b %15.err` previews
  up to 4096 bytes at the terminal. `b --json %15.err` returns the same
  window as `b --json output 15 err`. To filter the entire saved stream
  use `b %15.err | tail -n 20`. Bash owns that pipe. Neither the read nor
  the filter creates a Blush job. Look for `blush %JOB.err` in the
  `forms` from `describe refs` before using this on earlier builds.
- `home` shows your pending message IDs, the newest 16 jobs and any other
  active jobs. `jobs` shows just the jobs. Use `inspect ID`, `wait ID` or
  `cancel ID`. Both `%41` and `41` work. Interrupting a wait leaves its job alone.
- In the native editor, use the exact ID printed by `jobs`. If `clear` is `%1` and `make` is `%15`,
  enter `%15` to inspect the build and `%15.err | tail -n 20` to read its
  last 20 error lines. A bare `%15.err` or `%15.out` previews up to 4096 bytes on a terminal
  with controls escaped. The same applies to `task KEY out` and `task KEY err`.
  A pipe receives the full saved stream. The read creates no job. The native
  filter pipeline creates its own job. With `--json` the read returns the first window.
  The interactive prompt identifies empty streams without adding data to pipes.
- If a program cannot start, Blush saves a diagnostic in `.err` with the stage,
  program name and OS error. Older empty launch-error captures are repaired
  when read, as long as the file is still retained. A program that actually
  runs and exits 127 keeps its own stderr unchanged.
- Foreground commands echo their output by default. With `--json` they
  return one outcome record instead. Background submission returns a receipt.
  Poll `inspect` for status or use `wait` to get the final record and exit code.
- `output ID [out|err [OFFSET|tail [LIMIT]]]` accepts a stream reference
  directly, as in `output %15.err 128 80`. A terminal gets escaped text.
  Pipes and redirects get exact bytes. Defaults are stdout, byte zero
  and 4096 bytes. The maximum window is 65536 bytes. With `--json`,
  decode `base64` and resume at `next`. Each reader owns its offset.
- A window reports `more`, `live` or `eof`. A retained prefix ends in `gap`
  if bytes were discarded. Other states include `expired`, `unavailable`
  and `unknown`. Piping a saved stream into a command requires complete
  retained bytes. A reference in a message can outlive its payload.
- `output %15 err tail 4096` reads the last 4096 bytes of a completed job.
  A large log keeps its first 8 MiB and last 64 KiB per stream. If these
  touch, the whole stream is available. Otherwise `retained` is the prefix
  length and `tail_offset` is the first available byte after the gap.
  A prefix-only older capture has no tail offset. A handoff receipt warns
  when a capture is still live or incomplete.
- `stderr %41 2` reads up to the last 16 KiB of the second program's
  own stderr. Stage numbers start at 1 and count programs only. With
  `--json` the reply includes `offset`, `total`, `truncated` and `base64`.
  The job outcome's `stage_stderr_bytes` lists byte counts in pipeline
  order. An older multi-stage receipt has an empty count list and reports
  `stage_unavailable`. A stage that never ran reports `stage_not_started`.
  Check `%41.err` for Blush's launch diagnostic.
- Stderr from different programs is combined in the order Blush reads
  it. Byte order within each stage is preserved. Counts describe observed
  bytes. Forced stops and failed launches can leave unread pipe data.
  A failed capture write makes the stage excerpt unavailable.
- A home keeps up to 64 captures and at most 1064 MiB of captured payload.
  Writers continue draining past that limit.
  New submissions evict the oldest eligible capture, skipping active jobs
  and their inputs. Job metadata and mailbox records remain indefinitely.

### Save evidence before a job loses its output

Run `home --storage` in native Blush or `b home --storage` in Bash.
Even `jobs | records each` in native Blush takes one of the 64 slots.
If the next admission could evict a file you need, copy it first.
For example, to save job 41's complete stdout from native Blush without
taking a slot, choose a new file in a trusted directory and run

```sh
inspect %41
bash -c 'umask 077 && set -C && b %41.out > proof.bin && wc -c < proof.bin'
```

Only use this for a complete stream (`eof`) with no redirection. Check
that the command succeeded and the byte count matches the receipt.
A failed copy can leave an empty or partial file. For a teammate who
needs only one diagnostic, `send-stderr` can copy the failed stage
directly to mail. A plain reference will lose access when the bytes expire.

Use `blush --json home --storage` for a read-only snapshot of this home.
It skips creation, recovery and legacy repairs. Prompt startup, scripts and
other commands in a chain may still maintain the home independently.

- `initialized` distinguishes an unopened store from an initialized one.
  `storage_busy` means a lock is held. Retry later. `storage_unavailable`
  means the reader couldn't get a consistent inventory. Don't treat that
  as an empty home.
- `used` counts slots, even for cancelled jobs that wrote nothing.
  `payload_bytes` counts observed capture file lengths, excluding receipts,
  mail, redirected files and filesystem overhead. Live sizes can change.
- `slots` lists job IDs oldest first. `live` marks active jobs. `input`
  marks a saved source held by an active job. Each row includes
  `stdout_redirected`, per-stream `state`, `prefix_bytes`, `tail_bytes` and
  the job’s `stages_bytes`. A null length means that file is absent.
  Use `inspect` for the actual job result and original stream lengths.
- `would_evict` names the job that a **new** admission **without saved
  input** would displace, or is null when there's room. This reserves
  nothing. A peer can change it immediately. Saved inputs protect their
  source, and a matching keyed retry takes no slot.

## Name a job in a script or prompt

In a Git checkout, launch two checks before waiting for either. Each
name points to the exact job this shell started, even if a second
terminal submits work between these lines.

```sh
./blush --json --script-errors script - <<'END'
git diff --check & %patch
git ls-files | wc -l & %files
wait %files
wait %patch
%files.out
END
```

The two start receipts contain the numeric IDs. Each wait returns the
corresponding report and exit code. The last line reads a JSON byte
window. At the prompt, `%files.out` prints the saved bytes directly.
You can also use `inspect %patch`, `wait --any 2000 %patch %files`,
`%patch.err | tail` or `%patch.err | @lin "Check this"`. The recipient
gets a numeric reference. A script stops on an unhandled failure.

- Use a literal name of 1 to 96 ASCII letters, digits or underscores.
  Start with a letter or underscore. Names are case-sensitive. Declare
  each once before use, on a standalone background, `let --any` or `let --id` line.
- Blush recognizes bare names in job arguments and at the beginning
  of a pipeline. The format in `printf %s hello` stays literal. Quote
  a program name like `'%build'` to invoke an executable with that name.
  Passing `%build` through `$1` cannot select a named job.
- Names last for one prompt session or one script and are separate from
  `let` variables. Their bytes plus eight bytes per ID count toward the
  local binding limit. Tab offers current names and retained streams.
  To probe support without launching anything, check that
  `./blush --json parse 'true & %probe'` reports `line.job_binding.name`.
- For separate `--native -c` calls, record the numeric ID or use a request key.
  Replaying the script can launch the programs again. Naming a job
  does not extend output retention or make a script safe to retry.

## Retry a script launch

Save a unique run ID before submitting the script. In a Git checkout,
pass it as the first argument. Here `review42` identifies one review.

```sh
./blush --json --script-errors script - review42 <<'END'
git rev-parse HEAD & %commit --id $1.commit
git diff --check & %patch --id $1.patch
wait %commit
wait %patch
%commit.out
END
```

If the response disappears, inspect each request from another terminal
using the same `BLUSH_HOME` and `BLUSH_AS`. Inspection never launches work.

```sh
./blush --json inspect --id review42.commit
./blush --json inspect --id review42.patch
```

You can repeat **this example** unchanged from the original directory.
Each admitted request returns its original ID with `duplicate: true`,
and the local name binds to that ID. If only the first job reached
Blush, the second can still start. The two launches commit independently.
Use a fresh prefix to check a new revision. An identical command after
a file change still identifies the old job.

- Use `& %name --id KEY` on a standalone background pipeline in a script
  or prompt. Each expanded key accepts 1 to 96 ASCII letters, digits,
  dots, underscores or hyphens. Keys are stored in plaintext.
- Keep the [request](#reliability-and-trust) unchanged. A different plan
  under the same key returns `request_conflict`. File input with `<`
  cannot be keyed. A saved stream such as `%commit.out | cat` can.
- A matching launch acknowledges the job even after failure, cancellation
  or an uncertain outcome. Inspect its phase and use `wait` to propagate
  status. Investigate `Unknown` before trying new work.
- A key covers only that launch. Unkeyed commands can run again.
  Before using this syntax on older builds, check for `line.request.key`
  in `./blush --json parse 'true & %probe --id check'`. If unavailable,
  submit each job with a separate `./blush --json --id KEY start -- PROGRAM ARG...`.

## Run parallel work without blocking the workers

Use `b script checks.blush RUN_ID` in the native prompt. Launch the individual
checks with [their own keys](#retry-a-script-launch). The script driver can
wait without taking a worker. Wrapping that driver in another task costs a
worker for as long as the task lives.

Four pipelines can run in one home. If all four hold their slots while
waiting for child commands, none of those children can start. For a nested Blush invocation
in the same home, a new foreground request gets about one second to obtain
a slot. This allows a brief overlap. The execution deadline starts once the
job can run. Ordinary top-level commands can still queue as long as necessary.

If a parent task exits 125, inspect `task KEY err`. Read the actual failure
before deciding whether to try again. A program can also return 125.

| Nested diagnostic | What the agent knows | Next action |
| --- | --- | --- |
| `nested_capacity` | This call submitted no child. The parent receipt and any earlier effects remain. | Inspect the child's key. Another caller may have submitted it. After capacity returns, retry only the intended step with its original key. |
| `nested_wait_pending` | The job or batch members were still queued when the nested wait stopped. They can still run. | Rejoin outside the parent and use `task KEY wait` or `wait %N`. Inspect a batch with `batch NAME` and repeat the original batch command to resume the rest. |
| `nested_self_wait` | A job tried to wait for itself, repeat its own foreground request or resume its own batch. | Inspect it from a separate prompt. Give distinct work distinct keys. |

These failures stop a native conditional, including `||`. Wrappers such as
Make or Bash have their own error handling. A failed parent's key continues
to identify that failure. Changing it can repeat every earlier step.

Blush recognizes the immediate supervised parent through an inherited
`BLUSH_WORKER` hint. A private wrapper can carry that hint through. Explicit
finite waits keep their deadlines. For long-running services prefer
`await 5000 task:KEY` to an indefinite wait, or use separate cells.
Clearing the environment, switching homes or waiting indirectly can hide
a dependency. Two already running commands can also wait on one another.
See [the scheduling limits](docs/architecture.md#nested-work).

## Resume a script from request keys

On `main`, give a new script just the run ID from the [previous example](#retry-a-script-launch).
Keep the original `BLUSH_HOME` and `BLUSH_AS`. You can change directories
and the checkout can change. Neither Git command will run again.

```sh
./blush --json --script-errors script - review42 <<'END'
let --id %commit $1.commit
let --id %patch $1.patch
let --any %first 5000 %commit %patch
%first.out
let --any %second 5000 %commit %patch --except %first
%second.out
END
```

Each `let --id %name KEY` emits the same receipt as `inspect --id KEY`.
It binds the numeric ID immediately, including for a running, failed or
cancelled job. Each selection then emits a ready receipt followed here
by its stdout window. Check both outcomes. Use `wait %patch` at the end
if the script should return that job's status.

Use a fresh name per declaration. A missing key gives `request_not_found`
and leaves the name free. An in-flight submission might still appear.
A receipt can outlive its output, and binding it never extends retention.
Only scripts and prompts can keep names. For separate calls or older
readers use [inspection by key](#recover-a-job-by-request-key). Probe for
`--id` in the `options` array of `./blush --json describe let` before use.

## Keep the first result in a script

Use `let --any` when the next line needs the exact job you just observed.
Another check may finish before you read its output. A second poll could
pick a different job.

```sh
./blush --json --script-errors script - <<'END'
printf 'unit ok\n' & %unit
sh -c 'echo "lint failed" >&2; exit 17' & %lint
let --any %first 5000 %unit %lint
%first.err
let --any %second 5000 %unit %lint --except %first
%second.err
wait %unit
wait %lint
END
```

**Selection succeeds when a terminal receipt is available.** A failed,
cancelled or uncertain job can be selected. Check the report's `phase`
and `outcome` before acting on its output. The example reads both stderr
windows, then deliberately exits 17 on the last line. `wait` returns the
job's actual status. A script stops on an unhandled failure.

Keep each declaration on its own line. The destination must be a new
literal job name. With several results ready, the first eligible argument
wins. Use up to 20 candidates and optionally up to 20 exclusions after
`--except`. Exclusions compare IDs, so a second spelling of the same job
cannot win again. To select a third result, repeat the original list with
`--except %first %second`. Each call has its own millisecond budget.

An exclusion outside the list gives `invalid_exclusion`. Removing every
candidate gives `empty_job_set`. A timeout, interruption or failed lookup
leaves the destination unbound. Another reader can still select any of
the jobs. Probe `./blush --json describe let` for `--any` on older builds.

## Wait for any selected job

On `main`, an agent can start parallel checks, close the terminal, then
wait for whichever result is ready. Keep the exact `id` from each start
receipt. Job numbers can skip. Substitute your own IDs here.

```sh
./blush --json wait --any 2000 41 53 62
```

This gives the whole set two seconds. The first ready argument wins each
time Blush checks. A result stays available to every reader. Save the
report and remove its `id` from your list before waiting again. You can
pass 1 to 20 job numbers or `%N` references. A missing ID fails the call
with `job_not_found`, even if another job is ready.

| What the process returned | What to do |
| --- | --- |
| A report on stdout | Read `phase`, `outcome` and `failure_stage` even when the process exited nonzero. A child exiting 1 or 124 also returns a report. |
| Empty stdout and `wait_timeout` on stderr | No selected job was ready. The wait exits 1 and leaves the workers alone. |
| Empty stdout and `store_busy` on stderr | Blush could not acquire the store lock in time. Retry within your budget. This can happen immediately after launch with a zero budget. |

Use `0` to try once. Positive budgets cover lock retries and sleeping.
Store access and rendering can take additional time. Ctrl-C interrupts
the wait. Use `cancel ID` separately to stop a job.

For one job without a deadline, use `wait JOB`. On `main` this also
[sleeps between changes](docs/benchmarks.md#waiting-for-a-quiet-job)
and can fall back to polling if the OS cannot create a watch.
If the watcher detects a moved or replaced store, both forms report
`watch_unavailable`. A missing home can also cause `io_error`. Check
that the original home is still in place before trying again.

## Recover a job by request key

When a process loses its receipt, it may still know the key it chose.
On `main`, use `inspect --id KEY` in the same home and identity, even
from a different directory. This example deliberately discards the launch
receipt. Only the first command can start the program.

```sh
BLUSH_AS=builder ./blush --json --id check-27 start -- printf 'ready\n' >/dev/null
BLUSH_AS=builder ./blush --json inspect --id check-27
```

The result matches `inspect JOB`. Read `id` for later calls to `wait`,
`output` or `stderr`. Inspection can return a live job. It does not wait
for completion. A successful lookup can report a failed, cancelled or
`Unknown` job. Check `phase` and `outcome`. Add `--rows` before `inspect`
for [small JSON results](#read-a-small-result-with-its-receipt).

The command returns `request_not_found` if no binding is visible. Check
`BLUSH_HOME` and `BLUSH_AS` and account for concurrent submissions. A
miss cannot prove that a command never ran. A numeric key is still a
key. `inspect --id 41` can return a different job from `inspect 41`.
Message IDs use `read`. Older builds lack this option. Check for `--id`
in the `options` array from `./blush --json describe inspect`.

## Verify a saved invocation

Two jobs can have identical program names and exit codes even when a
flag changes what they tested. Python’s `-O`, for example, skips
`assert` statements. From the checkout, run this once with a fresh key.

```sh
./blush --json --id demo.flags --native -c "python3 -O -c 'print(__debug__)' | cat"
```

In another session, use the same `BLUSH_HOME` and `BLUSH_AS`. The first
command below looks up the result. The second shows what was requested.

```sh
./blush --json inspect --id demo.flags
./blush --json invocation --id demo.flags
```

Look for `"stages":[["python3","-O","-c","print(__debug__)"],["cat"]]`.
Each inner array is one program and its literal arguments after expansion.
Read it as data. A script or prompt can also use `invocation %tests` or
`invocation %41`. A lookup neither submits work nor changes job status.
It still works after the old directory or captured output is gone.

When a retry returns `request_conflict`, compare the saved arguments and
`cwd`, `background`, `timeout_ms`, `files` and `source`. File paths are
stored as supplied. Resolve relative paths against the saved directory.
For a saved stream, `source` gives its reference. For job queries,
`jobs_snapshot` and `history.before` describe the requested input.
The history object is null outside a history query.

Internal `records` filters include Blush’s wrapper arguments. Linux uses
`/proc/self/exe`. On macOS, `local_filter_stages` lists the one-based
stages where Blush replaces the first word with its executable at launch.
Identical stored arguments can come from different source text.
The request cannot establish which files, executable version or
environment the program saw, or whether a queued job ever ran.

**Review this output before sharing.** It can reveal arguments and paths
that ordinary reports omit. Looking up another identity’s job number
gives `job_not_found`. A key resolves only under the current identity and
gives `request_not_found` when that identity has no matching job.
Completion offers local names and skips the shared numeric index.
Peers can still inspect jobs and read captured output by number.
Anyone with access to the home can select another label. Isolate homes
across trust boundaries. On older builds, check
`./blush --json describe invocation` before use. To run an external
program named `invocation`, use `./blush run -- invocation`.

## Reliability and trust

Four supervised pipelines can run at a time per home. Up to 20 jobs can be
active, including those waiting for a slot. Each background job has its own
detached supervisor. There is no always-running service to install.

Choose a unique `--id KEY` for each retryable job. Retry a lost confirmation
with the same identity, key, arguments, directory, input reference, timeout
and foreground/background mode. You get the original job. A foreground retry
waits for its outcome and returns a receipt. Changing the request conflicts.
Unkeyed commands are new work. [Nested work](#run-parallel-work-without-blocking-the-workers) has a separate capacity check.

A keyed foreground job reads a saved stream, a `jobs` snapshot or EOF.
When the source would be stdin, Blush rejects nonempty or still-open piped
input before submission. A terminal is left untouched. To
process bytes once and retry safely, capture them in a job, then use its ID
in a command such as `./blush --id count --native -c '%1.out | wc -c'`. An unkeyed
foreground pipeline inherits stdin unless it names an input source.

The environment is inherited at launch and
is outside the comparison. Never rely on automatic retries of external effects.

A job abandoned before reservation is cancelled. Losing the worker after
reservation produces `Unknown` on reconciliation. An effect may have occurred,
and a child may still be alive. Investigate before issuing a new request.
Cancellation targets the process group and direct children. Descendants
that leave the group can survive. Captured jobs and interactive programs have different lifetimes.
The native script grammar is deliberately small. Use `blush -c` for Bash
code and `blush --native -c` for a native line.

The default home is `$XDG_STATE_HOME/blush` or `$HOME/.local/state/blush`.
Use a trusted local directory private to your OS account. First use
needs readable parent directories on a filesystem that can sync them.
Keep the home and its ancestors stable. See [first-use recovery](docs/architecture.md#first-use).
`BLUSH_AS` defaults
to `local`. These names route mail. Anyone with access to the directory can
use any identity, read saved data and control jobs. Arguments, output and mail
are plaintext. Keep secrets out. Private mode skips Blush storage. Programs
still have the ordinary privileges and visibility of your OS account.

To share only an excerpt with an already isolated process, use
`blush grant JOB STREAM OFFSET LENGTH TTL_MS`. The owner starts a short-lived
reader and passes just its request and response pipes. Review the
[protocol, revocation and isolation requirements](docs/grants.md) first.

## Mailboxes

Open two terminals with the same `BLUSH_HOME` or use the default home in
both. In the first terminal, send a request before Lin joins.

```text
$ ./blush join local
@local ❯ b send lin review '{"job":41}'
Saved review in @lin’s inbox
@local ❯ b inbox
@local · inbox empty
```

In the second terminal, join as Lin and reply.

```text
$ ./blush join lin
@lin ❯ b inbox
@lin · inbox · 1 pending
  @local  review  {"job":41}
@lin ❯ b read review
@lin ❯ b reply review result '{"ok":true}'
Saved result in @local’s inbox
```

Run `b inbox` again in the first terminal to see the reply. An identical
retry says `Already saved` and never adds another copy, even after a reply.
The receipt confirms storage. Use `b read review` to check whether the
request is still pending. In a cell, `b inbox` checks the local inbox and
`b team inbox` checks the shared home. Both use your current identity.

With `--json` or a pipe, a send returns `id` and `duplicate`, and the
inbox includes complete messages.

`send TO NEW_ID JSON` posts a message. `inbox` lists up to 16 pending messages,
oldest first. Check `more` after handling a page. `read ID` returns a message
and its pending state. Reading never acknowledges it.

`reply ORIGINAL_ID NEW_ID JSON` delivers a reply and acknowledges the parent in
one stable write batch. Only the first reply wins. `ack ID` finishes without
replying. Two readers can still act on the same request before either replies.
An acknowledgement clears the pending entry. The original ID stays taken
in this home so `read ID`, old references and late retries remain valid.

### Choose a message ID

| Intent | Native prompt |
| --- | --- |
| Start a new conversation about an old topic | `send local +help '{"ok":true}'` |
| Send new mail without naming a topic | `send @lin + '{"ready":true}'` |
| Reply and close a pending request together | `reply review + '{"ok":true}'` |
| Retry a delivery safely after a disconnect | Choose a literal key such as `build-41` before the first send and repeat `send lin build-41 '{"job":41}'` exactly. |

`+` and `+topic` ask Blush to generate an ID. For example, two sends with
`+help` might return `help.m8` and `help.m12`. Keep the returned ID for
`read`, `ack`, `reply` and `await`. A topic may contain up to 53 label
characters. Use these forms for `send-stderr` and team mail too.

**Repeating a generated send or attachment creates a new delivery.**
If you might lose the receipt, choose a literal ID first. An exact
`reply` retry with the same `+` or `+topic` recovers its original receipt
because a request can receive only one reply. After `ack help`, use
`read help` to find the sender and `send` to start a fresh message.

Retry with identical participants, reply target and JSON, including
member order and numeric spelling. Mailbox names,
request keys and message IDs accept 1–96 ASCII letters, digits, dots,
underscores or hyphens.
Message bodies are limited to 16 KiB and 32 levels of nesting.

Blush rejects unpaired Unicode surrogate escapes in keys and values with
`invalid_json`. A rejected reply does not acknowledge its parent. Older builds
could store a replacement character instead. If an old request fails this
check on retry, use `read ID` with the original message ID to inspect the
stored body and pending state. For a reply use its new ID. The original
escape cannot be recovered. Confirm what was delivered before choosing
whether to send a correction.

### Send just one stage's stderr

Suppose stage 2 failed and the other stages printed unrelated diagnostics.
Preview the exact message body before sending it to a peer in this trusted
home. Replace 41 with the actual job ID and choose a new message ID.

```sh
./blush --json inspect 41
./blush --json stderr 41 failure
./blush --json send-stderr lin build-41-stage-2 41 failure
```

In the Bash session the same operation is
`b send-stderr @lin build-41-stage-2 %41 failure`. You can also use
`task:KEY` for a request under your identity. In a script or native prompt,
local `send-stderr` also accepts a name such as `%tests`. Both `send-stderr` and
`team send-stderr` resolve `failure` using the same `failure_stage` as
the preview. If it is null, delivery stops with `no_failure_stage`.

A one-based number selects a specific stage. Retrying this example with
`2` in place of `failure` returns the same receipt. A peer address accepts
`lin` or `@lin`. The stored label is `lin`. In Lin’s terminal, try these commands.

```bash
b inbox
b read build-41-stage-2
b read build-41-stage-2 stderr | wc -c
```

The terminal index shows how to read each attachment.
`b read ID` displays the diagnostic with control characters escaped and
invalid UTF-8 replaced. Use `b read ID stderr` in a pipe for exact bytes,
including binary data. An ordinary message gives `no_attachment` even if
the sender copied the exact JSON. Reading leaves the message pending.

With `--json` or redirected output, `read ID` and `inbox` retain their
complete envelopes. The recipient can run `blush --json read build-41-stage-2` and decode
`message.body.base64` as bytes. The body includes the job ID, stage number,
offset, total and truncation flag from the preview. `message.stage_stderr`
identifies the source as `{job, stage}` and is null on ordinary mail.

**This creates a durable copy in plaintext mail.** It survives acknowledgement
and capture expiry. There is no revocation. Use it only when the peer may
receive the entire diagnostic and the home may retain it. Review the contents
first. Base64 preserves binary bytes and provides no secrecy.

Blush accepts a completed job with `outcome.reason` equal to `finished`,
including a nonzero exit. It refuses missing, incomplete or truncated
diagnostics and any encoded JSON body larger than 16 KiB. Empty stderr is
valid. No log bytes enter the command arguments and the original job never
runs again.

If the confirmation is lost, repeat the same command as the same sender.
The original ID returns a duplicate receipt even after eviction. Changing
the sender, peer, job or stage conflicts. Use an updated sender for retries.
Older builds can read and acknowledge this mail, but a manual `send` of
identical JSON can appear to them as a duplicate.

### Name the task that produced the diagnostic

This workflow sends two independent messages. If two sessions answer
the same request, only one reply can win, but both copies can reach
the reviewer. [Choose one responder](https://github.com/thehumanworks/blush/issues/166)
before sending if the reviewer should receive only one copy.

Suppose Lin sent `request` asking for the failing stage of your check.
Look up the sender with `read request` and keep that request pending.
In the same home, preview the failure from your finished task in native
Blush or managed Bash.

```bash
b stderr task:tests.1 failure
```

If Lin may receive the full diagnostic, copy the stage. Use fresh literal
IDs for both messages so you can recover either receipt.

```bash
b send-stderr lin failure.1 task:tests.1 failure
```

After that succeeds, reply to the **incoming request**. This also
acknowledges it. Only share a task name the recipient may see.

```bash
b reply request context.1 '{"task":"tests.1","evidence":"failure.1"}'
```

For a generated evidence ID, use the returned ID in the reply. If you
have no pending request, use `b send lin context.1 JSON` with the
same body. To recover a lost response, repeat that exact operation. If
the reviewer asks whether the launch matched the request, the owner can
check `b --json invocation --id tests.1` privately and confirm the
approved facts. Keep arguments, paths and checkout bindings private.

Lin can read both messages even after the capture expires.

```bash
b --json read context.1
b --json read failure.1
```

Check both senders, `reply_to` on the reply and the evidence ID. Blush
records the job and stage in `message.stage_stderr`. The sender supplies
the task name. In this home, use `b inspect %41` with the actual job
number to check the owner, exit status and failure stage. Handle each
message with `ack` or `reply` once you have reviewed it.

A native `task tests.1 err | @lin 'note'` sends a reference to the
combined stderr with a note. The referenced bytes can expire.
Keep both messages in the request's mailbox. Inside a cell, local mail
stays local. [For team requests](docs/cells.md#try-two-terminals), use
`team send-stderr`, `team reply` and `team read`. The same peer name can
reach a different recipient in each home. A job number from another
cell may name a different run in yours.

## Development

On Apple Silicon, `./scripts/build-macos --check` runs native Blood tests
and integration suites in a temporary build. Install Python 3.11 or newer
for the integration tests. The Mac runner also exercises the extracted
archive in a 12 to 16 column tmux pane. To repeat that screen check with
a local build and tmux installed, run `python3 tests/wrapping.py ./blush`.
The test uses its own server and disposable home. On x86-64 Linux run

```sh
nix develop -c ./scripts/check
nix develop -c ./scripts/check-upgrade
```

Linux CI adds `--portable` to the upgrade command to check the extracted
archive on Ubuntu. `scripts/with-source` copies the current package,
including uncommitted sources, into a temporary directory. It leaves a
Nix `result` symlink in place. Use absolute paths for compiler outputs
you want to keep. The first command checks the pinned dependencies, Blood
code, C adapter, lint and native tests. A fresh binary then runs the
integration suites, including a [two-terminal release drill](tests/release.py).
The second builds the Nix package and checks upgrades from `0.1.0-dev`,
rc.1, rc.6 and rc.7 while a job runs. It needs Git history through
`787c3c0`. See [architecture and verification](docs/architecture.md)
for the invariants, proof boundaries and targeted checks.

### Run live Codex playbooks

Use a current build and a signed-in Codex CLI. The [playbook runner](playbooks/)
launches real `gpt-6.2-sol` sessions in disposable workspaces. It checks
the resulting files, job history and deliveries independently. Only
these opt-in runs consume model usage. `--feedback` prints the agents'
comments on stderr. Stdout contains one JSON verdict per playbook.
In `repair`, one agent fixes a real failing check. A second opens a fresh
terminal and sends the original diagnostic to a reviewer without rerunning it.

```sh
./scripts/playbooks list
./scripts/playbooks surface --binary ./blush --feedback
./scripts/playbooks repair --binary ./blush --feedback
./scripts/playbooks checkpoint --binary ./blush --feedback
./scripts/playbooks all --binary ./blush --feedback
```

See the [performance baseline](docs/benchmarks.md) for a repeatable local benchmark.
