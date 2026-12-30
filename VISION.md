# Blush

*A shell you can come home to.*

What if you could pipe a command you ran yesterday into an agent you met today?

This is a design sketch. The [working MVP](README.md) supports local jobs, saved pipes and cross-shell messages. The richer prompt, permissions and workflows below are illustrative.

![The proposed Blush prompt with a saved test run, a message to Lin and an incoming patch](docs/terminal.svg)

## Monday, 17:58

You're halfway through fixing a race in a build system. You run the same test suite you've run a thousand times.

```text
~/src/forge  main
❯ cargo test &
  %41  running

❯ exit
```

You shut the terminal. The machine stays up. The build finishes on the train home.

## Tuesday, 09:04

You open a new tab in the repo.

```text
~/src/forge  main                           1 failure · 1 message
❯ jobs
  %41  you     cargo test       failed    14h ago   2 failures
  %38  @lin    docs preview     running    2d       :4000

❯ %41.out | tail -4
  test scheduler::cancel_after_flush ... FAILED
  test scheduler::parallel_close     ... FAILED
  expected 1 notification, received 2
  test result: FAILED. 218 passed. 2 failed.
```

The history search shows the command, its result and the source revision it ran against. Pressing Enter on a result opens it. Running the command again is a separate action. The terminal only displayed four lines. The retained output is still there.

You already run a coding agent in a second terminal. It joined this workspace as `@lin`. You type `%41.out | @` and press Tab. Blush offers peers that accept the stream, shows what they can read, and marks any that would send data off this machine.

```text
❯ %41.out | @lin "Find the race. Send me a patch and a regression test." &
  %42  delivered to @lin   input %41.out   checkout %41.rev
```

The checkout is available because you granted Lin read access to this project. Passing a stream grants access only to that stream. Lin can edit a separate working tree. Your half-written changes stay where they are.

## Tuesday, 09:06 · Lin's terminal

Lin might be a human, a coding agent, or a script that speaks the same shell protocol. Blush knows its name, mailbox, working directory and permissions. How Lin thinks is Lin's business.

```text
~/src/forge  @lin
❯ home
  1 request    %42 from @tomas    input ready    base a7b312d
  1 running    %38 docs preview

❯ inspect %42
  request     Find the race. Send me a patch and a regression test.
  input       %41.out   1.8 MiB   2 failed tests
  available   read source at a7b312d · edit own tree · run tests
```

An agent can ask the shell for the same facts as records. It can fetch the two failures and their surrounding lines first. It needn't scrape the prompt, read a megabyte of compiler warnings or replay your conversation.

Lin makes a change. The relevant test is intermittent. Lin runs it 50 times with at most four concurrent invocations.

```text
❯ repeat 50 | par 4 { cargo test -q scheduler::cancel_after_flush } &
  %43  queued 50   running 4

❯ wait %43
  50 passed    0 failed    11.2s

❯ diff | reply %42 --evidence %43
  %44  patch and test results delivered
```

## Tuesday, 09:10 · Your terminal

```text
~/src/forge  main                                 @lin replied
❯ inspect %44
  @lin → %42    2 files    +18 −4    base a7b312d
  %43           50 passed on the proposed tree
  your tree     1 unrelated edit since the request

❯ %44.patch | diff --against working
❯ apply %44.patch
  applied 2 files    preserved 1 local edit
```

Blush checks the base and shows conflicts before changing your files. The evidence stays attached to the tree that was tested. If you edit the patch it no longer counts as a test of your new version.

## The shell underneath

- **Names outlive processes.** `@` addresses a participant and `%` addresses a particular job. Each process launched through Blush gets a daemon identity with status, streams and a mailbox. The OS process can exit. The address still resolves to its result while retained. A plain program can be observed, signalled and waited on. An inbox-aware peer can also receive typed requests and reply. Messages never silently become keystrokes.
- **Pipes work across time.** A pipe can follow live output or start at a saved offset. A gap is explicit. Reading history never executes a command. Keep raw Unix bytes intact. A tool that understands tests, patches or tables can offer additional typed streams. Shell scripts can pass large results by reference.
- **Each terminal has its own present.** Directories, environment changes, foreground jobs and edits belong to a session. Background jobs, named peers and explicitly shared results are discoverable across sessions. A personal home can hold preferences, skills and notes. A project can hold shared decisions with authors and sources. On entry, show a small index of changes since the last visit. Fetch details on demand.
- **The ordinary path stays ordinary.** Running `ls` requires no model, web request or inference. Completion can use local command schemas, files, jobs and named peers. Durable work goes through a bounded queue with backpressure. Batch small commits under load. Measure time to first output, job launch, delivery after sync and recovery with a long history.
- **Retries depend on what happened.** Retry a lost delivery using the same ID. Retry a failed read under a declared budget. If a machine dies between publishing a package and recording success, show the outcome as unknown. Check the registry before another attempt. A durable job record can survive a reboot even when its process cannot.
- **One tool can have several callers.** A tool description can drive completion, help, validation, structured pipes and optional MCP exposure. Existing programs keep their argv interface. Publish specific operations with their schemas and permissions. Plugins add tools, skills explain their use, and neither can grant itself access.
- **A browser can be a peer.** A separately versioned [Blood Browser](https://bloodbrowser.context.dev/docs/mcp-tools) process could provide page navigation and extraction. Web search needs a configured provider. Keep profiles isolated and treat page content as data. Upstream documents [security limitations](https://bloodbrowser.context.dev/docs/security) worth resolving before using sensitive sessions.

## The test for a new feature

Can two people, two unrelated coding agents, or one of each start in different terminals, exchange exactly the work they intend, and come back tomorrow knowing what happened? They should be able to do it with the same shell verbs and without adopting the same agent software.

## What to borrow, and where to push further

| Precedent | What to keep | The question Blush should answer |
| --- | --- | --- |
| [Bash pipelines](https://www.gnu.org/software/bash/manual/bash.pdf#page=16) | Cheap composition of ordinary programs, with access to individual exit codes | When a pipeline fails overnight, can I inspect the output and exit reason for *each stage* in the morning? |
| [Nushell background jobs](https://www.nushell.sh/book/background_jobs.html) and [job send](https://www.nushell.sh/commands/docs/job_send.html) | Structured values and job mailboxes | Can a peer in a different shell subscribe to a growing result by reference, then resume from its own offset? |
| [fish interactive features](https://fishshell.com/docs/current/interactive.html) and [job control](https://fishshell.com/docs/current/cmds/disown.html) | As-you-type guidance, useful defaults and quick navigation | Can a program query the same suggestions and constraints a person gets by hitting Tab? |
| [tmux](https://man.openbsd.org/tmux.1) and [PowerShell job results](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/receive-job?view=powershell-7.5) | Reconnection and repeatable reads | Can a second reader get exactly the first failure and its surrounding 4 KiB without taking over my terminal or moving my cursor? |

### Design choices that are expensive to retrofit

Give a request an ID **before** launch. Give each attempt its own ID. Tie the result to the exact inputs we can verify, including uncommitted edits where supported. Record uncertainty for the rest. Distinguish an absent result from a result that expired, an output stream with gaps and a command that produced no output.

Keep the right to *read* a result separate from permission to *act* on its contents. A message from a peer, web page or compiler log is data. Sharing a log never delegates your shell identity. A credential prompt or private session should have a way to leave no saved payload at all.

Give every reader its own position. A reader joining late can ask for changes since its last visit, then wait for a specific event. This lets an agent spend zero model calls waiting for a build. A person can close the tab and sleep through it.

### How it should feel

The prompt belongs on one line when nothing needs attention. Use red for the prompt mark, failures and requests for attention. Keep names and job IDs visually distinct, with text equivalents in monochrome. Use the same parser for command highlighting and completion. Keystrokes must never wait for a model, plugin, network request or repository scan. Start with a proposed p99 budget of 8 ms for local editing and redraw, and measure it separately from cold startup and durable writes.
