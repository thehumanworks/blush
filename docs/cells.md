# Work on the same project in parallel

A cell has a name, an independent checkout and its own Blush home. Two
agents can edit the same file, both call their task `verify`, and both
receive job 1. The checkout, receipts and saved streams stay with each
cell. Use `b team` to exchange selected results.

Start with a development build on x86-64 Linux or Apple Silicon. Open
Blush in a **trusted Git checkout**. Keep `BLUSH_HOME` outside that
checkout. These examples use managed Bash. Open both terminals with
`BLUSH_SHELL=bash ./blush` so that entered cells use it too. In the
default native prompt the short commands work without `b`. Enter
`bash` for the Bash loops, variables and redirections below.

## Try two terminals

In the first terminal, create two cells from the current commit. Use an
unused pair of names.

```bash
b cell new build
b cell new review
b cell enter build
```

The prompt now shows `@build cell/build`. Create a task that deliberately
fails. Its stdout and stderr are different.

```bash
b task verify -- bash -c 'echo build-only; echo "expected 8, got 6" >&2; exit 17'
b task verify wait
b stderr --id verify failure
b team send-stderr @review case.1 task:verify failure
```

In a second Blush terminal with the same parent home, enter the other
checkout. The mail may already be there. It survives the sender's exit.

```bash
b cell enter review
b team peers
b team await 30000 mail:case.1
b team read case.1
b team read case.1 stderr | cat
b team reply case.1 reviewed.1 '{"confirmed":true}'
```

Back in the build terminal, read the reply. If the terminal disconnected,
start Blush again and run `b cell enter build` first.

```bash
b team await 30000 mail:reviewed.1
b team read reviewed.1
b team ack reviewed.1
b task verify out
exit
```

The last output is still `build-only`. Only a complete retained stderr
stage was copied, subject to the [message size limit](../README.md#send-just-one-stages-stderr).
The attachment carries the cell name, its instance identifier, starting
commit, job number and stage number. A repeat of the same delivery returns
a duplicate receipt. Another cell using the same message ID conflicts,
even if it ran an identical job with the same local number. The starting
commit identifies the base. It does not describe later working-tree edits.

For an independent report, `team send-stderr @review +case task:verify failure`
returns a new ID each time. Give the reviewer that ID for `team read`.
Use a literal ID like `case.1` on the first attempt when a retry might
be necessary. A reviewer can use `team reply case.1 + '{"confirmed":true}'`
and repeat that exact reply to recover its receipt.

## Wait for a teammate or local output

Suppose a review is due while a test runs in your cell. Wait for team
message `reviewed.1`, the first diagnostic or completion. Whichever is
ready first can unblock the next decision.

```bash
b task test.1 -- make test
b --json await 30000 team:reviewed.1 task:test.1:err:0 task:test.1
```

If the team message wins, `source` is `team:reviewed.1`. Use
`b team read reviewed.1`. The returned `next` array still includes
`task:test.1:err:0` and `task:test.1`. To rejoin after a disconnect, enter
the same cell as the same label and pass the [remaining arguments](../README.md#live-inside-blush)
after the next timeout. A lost reader can repeat the previous observation
without submitting the test again. Only `ack` and `reply` handle a message.

- `team` selects the oldest pending team delivery. `mail` selects the
  local inbox. Outside a cell they both address the current home.
  The same ID can refer to unrelated messages in two homes. Use the
  returned source to choose between `b team read` and `b read`.
- `team:ID` and `mail:ID` match a specific delivery even after it has
  been handled. Inspect `pending` before deciding to reply.
- Tasks and job numbers always resolve locally. A team-only wait never
  needs the local store. A mixed wait observes the two stores separately,
  with one deadline. If a store is still locked at expiry, keep your
  previous arguments and account for `store_busy` in your retry budget.

The [resume playbook](../playbooks/resume.md) exercises a release decision
with a saved byte offset and conflicting budgets in the two inboxes.

## Share a result with another cell

A native reference such as `%1.out | @review` sends a pointer inside
the **current home**. Another cell can have an unrelated job 1. To copy a
small result across that boundary, run this in the build cell.

```bash
b task price -- printf '90\n'
b task price wait
b team send-output @review price.1 task:price out
```

The reviewer can read the result even after the builder exits.

```bash
b team await 30000 mail:price.1
b team read price.1 out > price.txt
b team ack price.1
```

Use `out` for stdout and `err` for combined stderr. The sender must own
the job. A finished command can have a nonzero exit code. Blush copies
the complete stream up to 12,000 bytes, leaving room for base64 and
metadata in a 16 KiB message. Live, interrupted, missing, redirected,
incomplete and oversized streams fail without delivery. A retry of the same delivery
still works after the sender's original log expires. The recipient gets
an escaped preview in a terminal, exact bytes through a pipe or redirect,
and an output record with `--json`. For a single stage use `send-stderr`
and `read ID stderr`. The selector `failure` picks the same stage as
`stderr --id KEY failure`. A retry with that stage’s one-based number
returns the same receipt.

## Bring an agent

```bash
b cell enter build -- codex
```

The name after `--` must start an executable. In Bash, `b` is a function.
If you have a [saved scope](../README.md#check-a-saved-scope-before-acting),
you can verify a candidate's default identity and routing from the parent
before reading any job data. Use the token you saved inside that cell.

```bash
b cell enter build -- "$BLUSH" home --expect "$saved"
```

An explicit program takes the terminal directly. It inherits an absolute
`BLUSH` path, `BLUSH_AS`, `BLUSH_CELL`, `BLUSH_CELL_ROOT`, its own
`BLUSH_HOME` and the shared `BLUSH_TEAM_HOME`. Its Bash calls can use
`b --json tasks` and `b --json team inbox` from any directory. A tool
that drops exported functions can call `"$BLUSH" --json team inbox`.
A command tool with a PTY can run `"$BLUSH"` to open the interactive
shell and send subsequent input there. Keep that tool session open while
its workers are needed. Some sandboxes terminate all remaining processes
when a tool call ends. Inspect cancelled and unknown receipts before
deciding on new work.

- Use `b task`, `b await`, `b peers` and `b inbox` for the current home.
  A missing local key never searches another home.
- Use `b team peers`, `b team inbox`, `b team send`, `b team send-output`, `b team send-stderr`,
  `b team await`, `b team read`, `b team reply` and `b team ack` for the
  shared mailbox. Outside a cell these use the current home. A team
  wait accepts mail sources. A team stage delivery selects one of the
  sender's own local jobs.
- A cell has its own four execution slots and 20 live job limit. Total
  concurrency grows with the number of cells. Schedule it against real
  memory, CPU and disk limits. No global process coordinates admissions.
- Exiting a session drops in-memory Bash variables and functions. Re-entry
  reopens the checkout and durable home. It never resets files, restarts
  a command, resurrects a terminal or starts a model.

For a real two-client exercise, run
`./scripts/playbooks cells --binary ./blush`. This [opt-in check](../playbooks/)
uses paid Codex sessions. Both edit a release manifest. The referee checks
their receipts and applies the two patches in a disposable third checkout.

## Choose what can reach the machine

| Entry | Writable files | Processes and tools | Networking |
| --- | --- | --- | --- |
| `b cell enter NAME` | Independent checkout, ordinary host access | Trusted host session with existing tools and credentials | Host |
| `b cell box NAME -- PROGRAM` | Checkout and temporary guest files | Linux namespaces, shared kernel, selected tools | Shared with host by default |
| `b cell vm NAME -- PROGRAM` | Checkout and temporary guest files | Separate Linux kernel on x86-64 KVM or Apple Silicon | QEMU user networking or Apple NAT by default |

Normal cells separate accidental edits and local job numbers. They run
as your user. Other trusted processes with the same access can inspect
the files, join any label or read the parent home. Labels are routing
information. They grant no security rights.

The optional launchers require a trusted host PATH. Follow the
[Linux namespace](namespaces.md) or [Linux and Mac VM](microvm.md)
build instructions. The Mac VM needs a command after `--`.
Use `--offline` after the name to isolate a guest from the host network.
Open networking can reach host services and transmit anything in the
checkout. Neither backend sets an overall disk quota. A missing or
unsupported backend fails without running the program on the host.

## Keep the receipt on the host

Leave the agent in its original shell and send the build into the guest.
With a current launcher on PATH, try these commands in native Blush or
managed Bash. Use a new key for each new run.

```bash
b task isolated.1 cell vm build --offline -- make test
b task isolated.1 wait
b task isolated.1 err
```

The first command returns after submission. You can disconnect, rejoin
the same home and identity and run the last two commands. If the terminal
tool may kill its processes when it returns, launch and wait in one call
instead. On Linux this example uses the namespace launcher.

```bash
b --json task isolated.2 --wait cell box build --offline -- make test
```

For a joined Bash tool without the `b` function, replace the leading
`b` with `"$BLUSH"`. Rebuild the optional launcher from this revision
before using saved guest tasks. Use a trusted PATH. Older launchers
reject the checkout check. A missing launcher produces a saved launch
error. Neither case runs the requested program on the host.

The caller owns one job. Its single stage is `blush-vm` or `blush-box`.
Inspect that stage's stderr with `task KEY err`. Retry the same launch
with or without `--wait` to get the original job. Changing the backend,
network choice, cell instance, checkout or arguments conflicts. After
removing the cell, read the receipt directly with `task KEY`.

The launcher checks the selected checkout again when the queue gives it
a slot. It needs directory creation times. If those are unavailable,
use a supported filesystem or run `cell vm` or `cell box` in the
foreground. A failed recheck exits 125. Inspect the saved error and
`cell show NAME` before choosing a fresh key. This check assumes trusted
storage and stable paths during launch. It cannot distinguish every
restored snapshot or concurrent swap.

Edits made while queued can reach the program. Changes in the checkout
survive the guest. Its processes and temporary home disappear on exit.
Review guest files, including Git config and hooks, before using host
tools in that directory. A guest result cannot authorize `cell offer`.

## Test a combination before merging

Two local checks can pass while their combination fails. Once the writers
pause, compose their tracked changes in a fresh named cell. Run the test
you would run on a branch. For example, with a parser and a compiler
working on one project, use the following commands in the parent shell.

```bash
b cell fit candidate parser compiler
b cell show candidate
b cell check candidate verify.1 -- make test
b task verify.1 wait
b --json cell check candidate verify.1
```

The last two lines also work from a new terminal in the parent home
under the same agent name. The test runs once on the host in a fresh
copy of the fitted tree. Edit the candidate as much as you like.
Even a new check key tests the **original** fit. Use `b cell enter
candidate -- make test` to test current edits, or make a new fit under
a new name for another review.

The first receipt usually shows `Queued` and `passed: false`. Wait and
read the receipt again. A successful lookup can return a failed check.
Look at `job.phase`, `job.outcome` and `observation`. While a check is
queued, running or stopping there is no final verdict. A lost supervisor
leaves the job `Unknown`. Check for effects before deciding what to do.

If an agent’s tool stops descendants at the end of a call, keep the
launch and wait together. From a joined tool, replace the launch and
wait above with this one line.

```bash
"$BLUSH" --json cell check candidate verify.1 -- make test && "$BLUSH" --json task verify.1 wait
```

The first response describes admission. The second reports the job.
Use `"$BLUSH" --json cell check candidate verify.1` for the final check
receipt, including the commit. If the call itself was interrupted,
look up the key before doing more work.

### Check two suites on one commit

Blush prepares a Git commit for each new check. Compare the actual
commit IDs. Checks of identical files can disagree if a build reads `HEAD`.
To offer one commit after both suites pass, choose a trusted test driver
that fails when either fails. In a project with both Make targets, use
these commands in place of the single suite above.

```bash
b cell check candidate verify.1 -- sh -c 'make unit && make integration'
b task verify.1 wait
b --json cell check candidate verify.1
```

The second command inside `sh` runs only after the first succeeds. They
share a checkout, generated files, a deadline and one outcome. Check
the suite logs for which tests ran. If the suites need independent
checkouts, start two checks with distinct keys. For each, report the
job, command, `observation.commit` and `input.tree`. Matching trees give
evidence about the same files. For a check of the offered commit,
require a match on the full commit ID too. The other commit may be absent
from the source repository. Use its saved receipt for the tree comparison.

For a guest test of the editable cell, use the [VM launcher](microvm.md).
This records a task without authorizing a branch.

```bash
b task joined.1 cell vm candidate --offline -- make test
b task joined.1 wait
b task joined.1 err
```

`fit` accepts 2 to 128 distinct inputs from the same saved project
and commit. The source may have moved on or disappeared. Stop writers
before composing. Each snapshot is taken separately, with up to four
read-only scans at once. The inputs follow `cell diff` rules. Stage new
files before sharing. Untracked files, submodule contents and previous
jobs stay behind.

Blush combines the trees in argument order with
[`git merge-tree --write-tree`](https://git-scm.com/docs/git-merge-tree).
We tested with Git 2.40.1, 2.56.1 and Apple Git 2.54.0.
The base's Git merge attributes apply. For example, a committed union
rule can combine overlapping lines without a conflict. Review and test
the result. A clean fit only establishes that Git could combine it.

A conflict reports `cell_conflict`, the current input and Git-quoted
paths. Missing or incompatible inputs, an unreadable tree or a filename
collision at checkout also stop publication. An existing target stays
intact. After losing a response, inspect `b --json cell show candidate`
before choosing a new name.

On success, HEAD in the new checkout is detached at the common base,
with the combination staged. The `cell.fit` record in `cell show`
retains the initial result tree and ordered input names, instances and
trees. These snapshots remain available in the new Git clone under
`refs/blush/fit/result` and `refs/blush/fit/inputs/1`, `2`, and so on.
Later edits do not change that receipt. Treat the checkout as containing
the inputs as well as the result, especially before publishing any refs.
The [live integrator playbook](../playbooks/fit.md) exercises this workflow.

## Offer exactly what passed

Only proceed when `passed` is true. From the original project, create a
**new local branch** with the checked commit. Review it with ordinary Git.

```bash
b cell offer candidate verify.1 review/parser
git for-each-ref --format='%(refname) %(objectname) %(tree) %(parent) [%(symref)]' refs/heads/review/parser
```

Git can exit zero even if no ref matched. Expect one line with exactly
`refs/heads/review/parser`, then the full
`observation.commit`, `input.tree` and `input.base` from the passing
receipt, ending in `[]` for a direct branch. Also check the job, command,
deadline, source and cell instance. Share only authorized evidence.
A teammate in another cell cannot look up your job by its local key.

Forgot the cell name? `b invocation --id verify.1`
includes the binding in `check`. Inspect output with `b task verify.1 out`
or `b task verify.1 err`. Reusing the key with a different command or
binding fails. Older fits without a frozen copy need a fresh fit.

A check is a normal host task with the caller's access. Run only trusted
programs. Git checks the detached HEAD, index and tracked files before
and after the command. The checkout uses raw blobs without checkout
filters. Checks reject trees containing submodules. Untracked files,
including builds and recreated deleted paths,
are discarded. A tracked edit can make a zero exit a failed check with
code 125. The original stage status stays in the job. These observations
cannot detect a change restored before exit or prove what the program
read. A lost worker can leave `.check-*` scratch space and an unknown
job. Inspect effects before deciding to start a different task.

A first offer requires the original checkout and base to be current.
Blush never switches branches, edits the source index, merges or pushes.
Keep worktree layout stable. A conflicting name fails. After losing a
confirmation, inspect the ref first. Repeating an authorized offer can
create a branch if the earlier call never recorded its attempt. It can
confirm a matching branch even if HEAD has moved. Once Blush has
recorded the attempt, replaying it cannot recreate a missing branch.
Stop on a conflict or an uncertain result.
The [live offer playbook](../playbooks/offer.md) changes the editable
candidate after the test and verifies the original commit, tree and parent.

## Review without merging

```bash
b cell list
b --json cell show build
b cell diff build > "$HOME/build.patch"
git apply --check "$HOME/build.patch"
```

Use a fresh output filename. Bash opens a redirect before invoking the
command. Check its exit status. Run the final check in the intended
destination. A clean check means the patch applies there. Read the
contents before deciding whether to apply it. Blush never applies a patch
to the source.

- `cell new` rejects ordinary uncommitted and untracked changes. Ignored
  files stay out. `--head` deliberately uses the committed tree only,
  including from a detached HEAD. Neither mode copies project-local Git
  configuration, links the source's object store, or initializes submodules.
  Committed secrets and large files are part of that tree.
- Names are unique within the parent home, including across repositories.
  A collision fails. Use `cell list` and `cell show NAME` to check the source
  and base before re-entry. A new cell starts on a detached copy of the
  base with no remote. Commit history in the source is not copied.
- `show` reports changed paths and untracked paths separately, using Git's
  quoted path format. `diff` compares the files on disk against the pinned
  base. It includes committed or staged additions still tracked in the
  index. Stage a new file with Git in a trusted cell to include it. Untracked
  files, ignored additions and submodule contents stay out. Neither command
  exports history or uncommitted versions held only in the index.
- Review uses host-owned Git configuration and base objects. It rebuilds
  a temporary index from the cell's tracked entries. Conflicts,
  skip-worktree entries including sparse checkouts, or Git access warnings
  block review. Stop writers before exporting. An in-progress edit can move
  between reads. Review shows Git-visible differences. Inspect untrusted
  files separately before using them.
  Blush checks the whole patch against the base before emitting it.
  A pipe receives exact bytes. Terminal previews escape control characters.

## Check parallel previews

Each host cell has its own checkout and task keys. Both can use
`site.1`. The host network is shared. A second server can fail to bind
while the first still answers HTTP 200. A stopped server's address
can also start serving a different checkout.

1. In each native prompt, [start the server](../README.md#wait-for-a-readiness-signal)
   with a dynamic loopback port. Review the full address from its own task.
2. [Check a fresh response](../README.md#search-and-preview-the-web)
   against a build-specific value known from your checkout. If you have
   only a generic title, a log line or a successful connection, say so.
3. Review the exact evidence you want to disclose. For example, from
   `rose` use `team send berry rose.page '{"title":"Rose build","status":200}'`.
   In `berry`, use `team read rose.page` and then `team ack rose.page`
   when handled. Keep private page contents and credentials out of mail.
4. Rejoin your own cell to stop the service by key. Never stop an unknown
   listener just because you expected to use its port.

`./scripts/playbooks preview --binary ./blush` exercises two independent
reviewers. The referee runs both servers, records both real responses
in each cell and stops the servers. The agents then identify their own
pages, exchange small proofs and check each other's work offline.

## Storage and recovery

The parent home keeps a private `cells-v1` directory. One shallow base per
commit supports review even if the source moves. Each cell has an independent
Git object store, a checkout, a `state` directory and a `cell.json` record.
One atomic directory rename publishes a completed cell. An interrupted
creation can leave a hidden `.building-*` directory. Such directories are
counted as staging in `cell list` and are never joined or reused.
Before manual cleanup, stop writers, check the paths and back up any
work worth keeping. There is no automatic removal of cells or base objects.

Git commands on the source assume you trust that repository, including
its local configuration. See [Git's security guidance](https://git-scm.com/docs/git#_security)
and the [Blush verification notes](architecture.md#evidence-and-boundaries).
