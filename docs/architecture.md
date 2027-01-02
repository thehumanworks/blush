# How Blush runs a command

A job ID names a pipeline in one local home. A request key identifies a
caller's intent. A message ID identifies a delivery. Keeping these separate
lets a second shell inspect, read or send a result without launching it again.

## Where changes belong

| Concern | Entry points | Check |
| --- | --- | --- |
| Scripts and builtins | [main](../main.blood), [script](../script.blood), [shell](../shell.blood), [commands](../commands.blood) | [script errors](../tests/script_errors.py), [stdin](../tests/script_stdin.py), [shell tests](../tests/shell.py) |
| Local arguments and control flow | [bindings](../bindings.blood), [conditions](../conditionals.blood), [redirects](../redirect.blood) | [argument tests](../tests/bindings.py), [file tests](../tests/redirection.py), [chains](../tests/conditionals.py) |
| Syntax and incomplete input | [parser](../parser.blood) | [parser tests](../parser_tests.blood), `blush --json parse LINE` |
| Editing and display | [editor](../editor.blood), [terminal](../terminal.blood) | [editor tests](../editor_tests.blood), [PTY tests](../tests/terminal.py) |
| Interpreter selection | [entry](../entry.blood), [CLI](../main.blood), [native guests](../guest_session.blood) | [selection tests](../entry_tests.blood), [Bash comparison](../tests/dispatch.py) |
| [MCP commands](mcp.md) | [configuration](../mcp_config.blood), [edits](../mcp_edit.blood), [PATH](../mcp_alias.blood), [CLI](../mcp.blood), [protocol](../mcp_client.blood) | [call model](../mcp_client_tests.blood), [agent](../tests/mcp_commands.py), [stdio](../tests/mcp_stdio.py), [HTTP](../tests/mcp_http.py), [optional SDK](../tests/mcp_sdk.py) |
| Shell sessions and attached agents | [session](../session.blood), [native guests](../guest_session.blood), [preflight](../session_syntax.blood), [exec adapter](../native/session.h) | [differential and PTY tests](../tests/bash_session.py) |
| Checkouts and independent homes | [cells](../cells.blood), [commands](../cell_commands.blood), [Git](../cell_git.blood), [team](../team.blood) | [parallel edits and receipt provenance](../tests/cells.py), [live playbook](../playbooks/cells.md) |
| Candidate composition | [cell fit](../cell_fit.blood), [Git operations](../cell_git.blood) | [combined changes](../tests/cell_fit.py), [live task](../playbooks/fit.md) |
| Check and offer | [snapshot](../cell_snapshot.blood), [worker](../cell_check.blood), [offer](../cell_offer.blood), [Git publication](../cell_publish.blood) | [model](../cell_offer_tests.blood), [real refs](../tests/cell_check.py), [live task](../playbooks/offer.md) |
| Guest execution | [common preflight](../isolation/checkout.py), [namespaces](../box/launch.py), [VM transport](../vm/launch.py), [Apple boot](../vm/Boot.swift) | [real namespace drill](../box/check.py), [KVM and Apple VM drill](../vm/check.py), [queued guest tasks](../isolation/check_tasks.py) |
| Peer presence and wakeups | [peers](../peers.blood), [await](../await.blood), [wait set](../job_wait.blood) | [selection property](../job_wait_tests.blood), [process tests](../tests/wait_any.py), [concurrent readers](../scripts/bench-peers) |
| Job decisions and persistence | [lifecycle](../lifecycle.blood), [jobs](../jobs.blood), [worker](../worker.blood) | [lifecycle model](../lifecycle_tests.blood) |
| OS execution | [runner](../runner.blood), [Unix adapter](../native/pipeline.c) | [runner tests](../runner_tests.blood), [literal launches and echo](../tests/native_process.py) |
| Receipt recovery | [history](../history.blood), [requests](../jobs.blood) | [numeric range checks](../history_tests.blood), [concurrent traversal](../tests/job_history.py), [key lookup](../tests/request_lookup.py) |
| Durable names | [tasks](../tasks.blood) | [owner and cursor checks](../tasks_tests.blood), [rejoin and retry](../tests/tasks.py) |
| Bounded checks | [batch plans](../batch.blood), [admission](../batch_run.blood) | [model and crash check](../batch_tests.blood), [resumers](../tests/batches.py), [live exercise](../playbooks/packages.md) |
| Agent job reports | [reports](../reports.blood), [stage identity](../runner.blood) | [filtered handoff](../tests/job_reports.py) |
| Waiting for selected jobs | [job waits](../job_wait.blood), [deadline](../change_wait.blood) | [selection property](../job_wait_tests.blood), [concurrent readers](../tests/wait_any.py) |
| Storage forecast | [inventory](../storage.blood), [filesystem layer](../storage_reader.blood) | [selection property](../eviction_tests.blood), [journal recovery](../tests/storage.py), [eviction](../tests/job_history.py) |
| Retention and byte windows | [output](../output.blood), [wait](../output_wait.blood) | [byte cursor tests](../output_wait_tests.blood), [live producer](../tests/output_wait.py) |
| Change cursors | [changes](../changes.blood), [wait](../change_wait.blood) | [wait model](../change_wait_tests.blood), [reader properties](../changes_tests.blood), [two terminals](../tests/changes.py) |
| Large logs | [Unix adapter](../native/pipeline.c), [windows](../output.blood) | [byte ranges and partial writes](../tests/tails.py) |
| JSON Lines | [records](../records.blood) | [filter properties](../records_tests.blood), [pipeline tests](../tests/record_pipelines.py), [nested handoff](../tests/nested_records.py) |
| Git status and path lists | [decoder](../git_status.blood), [path export](../records.blood) | [framing and round trips](../git_status_tests.blood), [worktree and peer replay](../tests/git_status.py) |
| Job queries | [admission](../jobs.blood), [input](../worker.blood) | [prompt and script](../tests/job_queries.py), [concurrent snapshots](../tests/query_races.py) |
| Scoped reads | [grant](../grant.blood), [trust model](grants.md) | [bounds](../grant_tests.blood), [pipe client](../tests/grants.py) |
| Mail and replies | [mailbox](../mailbox.blood) | [mailbox model](../mailbox_model_tests.blood), [handoff tests](../tests/handoff.py) |
| Stage delivery | [stderr](../stage_output.blood), [mailbox](../mailbox.blood), [preview](../mail_view.blood) | [delivery and retention](../tests/stage_handoff.py), [retry and byte properties](../stage_output_tests.blood) |

## Platform boundary

The entry point selects a language before parsing. A terminal with no
arguments, a named join and a cell prompt use native Blush by default.
`BLUSH_SHELL=bash` selects managed Bash for all three. Explicit `blush bash`
and `blush --native` select a language even with a different preference.

Direct `-c`, `-lc`, `-l -c`, `-ic` and `-i -c` select the installed Bash before
native option handling, help rewriting, UTF-8 conversion or store access.
Bash inherits the original argument bytes, streams, directory and environment
with the absolute executable path in `BLUSH` and any [configured MCP commands](mcp.md).
Only the managed prompt gets
the Blush startup file. A missing Bash fails the call. Neither engine
reinterprets a failed line using the other.

Blood 0.0.28 [reserves closed standard descriptors](https://github.com/anomalyco/blood/blob/c3b7430d145ebedb7248e0b92a86780d14c8c211/compiler/llvm/llvm_crash_unwind.blood#L298-L309)
and installs crash handlers at startup. The adapter remembers which streams
were closed and which of those signals the caller ignored. It restores that
state for ordinary Bash before exec. Linux uses an early constructor. On
macOS, [`+load`](https://developer.apple.com/documentation/ObjectiveC/NSObject-swift.class/load%28%29?language=objc)
runs [the same check](../native/entry.m) before the executable's C constructors.

Native command strings require `[OPTIONS] --native -c LINE [ARG...]`.
The first argument is `$1`. `script FILE` and `script -` preflight the
whole document. A nested CLI call through `b` or `blush` must use literal
selectors. Option values, source arguments and child flags stay in their
positions. For example, in `b --id -c run -- bash -c 'echo ok'` the first
`-c` is a request key and the second belongs to the recorded Bash process.

The [decision on the command surface](https://github.com/thehumanworks/blush/issues/110#issuecomment-8262643703)
came down to a second agent's ability to recover a first agent's ordinary
failed command once the code already passed. Native foreground jobs save
that result without requiring the first agent to plan a handoff. They also
save plaintext arguments and output, so startup explains recording, private
execution and Bash entry. The prompt identifies the last foreground job
and its exit code when space allows. A later conditional branch clears the
previous receipt to avoid associating the wrong status with a job.

The native editor and submission path share a single predicate for
[automatic terminal handoff](https://github.com/thehumanworks/blush/issues/115#issuecomment-8263060306).
At edit time the predicate reads the symbolic parse used for color. At
submission it sees the validated line before either history or launch.
A lone foreground executable on the terminal list goes through `interact`
exactly once. An explicit job, a pipe, a redirect or a conditional chain
keeps its original semantics. Scripts and `--native -c` never use the prompt rule.
The executable name must be literal. Its arguments can contain arbitrary
data without changing the decision.

Native commands have the same meaning with or without the optional `b`
or `blush` prefix. Quote a program name to request a literal executable.
Session transitions are standalone. The editor starts a child, lends it
the terminal and waits. Neither the transition nor the line supplied to
`bash -c` enters Blush history or the store. Quoting a name bypasses
builtin dispatch. Tasks and explicitly recorded launches follow ordinary job rules. Outer
redirects, pipes and background markers on a session transition fail
preflight. A direct CLI `join NAME -- PROGRAM` replaces the caller.

Some command tools attach stdin, stdout and stderr to one PTY without
giving it to the process as a controlling terminal. An explicit session
can use those descriptors if all three identify the same device and
none has job control. A stopped guest is then terminated. The ordinary
`interact` and `fg` paths still require foreground ownership.

Blush passes an in-memory startup file through a pipe to the managed Bash
session. The file contains static shell functions and a descriptor number.
Labels, directories and executable paths cross as data. The descriptor
closes on startup. No persistent proxy reads keystrokes or records prompts.
The Bash functions call Blush through its absolute path, which may point
to a newer binary after an upgrade. Scripts supplied explicitly to
`blush bash` receive their original argument bytes and Bash startup rules.

Native prompts and joined sessions pass a fixed `b` function in Bash's exported-function
format. This also works through a non-shell agent launching a new Bash for
each tool call. It reserves the name `b` in those Bash sessions. Profiles
can override it, and some programs filter functions from the environment.
The absolute `BLUSH` variable supports a direct argv call in either case.
Standalone `blush bash -c` and script calls preserve the caller's functions.
Blush leaves `SHELL` and profile files alone. Without configured MCP servers
it also leaves `PATH` and `BASH_ENV` alone.

With servers configured, Blush appends a private directory of links to its
own executable to PATH. A login profile can replace PATH. A small
`BASH_ENV` file restores that last entry when the user has no hook. The
executable checks the operating system's invocation path before consuming
any command flags. It verifies the private directory, link target and key
for that executable, config path and set of names. To reuse a directory
in a Linux user namespace with unmapped ancestors, it also compares the
inherited device and inode. Creating links still requires a verified
path from the root. A stale alias cannot
run its arguments as Bash. The [MCP client](../mcp_client.blood) permits
a single call after complete discovery and an exact tool match. Both
transports check each outgoing method against the same transition rules.

Each stdio server gets its own process group so a deadline reaches both a
package launcher and its server. A small [group leader](../native/mcp.h)
watches the client even if the launcher exits early. It tears
down that group if a supervisor kills the client before it can close the
connection. A program that starts another session can escape group cleanup.

Each join holds a [process-owned read lock](https://man7.org/linux/man-pages/man2/fcntl_locking.2.html)
on an empty file under `peers-v1`. The label is hex encoded for case-folding
volumes. A lock survives exec and ends when the process exits, even if
children retain a copy of the descriptor. A prompt or an exec into `peers`
checks its own descriptor before opening the path, because lock queries
exclude the caller. Closing a descriptor
for that file can remove presence early. No PID file, heartbeat or cleanup
sweep determines liveness. Mail, receipts and permission to read the home
are independent of presence.

On an empty home the first prompt can establish a zero change cursor
before any manifest exists. It arms a directory watch under the store
lock and defers database creation. If a writer wins the lock in between,
it reads forward from zero after arming. Startup with an existing store
instead takes the current head under lock. When contention delayed that
baseline the prompt warns of possibly missed changes. The first operation
that opens the database still performs the full durability protocol.

The wait set resolves local job identities, phases and mail under one
store lock, including arguments after an already ready source. The
reader releases the lock before sampling captures. A supervisor can
append between observations. The lowest ready argument index wins, even
if its byte window was sampled after a later job's phase. This ordering
makes no claim about the relative time of events in different processes.
The reader uses the original timeout budget for every wake. One shared
lease check detects supervisors that died without appending an event.

`await` returns one observation and a list of remaining arguments. It
never takes a claim on a message or advances a shared cursor. An unfinished
stream goes last at its exact next offset. This rotates priority across
busy streams. A terminal window can be empty. An unknown outcome stays
unknown across every page of its readable prefix. Gaps end that selection
so readers cannot silently join noncontiguous evidence.

For a [mixed cell wait](cells.md#wait-for-a-teammate-or-local-output),
observe the team inbox first. Register its watch under the parent lock,
drop the lock, then observe and arm the local home. The first queue can
receive a publication throughout the second step. Wait on both queues in
one system call. Caller order still selects among observed candidates,
even when the first observation was for a later argument. These two
reads have no common transaction. A team-only request uses one queue.

If the second observation crosses the deadline without a result, take
one last pass with the same expired budget. This prevents a stale timeout
when a teammate published while the local store was busy. The [reader
model](../change_wait_tests.blood) rejects skipping this pass. A [real
cell test](../tests/cells.py) suspends the reader between locks, delivers
mail and resumes after the deadline. A store still locked when needed
gives `store_busy`. A failed watch leaves the caller's continuation intact.

For an all-mail wait, [mail hints](../mail_wait.blood) keep a burst of
unrelated messages from sending every agent through the same store lock.
The first subscriber leaves one empty `.wake-HEX` file in the home. Under
the lock a sender tries to replace its recipient's file before committing
the mail batch. WAL activity wakes readers. Each checks the file identity
against its last observation. A change prompts an immediate store read,
even if the sender crashed before committing. Only the store can establish
delivery. The file persists after the last waiter leaves.

A reader with an unchanged hint can defer the locked read for at most one
second from the first wake, within its existing budget. Repeated events
cannot restart that grace period. This covers older writers, hint failures
and inode reuse. A quiet home uses no periodic polling. The [reader
model](../change_wait_tests.blood) explores a publication with no hint and
rejects a version that goes back to sleep indefinitely. The [upgrade
test](../tests/upgrade.py) uses an actual older sender.

Blood owns the shared plan, job lifecycle, capture limits and mailbox
protocol. The [Unix adapter](../native/pipeline.c) launches literal
argument vectors. On Linux a built-in filter uses `/proc/self/exe`.
On macOS the plan records the indices of built-in filters. Resolve the
executable path at launch, so moving the installation between retries
leaves the same request identity. A quoted external command retains its
own argv.

On Linux both workers and filters execute [`/proc/self/exe`](https://man7.org/linux/man-pages/man5/proc_pid_exe.5.html)
directly. This keeps an open shell on its running image across an atomic
replacement. [Reading the link as text](https://github.com/anomalyco/blood/blob/v0.0.28/std/sys/fs/os.blood#L1115-L1135)
can return a name ending in ` (deleted)` after replacement. Resolving that
name can fail after a request key has already been admitted. On macOS
Blood resolves the executable path at launch. A replacement at that
path can supply the worker and filters. Keep their protocols compatible.

The [Darwin adapter](../native/macos.h) starts attached programs suspended,
transfers the terminal and resumes the child. It supplies a jobs snapshot
over a bounded socket pair before spawning any filter. A short write
fails admission to the pipeline. Existing redirections on Darwin check
the regular file type and inode before and after opening with no final
symlink traversal. Linux pins the inode through the open with `O_PATH`.
Use trusted directories. A concurrent path replacement on Darwin can
reach the nonblocking open before the identity check rejects it.

[Darwin notifications](../native/macos_watch.h) watch the directory
vnodes and current journal and capture files. Re-arm after a directory
change before reading again. In both backends the durable cursor and
byte counts decide what is visible. No wakeup alone authorizes delivery.

## Cell and team boundaries

An independent checkout owns its own store. Joining it resolves the
private home and registers the process under both its local and team
label. The two registrations check their original device and inode on
exec. A name and an instance identify a cell in one trusted team.
Neither the instance nor presence authenticates a process.

Cell creation reserves a name and then a base. No path acquires those
locks in reverse order. The Git fetch uses an absolute local path,
`--depth=1`, no tags, no submodule recursion and no `FETCH_HEAD`.
The saved base and the writable checkout have separate object stores.
Only the final rename makes a cell visible. Re-entry never calls
checkout. [Review](cells.md#review-without-merging) builds a temporary
index and checks the entire patch against the original commit. This
guards against partial output and missing objects. It assumes a
stationary work tree during review.

A [guest task](cells.md#keep-the-receipt-on-the-host) resolves the cell
in the caller's team at admission. The plan stores the actual launcher
argv, including network mode, absolute work path and a versioned binding
to the name, instance and both directories (`work` and `.git`). Each
directory contributes its device, inode and creation time in nanoseconds.
Inodes alone can be recycled during a fast remove and restore. The host
launcher compares the same values and host metadata again at dispatch.
An older client that rewrites the job preserves the binding in argv.

This assumes trusted launchers and stable host metadata and paths while
checking and sharing the checkout. Creation times can be coarse or
restored. The check gives no lock or content guarantee. A direct
`cell vm` or `cell box` stays a foreground command. Ordinary
`task KEY -- PROGRAM` always uses the literal program. A Bash wrapper
that resolves a cell by name at execution can pick up a replacement.

For a team delivery with a literal key, first check the team receipt, then read one
complete local stage, then publish the copied bytes to the team. Each
operation releases its store lock before the next one starts. A racing
sender may win between the two team observations. The final insert
rechecks identity inside the same transaction as ordinary mail. Once
sent, reads and acknowledgements never follow a job number into another
store. An attachment from outside a cell retains the older wire format.

## Fresh mail and durable identities

A message ID resolves to one immutable envelope for the lifetime of the
home. Acknowledging it removes only the pending entry. Binding a new
envelope to an old ID would redirect delayed reads and acknowledgements.
See the [mail decision](https://github.com/thehumanworks/blush/issues/116#issuecomment-8263060591).

The `+` and `+topic` forms occupy only the new-ID slot. Under the destination
lock, a fresh send uses the next write position. A generated reply starts
from its parent's immutable position. Both operations skip occupied names,
including those created by old clients. The optional topic, separator,
kind, two decimal 64-bit numbers and collision separator fit the existing
96-byte limit.

A reply stores its generation request alongside the envelope. The same
request walks the same occupied names and checks the entire matching
envelope before consulting pending state. This still works after a lost
receipt, acknowledgement or event expiry. An earlier literal reply can
have the same spelling but lacks the generation request. It can be retried
only with its literal ID. A fresh send has no parent to disambiguate a
retry, so every execution requests a new delivery.

## Notifications

A prompt starts its own change cursor under the home lock and watches the
KV directory for modifications across log rotations. Inotify is a wakeup
hint. The durable event sequence decides what to show. The prompt retries
a busy lock without blocking input and never acknowledges a message. New
events include background mode and an optional exit code. Older entries
default to foreground with no code. Notifications reveal only sanitized
routing labels, message IDs and the current owner's final background states.

The editor waits for stdin, a resize or a store change. No idle database
polling is needed. A notice clears the visible prompt rows and redraws the
same draft, cursor and partial input.
A linear Blood value owns the watch descriptor. A lost watch leaves the
prompt usable and points to `home` for recovery. See [notices](../notices.blood)
and the [PTY fixture](../tests/notices.py).

[Prompt layout](../prompt.blood) maps byte offsets in the original command
to screen cells at grapheme boundaries. Styles consume no cells. Full rows
wrap naturally so the terminal can reflow them. A wide glyph with one cell
left starts on the next row. An insertion point just past the right margin
gets a temporary empty row. Enter drops that row and leaves the cursor at
the end of the command before handing off to the runner. The editor restores
terminal auto-wrap at each prompt without modifying program output.
The [narrow terminal test](../tests/wrapping.py) checks rendered rows, cursor
position and scrollback separately from the captured bytes.

On resize, tmux 3.6 through 3.8 count the padding cells of wide glyphs
again during reflow. [3.8a restored their zero width](https://github.com/tmux/tmux/blob/3.8a/grid.c#L645-L648).
Blush reads the version set by the pane and compensates only when
locating the old frame on those affected releases. All versions account
for an empty cell before a wide glyph at the margin. The new draft always
uses normal display widths.
If a terminal has already moved rows into scrollback before reporting a
resize, the editor can only repaint the rows still on screen.

## Terminal ownership

The [editor](../editor.blood) distinguishes a paste frame from typing.
Only a complete, valid payload can change a draft. One final CR, LF or
CRLF is removable only for a nonblank line at an empty prompt. While
guarded, the decoder keeps tracking incomplete keys, UTF-8 and paste
markers across reads. It discards the rest of a burst before showing an
editable draft. Cancellation inside a frame must still consume its end.
At raw submission the shell checks for queued bytes and hangup again
before handing over stdin. This observes the queue at a point in time.
It cannot infer a writer’s intent or wait for every future arrival.
On detecting malformed or multiline raw input, the editor stays in raw
mode and pauses. It ignores text, Return and recovery keys already in the
rejected input. After displaying the pause it accepts Ctrl-C to resume
or Ctrl-D to exit outside a frame. It drains the buffered and queued
suffix before a new prompt or parent shell can read stdin. Neither a
resize, a notification nor a signal can implicitly resume input. The
writer must finish sending the rejected input before issuing either key.
See the [split-input tests](../editor_tests.blood) and
[live terminal checks](../tests/notices.py).

The kernel can discard a suffix in canonical terminal mode. Source
documents for scripts and batches therefore require non-terminal input.
Preflight checks a known native use before earlier effects. The shared
reader checks again before the first byte. A script read from a file can
still pass terminal input to a foreground program. Pipes need a complete
writer since EOF alone cannot prove that a producer succeeded.

`interact.blood` selects an explicit foreground-only path. On Linux the
spawn actions put the child in a fresh process group and give it the
controlling terminal before exec. The parent waits with stop reporting,
then restores the foreground process group, terminal modes and shared file
status flags. A stopped leader remains a child of this prompt. The prompt
remembers its modes and can resume exactly that group with `fg`. This
session-local handle never becomes a durable PID reference. The foreground
path has no access to output capture or the job store.

## The launch boundary

CLI arguments for saved launches and script input must be UTF-8. Blood's
text view of OS arguments replaces malformed bytes with U+FFFD. When that
character occurs, Blush checks the original bytes before executing the
command or any earlier script line. This keeps a valid U+FFFD distinct from
an unrepresentable name and leaves the request key unused on rejection.
Pass binary data in a file or pipe. Captures remain byte streams.

1. Parse the entire line. Bare job names have meaning at the start of a
   pipeline and in designated job operands. The editor and `parse` use
   the same parser as execution. Byte spans are half-open.
2. Serialize admission under a per-home lock. A matching owner and request key
   returns the earlier job before checking the availability of old input.
   Different plans conflict. A new stable KV batch records the queued job,
   key, live and recent indexes, and capture order.
3. The caller holds a dispatch lock from before publication. A background
   supervisor starts in its own OS session and acknowledges over a pipe only
   after taking a separate lease. A foreground caller supervises directly.
   Waiting for a slot, spawning, streaming and writing to a terminal all happen
   outside the store lock. [`task KEY --wait`](../tasks.blood) takes
   the same background path as a detached task. The caller releases
   dispatch before waiting so a lost queued worker can be reconciled.
   Changing the caller's wait preference cannot change the stored plan.
   A joined duplicate keeps the duplicate flag in its final report.
4. Only the worker that commits `Queued → Running` may launch the pipeline.
   It holds a slot and the job lease through the final durable state change.
   The adapter passes each argv directly to `posix_spawnp`, sets the working
   directory and PWD, and drains both streams. Stages inherit the environment.
5. Completed captures are synced before the final stable KV write. A receipt
   remains valid even when its bytes expire.

| Observation | Decision |
| --- | --- |
| Queued, neither dispatch nor worker lease held | Cancel without launching. Probe dispatch first to avoid a handover race. |
| Fresh foreground request cannot acquire its worker lease | The submitter owns dispatch and cannot delegate this job. Commit cancellation and return status 130 without launching. |
| Running or cancelling, worker lease lost | Record `Unknown`. Never infer success, failure or permission to retry from a PID. |
| Cancellation requested while queued | Commit `Cancelled`. A stale reservation loses. |
| Cancellation requested while running | Publish the stop marker before recording `Cancelling`. The actual outcome decides whether completion or cancellation won. |
| Already terminal | Reject all subsequent transitions. |

A worker may disappear just before or just after an external effect. These
histories look identical to a recovering shell. Replaying the request could
repeat a file write or a deployment. A new launch needs a new intent.
Slot counts apply to supervised jobs. Orphaned children are outside that guarantee.

### Nested work

A recorded stage inherits `BLUSH_WORKER` with its job number and the device
and inode of the open capture directory. The launcher sets it only in the
child environment. [The parent check](../worker_parent.blood) rebuilds a
numeric path in the current home, checks the directory identity, a reserved
phase and a held lease. The marker confers no permissions. Its absence or
a stale or foreign value leaves ordinary scheduling in place.

[Foreground admission](../commands.blood) resolves existing keys and
conflicts before refusing capacity. With a live parent, a fresh request
takes an actual slot before publishing. It passes that same lock to
the normal reservation path. While the pool is full it releases the
store between attempts, rechecks the key under the lock and gives up
after about a second. No capture is evicted for a refused attempt.
Another caller can still publish that key. Storage delays can extend
elapsed time. Execution timeouts apply separately.

[Implicit waits](../job_wait.blood) on the parent itself fail immediately.
A batch member can inspect its batch but cannot resume an active batch
that needs that very member to finish. A nested wait on an existing queued job or a set of queued batch members
can stop after the same grace period. The wait observes all targets under
the lock before declining. A job that has started can never return to
the queue. Giving up on the wait leaves the job alone. A detached child
can survive parent cancellation and produce effects later.

An explicit finite wait uses the caller's deadline. This guard covers
direct same-home nesting with the inherited hint. It cannot infer all
dependencies in running pipelines, across multiple ancestors or homes,
or after an environment reset. The slot count stays at four.

### Local job names

[The parser](../parser.blood) records a trailing `& %name` as
`job_binding` with a source span. It records uses in `job_refs` with
zero-based argument indexes in the first stage. Static inspection can
describe a single line without knowing the surrounding session.
[Name checking](../job_names.blood) visits every branch before execution.
Standalone background launches, `let --id` and `let --any` can declare names.
A direct handoff creates mail and cannot declare one.

The script compiler uses declarations without IDs. A separate runtime
table gets a launch entry after the worker takes the lease and acknowledges
dispatch. Each source name can be bound once. A failed launch of the
program itself can still leave a valid receipt with diagnostics.
Resolution replaces only the parser's marked operands with numeric
references. It never reparses an expansion or queries recent history.
For a handoff, preflight allows space for the largest numeric ID.

[Generated checks](../job_names_tests.blood) apply independent launch
receipts to the same parsed script and check the resulting arguments.
[Process tests](../tests/named_jobs.py) use two identities and the same
name, inspect saved bytes, send stage diagnostics and cancel a job.

### Recovering an existing job

`let --id %name KEY` uses the same indexed read and reconciliation as
`inspect --id KEY`. The key is a literal operand. The parser emits a
`job_binding` and leaves `request` empty, so the line cannot admit a job.
A lookup binds only the returned ID. A missing key leaves no entry. Two
names may resolve to one receipt, so selection and exclusion compare
resolved IDs. Failed jobs remain observable without interrupting recovery.

[Generated cases](../keyed_launches_tests.blood) include numeric keys and
keys that resemble flags. The [process test](../tests/recover_names.py)
discards both launch replies, changes the checkout and checks local names,
independent identities, cancellation, delivery retries and capture eviction.

### Keeping one selected result

Plain `let` binds text during compilation. `let --any` stays in the
execution plan. It resolves names, subtracts exclusions, then uses the
same observer as `wait --any`. Preflight rejects an empty set when the
operands already establish that. Different names can denote the same ID,
so runtime checks membership and subtracts again after resolution. Only
the remaining IDs are looked up. Selection preserves their order.

The declaration takes the ID directly from the returned job. It reports
success even for a failed job so later lines can inspect that failure.
No result means no new binding. Both sides of a conditional reject
declarations. No hidden cursor or global list of consumed IDs is needed.
The [generated test](../select_jobs_tests.blood) compares subtraction
with an independent ordered list over numeric receipts. The
[process test](../tests/select_jobs.py) changes readiness between
selection and use, then checks the exact bytes delivered to a peer.

### Reviewing a saved invocation

The [invocation reader](../invocation.blood) checks the owner before
projecting a request. A different owner sees the same miss as for an
absent job. As with the mailbox, identities route requests within a
trusted home. Anyone with access to that home can select another label.

The reader shares ID validation, request index checks and legacy snapshot
decoding with inspection. It returns before launch diagnostic repair and
lease reconciliation. It never opens a capture or the old working directory.
The home lock is released before JSON encoding or terminal I/O. Only the
explicit read returns the argument arrays and paths. Terminal control
characters and direction markers use JSON escapes so decoding restores
the original words without displaying the controls.

The [generated cases](../invocation_tests.blood) store a running request
with no live supervisor. Reading it by number or key must preserve its
phase and the database sequence. Decoded arrays must match the original
stage boundaries and words, including empty and multiline arguments.

### Recovering a keyed request

Admission writes the owner-scoped request key and job together in the
same stable batch. Both retry and `inspect --id` read that index under
the store lock. A hit must resolve to a nonzero ID and a job with the
same ID, owner and key before capture repair or lease reconciliation.
A mismatched or dangling entry is a store error. Only a missing entry
permits admission, and only on the submission path.

The lookup never acquires a launch reservation. Like numeric inspection
it can reconcile an abandoned job. It releases the store before building
the report and emits no key, command arguments or working directory.
The mapping survives capture eviction. A miss represents one observation
and cannot rule out a concurrent submission. Identity scopes lookups
within a trusted home. It does not authenticate the caller.

On a named launch, the parser reads a literal `--id` after `& %name`.
It expands one data word under the ordinary script budget and validates
the label before execution. The parsed request and its byte spans are
separate from argv. The shell copies the key into the launch options
for just that pipeline. The usual invocation comparison includes resolved
numeric input references. It excludes local names and script position.
An existing key with a different plan is a runtime conflict. A script
does not reserve a set of keys during preflight.

Both fresh dispatch and a matching duplicate [bind the receipt](../commands.blood).
A duplicate has no dispatch guard and cannot start a worker. The
[Blood checks](../keyed_launches_tests.blood) drop the dispatch lock
before and after reservation and require the retry to bind the original
cancelled or uncertain job. The [process test](../tests/keyed_launches.py)
kills a script between launches, races two retries and counts each
external write. Unkeyed lines keep their ordinary effects.

### Continuing a batch

The driver holds no queue of its own. Each turn reads the durable prefix
under the same lock as ordinary job admission. Only that prefix can select
the next position. One stable write publishes the extended index, job,
capture slot and feed entry. The driver releases the store before
dispatching or waiting. A second driver can continue from the same plan.
Neither driver can launch an item it recovered from the index.

The first accepted item binds the name to the owner and a digest over
typed, ordered inputs, including width, per-item timeout and the path,
device, inode and available creation time of the working directory. An
inode can be reused after deletion. Where creation time is absent or
coarse, this check can miss a replacement. Within a running driver the
worker inherits the directory itself as for ordinary launches.
Formatting differences in
the input JSON are immaterial. This checks the request, without freezing
the environment or project files. The stored index contains all keys
and the admitted IDs. A job carries its batch and item name in a binding
that ordinary request keys cannot spell. Recovery validates that binding
and the owner before reconciling the job.

Only a caller with the matching plan can advance the prefix. Inspection
reconciles abandoned leases. Cancellation durably closes admission first,
then requests cancellation of each live job. A second cancel can finish
that work. An uncertain launch permanently consumes one slot in this
batch. Width counts live and uncertain jobs together. A full home can
interrupt admission at any prefix, including zero.

### Foreground admission

For a new foreground job, [admission](../commands.blood) keeps the
store open across the queued write and a nonblocking attempt to take
the job lease and one of four slots. With both guards in hand,
[reservation](../worker.blood) commits `Running` in a second stable
write. A busy slot pool leaves the job queued. The supervisor releases
the store before waiting and reads the current job again before making
a delayed reservation. A duplicate receives no dispatch guard and
cannot enter either launch path.

While all slots are busy, foreground and detached supervisors probe
the slot locks every 40 ms. A process can release a slot without writing
anything. The first failed wait also checks for cancellation and arms
the store watch under the same lock. Thereafter a hint prompts a read
on that tick. Six quiet ticks force a read even without a hint. These
intervals exclude scheduling delays and time spent acquiring locks.
If registration would exhaust available descriptors the supervisor
continues polling every tick. Losing an armed watch stops the attempt.

A slot alone never authorizes launch. The supervisor checks the watched
store under lock, reloads the job and samples a pending foreground
interrupt before committing the reservation. It drops the watch before
starting the pipeline. The [queue tests](../tests/queue_wait.py) release
a slot without a write, cancel with all slots occupied, and race both
conditions. The [terminal test](../tests/terminal.py) interrupts the shell
after it has a slot but before it can read the store.

This removes one store reopen and the directory sync it requires.
Observers may first see the job already running. They still receive the
ordered queued and running events. A crash between commits leaves
queued work that can be cancelled safely. Losing the lease after the
reservation yields `Unknown` even if the child never started. Waiting
for a slot, executing the program, and writing the response all happen
outside the store lock.

The [admission loss test](../lifecycle_tests.blood) exercises the actual
KV operations in a memory filesystem and retries without either guard.
The [process test](../tests/query_races.py) takes the store lock while a
foreground child runs, checks that the three other locks remain held,
then kills the supervisor and verifies a single launch after a keyed retry.

For foreground execution and `wait`, a cancelled job returns 130. A
`Done` job preserves any recorded nonzero code. Zero requires both
`Done` and a recorded zero with the reason `finished`. All other
combinations return 125. The row reader uses the same success rule.
The [status test](../runner_tests.blood)
checks all six phases with no outcome and with each possible exit code.
Successful background admission and inspection acknowledge the request
independently of the job's eventual status.

## Decoding a Git change

The caller explicitly selects `records git-status` for
[porcelain v1 with NUL delimiters](https://git-scm.com/docs/git-status#_porcelain_format_version_1).
Splitting a byte stream on every NUL would turn a rename or copy into
two records and could interpret the source name as a status header.
The [Git writer](https://github.com/git/git/blob/master/wt-status.c)
emits the destination first. An experiment with a staged removal and
`git add -N` also produced `DA`, `DR` and `DC` on Git 2.56.1. Unknown
combinations fail before they can consume another path. There is no
program-name detection, Git invocation during discovery, or plugin loader.

The JSON and Git paths share one bounded reader and the same backpressure.
The Git decoder returns a split offset when a second field is needed.
The reader advances its search past the first NUL while retaining both
fields in the same buffer. The offset is relative to the unconsumed
change, so removing earlier records does not invalidate it. Each
iteration consumes a delimiter, reads more input, or terminates.
The raw change and encoded row separately respect the 1 MiB limit.
Only a complete change increments the row counter. Empty input is valid.
Non-UTF-8 paths become tagged base64 objects. No byte normalization or
shell parsing occurs.

An unsuccessful stage prevents success of the whole live pipeline.
For saved input, admission first checks the key and stream retention.
It also checks the producer's outcome and stdout redirection before
either path conversion or filtering a saved conversion's stdout. An ordinary
byte copy is independent work. Blush does not trace data through
arbitrary external commands. Always inspect the original receipt.
This adds no stored plan fields. The filter uses the same executable
selection as the other built-in records operations.

## Exporting a path list

`records paths0` accepts the projected path values. After each successful
append the buffer contains one NUL per row, always at a name boundary.
Every name has positive length and no NUL. Before appending, reserve one
byte for its terminator within the 1 MiB limit. A tagged byte name has
exactly one key, including duplicates in the count. Standard base64
decoding checks padding and trailing bits.

Only EOF after successful validation starts a write. This prevents a
malformed late row from sending a valid prefix to a tool. It cannot
guarantee delivery once writing starts or tell the reader that another
process succeeded. Only the supervisor sees all stage outcomes. For
effects, verify a completed selection first. Use a consumer that takes
literal names and check its behavior on empty input.

## Search and marker waits

[Search](../search.blood) takes a bounded page of job metadata, drops
the store lock and reads 64 KiB windows. One page can scan the first
8 MiB, any retained suffix and the overlap needed for a 1024-byte match.
Repeated reads count toward the 9 MiB limit. The cursor names the next
untested start in producer byte coordinates. It carries no query or log
text. Keep the same query, target and home. An intervening eviction can
change coverage. The [Blood property](../search_tests.blood) compares
paged matches with an exhaustive scan across generated binary data.

The [waiting form](../search_wait.blood) arms watches before sampling.
It retains at most one literal minus one byte across reads and discards
that overlap at a gap. A wake is a hint to resample. A single deadline
covers store contention, backlog and subsequent reads. Each reader has
its own position. A successful match can be historical. The shell never
infers liveness or restarts a task from the text. See [saved output](../tests/search.py)
and [service lifecycle](../tests/search_wait.py).

## Job queries

In `jobs | records each`, the dashboard supplies input and the first
filter is stage 1. Only unquoted native filters can follow this source.
The parser checks the entire pipeline before the shell opens a home.
Standalone `jobs` keeps its terminal table and creates no query job.

Admission resolves a request key first. For a new query the store lock
covers reading the 16 most recent IDs and up to 20 additional live IDs,
reconciling their phases, then assigning and publishing the query ID.
The resulting array contains only dashboard summaries. Encoding includes
a final LF and has a 64 KiB limit. A later job cannot enter the snapshot,
even if the query waits for a worker slot.

The foreground supervisor holds the array in memory. The Linux adapter
writes it to a close-on-exec memfd, rewinds it and duplicates it onto
the first filter's stdin. This avoids blocking on a full pipe before
the reader exists. No snapshot file, argv payload or environment variable
is needed. Normal output capture and redirection rules apply. A filter
that copies its input saves the array in the job's output.

The plan compares `jobs_snapshot` and the filter argv, independent of the
changing dashboard. The field defaults to false for older jobs. The first
filter runs as `--private records` so a plain `records` pipeline still
conflicts on RC.1, which ignores new fields. An immutable marker in the
same admission batch preserves the source if an older client rewrites
the job during cancellation or recovery. The executable name alone cannot
authorize a snapshot. Use a query-aware build for retries. RC.1 cannot
distinguish a literal invocation of the internal filter with identical
arguments. A retry reads the original receipt even after output
expiry. The existing lease rules apply if the supervisor disappears.
Background queries would require transferring the input to another process.

## Reviewing a script before execution

[`scripts show`](../scripts.blood) resolves the file’s parent separately
from the working directory. It reads a bounded regular file without
following a final symlink. Terminal output quotes control-bearing source
as a JSON string so a literal escape sequence and the character it
represents remain distinguishable. The JSON form preserves exact bytes
when decoded as UTF-8, including line endings.

[`scripts run`](../script.blood) compares the digest of one owned
buffer with the caller’s expected value, then uses that same buffer for
the normal file-script preflight and execution. It never reopens the
path between comparison and parsing. A valid digest grants no additional
permissions. The script can change its own file, tools and environment.
The [review workflow](../tests/scripts.py) checks a same-size replacement,
an invalid final line and a script that overwrites itself mid-run.

## Locating a script failure

Only `script -` reads source from stdin. Each read requests at most the
remaining allowance plus one byte. At the limit that final byte
distinguishes an oversized input from EOF. The [reader test](../script_input_tests.blood)
checks acceptance, content and consumption across small bounds. File
and stdin sources share the same parser and executor. The stdin path
rejects terminal commands during preflight, including skipped branches.
Before opening a session it replaces fd 0 with `/dev/null`. This keeps
a child from rewinding a seekable source or reading later appends.
Ordinary file scripts preserve the caller's stdin.

Script compilation numbers physical lines before removing comments, blanks
and bindings. The compiled step keeps the line number with the parsed chain.
Every step is checked before session setup. A failure during preflight has
no executing branch. At runtime a skipped branch preserves the previous
status and location. Entering another branch resets both job and stage.
The diagnostic is emitted only after the chain stops, so a recovered
builtin failure cannot be mistaken for the terminal error.

`finished_status` computes the status and responsible stage together.
[Generated pipeline tests](../runner_tests.blood) compare it against the
raw adapter rule. Launch failures use the stage that failed to start.
For foreground interruption, the last stage reporting SIGINT is used when
available. Supervisor deadlines, cancellation and file errors have no
responsible stage. These coordinates never change stored jobs or retry keys.

The process holds the working directory. Blood records its absolute name
for display, request identity and the child's PWD. On `cd` the adapter opens
the requested directory, checks the resolved name against that descriptor
and changes directory with `fchdir`. Only success updates the session.
A detached worker inherits that reference before it acknowledges the job.
This relies on a single command loop per shell process. Concurrent pipelines
have their own supervisor processes.

Before a new launch the adapter compares the device and inode of the
working directory to the saved name. If the name leads to another directory,
the outcome records `directory_replaced` with no stage started. A failed
lookup records `directory_unavailable` and preserves the launch errno or
redirect status. Direct terminal launches check the same binding. Reads
and matching retries use the recorded result. A job's saved path cannot
certify the contents or source revision of that checkout.

Relative redirects and stage launches use the process directory, even if
the path changes immediately after the comparison. The [race fixture](../tests/pipe_race.c)
swaps checkouts before the first open and checks both stages and redirects.
An absolute operand, a symlink or a parent traversal can still refer to
something else. The shell gives no snapshot guarantee for directory entries.

If the caller lost its directory or its path cannot be represented,
[the session](../main.blood) can have no pathname. Home access and absolute
`cd` still work. Job admission, terminal launch and relative `cd` require a
usable path. The caller's PWD is never used as a substitute. Before a
directory change, Blush resolves the session home. For an alias such as
`/proc/self/cwd/state`, children inherit the resolved `BLUSH_HOME` to
keep the shell and its workers in one store. A stable alias can also
name a directory with a non-UTF-8 physical path. The adapter verifies
the home identity across the change. If the check or environment update
fails, it restores the old directory. If restoration is impossible the
shell exits 125 to avoid switching stores. Use a stable, trusted home
outside checkouts that move or get deleted.

On Linux, `O_PATH` can pin a directory without search permission. An
absolute output path would bypass that directory descriptor. For absolute
outputs the adapter checks traversal of the pinned directory before opening
the target. Relative opens already require traversal. A subsequent directory
change or spawn failure can still leave a created or truncated file.

The [job report](../reports.blood) computes `failure_stage` from that
same rule at read time. Only a completed job with one status per planned
stage can yield a number. This keeps prior receipts readable without a
migration. A number says which stage determined the status. Retention,
diagnostic size and permission to share remain separate checks. Compact
job summaries and private outcomes keep their existing shape.

The [stage reader](../stage_output.blood) resolves either a job ID or
the caller’s indexed request. Both `stderr task:KEY` and `stderr --id KEY`
use that same request lookup. The `task:KEY` selector also works with
`send-stderr` in the same job position. Blush selects `failure` from the receipt
used to locate the capture. A key that looks like a number is still a key.
If attribution is absent, the read returns `no_failure_stage` without
opening the capture. The ordinary numeric reader then enforces stage
boundaries and retention. No read falls back to a multi-program log.
The preview carries a concrete job ID and stage. Local and team sends
resolve the same selector from the stored job before checking for a
duplicate. Only the numeric coordinates enter the message. Explicit job
and stage numbers allow a retry without looking up the job at all.

## Storage and observation

### First use

Creating a directory and making its name durable in its parent are
separate operations. One shell can stop between them. Another can see
the entire path and start work. Before KV bootstraps a store, Blush
therefore syncs each parent of the home under the store lock, even for
an existing empty home. The walk stops at the root, a device boundary
or a symlink after syncing its target. Existing mount points and symlink
targets must already be stable. The original creation sync also covers
callers such as cell creation that can finish without opening a store.

The pinned KV engine syncs the home before publishing its first manifest
and `CURRENT`, including when an empty store directory already exists.
Once `CURRENT` exists, the next opener skips the ancestor walk. KV still
validates the store and applies its normal recovery barriers. This assumes
an existing published store is reachable durably. It cannot repair a
concurrent move, a changed alias or an earlier version’s missing sync.

In [the bootstrap suite](../bootstrap_tests.blood), Blood cuts execution
before and after each mutating filesystem operation in a real first keyed
admission. It reopens after eight simulated crash choices per cut. A
second sweep injects individual I/O failures with and without a crash.
Failed syncs can lose dirty pages. A successful receipt must preserve its
ID and cannot return a second dispatch guard. A failed attempt can leave
a recoverable job or permit a fresh admission. The next crash must
preserve that result too.

SimDisk persists new directories immediately. A separate fixture starts
from a visible empty store and uses unsynced sibling filenames as witnesses
of each directory sync. It cuts power immediately after opening the store,
before a job can sync the home. An unrelated unsynced control must disappear
under at least one of the 16 crash choices. The [host test](../tests/tasks.py)
races four first submissions and checks an actual external write. See
[the traced calls and measured cost](benchmarks.md#first-use-recovery).

### Retained bytes

At admission, live job IDs and their saved inputs are pinned, including
the new input. At most 20 live jobs plus their sources fit within 64
capture slots. There is always an eligible victim when the ring is full.
Expiration unlinks old streams before the new admission commits. A crash
in this interval can expire bytes early. Readers see an explicit missing
state. Metadata remains available.

`home --storage` shares the admission selector and the stream state
function. It enumerates at most 64 slots under the existing store locks.
It considers the live index as recorded, including saved input IDs.
It neither probes leases nor reserves the candidate. The forecast assumes
a successful new admission with no saved input. An admission may skip
an additional entry to protect its own input. A replay takes no slot.
Live workers can write while this reader samples file lengths. Missing
files stay distinct from empty files, and cancelled jobs can own slots.

Direct preview dispatch skips creating a home. KV currently opens its
journal for writing and may repair it on open. The scoped `StorageFs`
layer restricts both locks and the journal to existing read-only files,
blocks repair operations, and suppresses close-time sync. Lock contention
returns `storage_busy`. A torn journal that requires repair returns
`storage_unavailable`. Only the regular opener can perform that repair.
The locks are released before any terminal or pipe writes. OS file access
times can still change. Neither prompts nor other commands inherit this
layer. When upgrading KV, trace both clean and interrupted previews and
recheck the normal opener on that same interrupted home.

Each program has a separate stderr pipe. A writer at the terminal shares
one bounded echo buffer, so the first eligible pipe rotates between reads.
Combined stderr reflects observed read order. For multi-stage jobs one
extra file holds each stage's final 16 KiB in stage order, without padding.
The stage counts determine disjoint byte ranges. The 32-stage bound adds
at most 512 KiB per capture or 32 MiB per home. Private jobs allocate no
such rings. A supervisor I/O error invalidates the stage excerpts, and
eviction drops all of them with the aggregate.

The last 64 KiB beyond the prefix are buffered in a ring only when needed.
On finalization a contiguous overflow extends the prefix. Otherwise a
separate tail file holds the suffix in producer order. Original byte offsets
remain valid. Successful reads return a single contiguous range. Raw saved
pipes require the full stream. Eviction unlinks both extents. Even a partial
write counts every byte received from the producer.

A job transition or message mutation writes the same batch as its event
and the new high-water mark. Duplicates publish no events. The next
cursor advances past invisible mail but never past the next visible item.
Each ring slot contains its own sequence so a stale slot cannot masquerade
as a valid event. Polling checks live leases first, allowing a lost worker
to produce an unknown outcome without requiring a separate lookup.

[Home scope](../home_scope.blood) compares a checkpoint before a read
or acknowledgement. Direct `home --scope` and `home --expect`, including
their `--native -c` forms, inspect directory metadata without bootstrapping
a home or opening the database. A prompt or script still sets up its
session normally. A nested CLI decides for itself whether to open a home.

The `s1.` value covers the label, local directory and effective team
directory selected by [cell routing](../cell_commands.blood). Each
directory contributes its device, inode and creation time where available.
Labels exclude the field separator. Paths and message data stay out of the
digest. The first 16 bytes of BLAKE3 are hex encoded. A lost team route
can turn a team operation into a local one, so even a local session
with an identical label must fail the comparison then. Directory IDs can
repeat. This assumes a trusted, stable filesystem and gives no guarantee
against concurrent replacement. A comparison has no effect on later
commands outside its conditional.

`home --resume` reads the current identity's pending message IDs, reconciles
the bounded live index, then reads the change cursor under the same lock.
A lost worker is therefore either in the view or discoverable after its
cursor. The reader walks the ring backwards until it finds six terminal
events for that owner or reaches its floor. It checks the stored job owner
before projecting any task label. Batch addresses stay internal. The
exclusive lower bound describes the event interval, including when newer
traffic has evicted older results. A legacy job with no retained event may
still be discoverable by name or history.

After releasing the lock, the shell samples each live capture's retained
prefix length. A missing file is distinct from a present zero-byte file.
The service offers an output selector only below the prefix cap. There is
no persistent reader position or automatic acknowledgement. A producer
can finish or its bytes can be evicted before the next read. The consumer
must still handle terminal events and stream gaps.

`home --wait` reads a page and registers a kernel watch under one
store lock. It releases the lock before sleeping. After a wake the reader
checks that the path still names the watched directory before reopening
the store. The kernel only signals when to look. A hidden prefix can be
skipped within one call, but expiry always uses the caller's original
cursor. Empty wakeups and lock retries share one monotonic deadline.
While jobs are live the reader checks leases at most 250 ms apart when
idle, since a dead supervisor can lose a lease without writing an event.
With no live jobs the reader can sleep for the remaining budget. The
timeout bounds intentional waits. Opening the store and reading a page
can still take time. Keep the home at a stable path during use.

`wait --any` uses the same registration rule, monotonic deadline and
250 ms lease check. Each observation reconciles just the requested IDs
in argument order under one lock. The first terminal job wins, but every
ID must resolve. Duplicate IDs count toward the input limit of 20 and
are reconciled once. The reader releases the lock before reporting or
sleeping. Completion remains visible to all peers. The caller keeps the
outstanding set. There is no new cursor, queue or durable reader state.

`wait JOB` and a duplicate live foreground request use this observer with
a single ID and no time limit. An already terminal job needs no watch.
At registration the reader tests for enough spare descriptors for a
dispatch and lease check plus a batch of new level-zero tables. KV
keeps a descriptor per table. If the initial watch would consume that
space, an unbounded reader polls every 30 ms for the rest of the call.
A bounded reader reports `watch_unavailable`.
After successful registration, both fail on watch loss. Falling back
then could silently follow a different store at the old path.
The check covers ordinary table rotation. A growing store can still
exceed the process file limit and cause an I/O error.

`output --wait` watches both the store and the job directory on one
inotify or kqueue descriptor. The reader records each watch ID by role and checks
both before reopening the store. That also catches a parent rename or an
exchange of directory names. A supervisor writes the capture outside the
store lock, so the reader arms the watch **before** sampling bytes. Only
an empty live window can sleep. Writes to the opposite stream alone never
force a store reopen or reset a deadline. Status commits wake quiet readers.
The lease check covers supervisor death without a commit. No byte write
adds an event to the workspace feed.

`await` reuses this descriptor for up to 20 inputs. Each distinct live
job adds one directory and a mask for stdout, stderr or both, including
when a key and number address the same job. Linux filters inotify events
by watch ID. Darwin subscribes to the selected files and refreshes file
subscriptions on directory changes. Readers check the identities at
registration, before reopening the store and before delivering from a
watched set. If a watch fails, keep the original arguments. For a single
nonblocking observation, use `await 0`. A terminal capture or an already
ready job or delivery makes a new watch unnecessary.

The runner keeps at most one pending echo chunk per stream. A slow terminal
can apply backpressure to that stream. Other jobs have separate supervisors.
On Linux the supervisor can reopen a pipe with independent nonblocking
flags. On macOS a duplicate shares those flags with the caller. Another
writer can also take all the free space after a successful readiness check.

The [Darwin pipe writer](../native/pipe_writer.h) starts only when a pipe
has bytes to echo. There is at most one writer per output stream. The
supervisor lends it the existing 32 KiB buffer and waits for an acknowledgement
alongside the other descriptors. The supervisor cannot reuse the buffer
or report success before that acknowledgement. On failure or cancellation
it cancels and joins the writer before closing the pipe. Bytes already
written to a destination remain there. The [race test](../tests/pipe_race.py)
lets a second process fill the destination immediately before the write
and checks cancellation, capture, cleanup and the caller's original flags.

The deadline starts at native execution, excluding queue time. Cancellation
and deadlines are cooperative checks around process launches and polling.
A blocked filesystem operation, kernel scheduling or a process in
uninterruptible sleep can extend elapsed time.

## Candidate composition

Each cell scan rebuilds its own temporary index and writes a patch
inside a private staging directory. Blood's `std.sys.run_batch` limits
the read-only scans to four concurrent Git processes. The coordinator
checks their statuses and warnings in input order, applies each patch
to an independent index at the saved base, and folds the resulting
trees in that order. A nonempty patch must change the base tree.
All object writes happen in the fresh clone.

For Git versions that require commits, each pair of trees is wrapped
in two unreferenced commit objects with the original base as their only
parent. No branch moves. Git reads the base's merge attributes from the
index. Only the final checkout writes working files, using the final
tree's attributes. Refusing existing paths also catches two spellings
that would overwrite one another on a case-insensitive volume.
The input and result trees have local refs so ordinary Git garbage
collection preserves the receipt. Publishing the directory is the last
step. The shell never starts a test as part of fitting.

Before publishing a fit, save its result against the private base in a
separate Git repository. A check reserves one ordinary named task with
the cell instance, source identity, base, result tree and literal argv.
Only the admitted worker creates a disposable checkout. It constructs a
commit at that tree with the base as its sole parent. Gitlinks are
rejected. Private attributes disable line ending and filter conversions.
The worker checks the detached HEAD, tracked bytes and index at both
boundaries, using a fresh index each time. The directory must still be
the one it entered. A clean observation and successful program outcome
are both necessary. This assumes cooperative programs and a trusted home.

Publication has two durable boundaries. Record the attempt before Git
can create the branch. On retry an exact direct ref confirms success.
An absent ref after an attempt is ambiguous and cannot be recreated.
An unrelated ref always blocks. Importing a bundle above the base can
leave unreachable objects on failure. No Git operation holds the home
store lock. With files, hold a prepared HEAD verification while Git
conditionally creates the new branch, then release that read guard by
aborting it. With reftable both checks share a transaction. The
[offer model](../cell_offer_tests.blood) exercises lost responses,
concurrent writes, deletion and a moving base. It requires a counterexample
when the create comparison or the lost-confirmation rule is removed.

## Evidence and boundaries

[Blood verify](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/verify)
explores finite models. Tests require an exhaustive verdict and compare
each reachable decision with production code.

- The mailbox model covers 49 states and 735 transitions. It replays each
  transition against the dispatcher and KV engine on a memory filesystem.
  Rejected actions and duplicate receipts must leave the write sequence
  unchanged, including invalid Unicode in a send or reply.
  Eight send variants use the same message ID and body. Both the early
  receipt check and the insert distinguish ordinary mail, a stage,
  each stream, a different cell and a new instance of the same cell.
  Removing the pending check must allow two replies to win.
- The job model covers 137 states and 1,396 transitions for one key, two
  callers, two workers, lost responses, conflicts, cancellation and recovery.
  It checks launch uniqueness and terminal stability against the pure
  decisions in `lifecycle.blood`. Only a nonterminal reservation can
  count as an active parent. Recovery checks cover slots acquired
  before and after publication. A deliberately unsafe retry rule must
  produce a second launch in seven actions.
- The batch model explores three items, two slots, two resumers, lost
  replies, worker loss and cancellation using the production admission
  decision. Trusting a stale caller must admit an item twice. Freeing a
  lost slot must exceed the limit. A separate check crashes Blood's
  simulated disk after a real KV admission and before dispatch. It checks
  the recovered index, job binding, cancellation and feed cursor over 32
  crash choices. The process suite kills a driver, races two resumptions
  and counts the observable effects.
- The change reader model covers 13 states and 22 transitions for a visible
  publication, unrelated wakes and a deadline. The live output variant adds
  an explicit registration step and covers 17 states and 30 transitions.
  The filtered mail variant permits a publication without an updated
  hint and requires a bounded recheck after a hidden write.
  The original two variants exercise the production decision and require the counterexample
  `Check → Publish → Arm` when registration is delayed. They assume a
  functioning watch. [Workspace](../tests/change_wait.py) and [output](../tests/output_wait.py)
  fixtures exercise watch loss, independent readers, lock contention,
  partial writes and history rollover.
- A generated property compares the selected job after every prefix of
  512 job lists with a reverse scan over the six phases. It checks both
  the final observation at zero budget and the live lease check interval.

These models assume serialized, durable store decisions and exclusive leases.
They establish safety within the modeled state spaces. Linux file locking,
process groups, durability across power loss and progress under scheduler
starvation are outside the proofs. The integration suites exercise real locks,
processes, supervisor death, output pressure and terminal hangup.

Run `nix develop -c ./scripts/check` for the full check. During development,
`nix develop -c ./scripts/with-source blood --frozen test --engine native lifecycle_tests.blood` targets
the job model. For a behavior change, add a counterexample or regression at
the smallest boundary that exhibits it, then exercise the real shell. Use a
temporary private home for manual tests.

## Delivering a stage diagnostic

`send-stderr` runs under the home lock. The immutable message carries a
typed job and stage outside the caller-controlled JSON body. Check that
origin and both participants before touching a capture. An identical retry
returns the original receipt without a new event, pending entry or job.
An ordinary `send` cannot supply an origin by copying the preview.

For a new ID, the normal stage reader obtains at most 16 KiB from the
requested stage. The same encoder produces the preview and mail body.
Reject a forced stop, missing bytes or a body over the existing mail limit
before writing. Capture eviction takes the same lock, so either the evidence
has expired or the message, pending index and event commit as one stable
batch. Acknowledgement only removes the pending index. Routing metadata
identifies a delivery mechanism within the trusted home and grants no access.

## Receipt history

A durable submission already indexes the ID under `recent/` followed by
the 20-digit, zero-padded decimal representation of `u64.MAX - id`.
This sorts the newest jobs first. For an exclusive numeric boundary B,
seek to the key for B − 1. Zero gives an empty page. Stop after the
seventeenth index entry, loading at most 16 job records. The extra ID
determines whether to return a continuation. A later submission always
sorts ahead of that range. The historical view omits the extra live-job
append that keeps the short `jobs` list useful for intervention.

When this page feeds `records`, the same admission lock covers the page
read and the new query. The plan distinguishes the dashboard, the first
history page and a page before a numeric ID. `%42` and `42` denote the
same bound. The receipt records the input page's continuation independently
of the filters and output retention. Only the requested bound participates
in retry identity. A query cannot change its own input, and submissions
after page one sort above every remaining boundary.

An older client may rewrite a job when cancelling it. The stable admission
batch saves the history cursor under a separate key so a new reader can
recover both bounds. The history filter's explicit `--private --json`
arguments distinguish it from a dashboard query for older clients that
compare argv. Use a history-aware client for all history query retries.

## Job reports

`reports.blood` derives a view from the saved plan, outcome and current
capture lengths. Program labels are bounded and ordered exactly like the
stage outcomes. References use an unsigned job ID and a known stream.
A report can describe its input without copying command arguments or
reading output bytes. Availability can change between calls. Keep it out
of request equality and persisted records. A metadata read failure yields
`unknown` on that stream so it cannot hide a completed command's status.
Actual byte reads still check retention. Older jobs use the same view.

The opt-in [row view](../rows.blood) changes the stdout field of the
report. The plan, persisted job and retry key contain no presentation
settings. An array is evidence of a successful, completed job with
unredirected stdout. Check the size limit before reading, then verify
the entire window against the final byte count. Eviction between those
operations can make the result expire. A file error, malformed last row
or incomplete read withholds every row and preserves the receipt. Stdout
and stderr availability are sampled independently. The default report
reads neither payload.

## Command discovery

The command catalog links to one [JSON Schema](../result_schema.blood)
for durable reports, outcomes, byte windows and wake results. Links use
local fragments under [Draft 2020-12](https://json-schema.org/draft/2020-12/json-schema-core).
An ordinary job never serializes a schema. `describe result` works
offline, and the [field guide](../site/docs.js) reads the same
[definition](../site/result.v1.json) as an agent. Only advertise a shape
when it describes a single result on stdout. A `--native -c` line can
contain multiple commands with different outputs.

Treat additions as compatible and bump the result version before removing
or reinterpreting fields. The [contract checks](../tests/results.py)
reject undocumented top-level keys in this checkout. The Nix development
shell also validates real replies using `jsonschema`, including a job
accepted by a pre-schema build. Neither the runtime nor building the
native Mac executable requires a validator.

`catalog.blood` supplies static versioned descriptions, builtin recognition,
help and positional hints. The parser checks builtin arity from this table.
After a leading option, use the matching `option_forms` entry's
`arguments` if present. Otherwise use the nonempty `arguments_with_option`
list or fall back to `arguments`. For example, `let --any` keeps its
existing grammar and `let --id` takes a name and a key. The parser,
completions and usage text share an allocation-free lookup.

[Terminal help](../help.blood) measures stdout on each request. The
[index](../help_index.blood) and [topic guides](../help_topics.blood)
distinguish usage forms, prose and runnable examples. The renderer wraps
prose in display cells and leaves examples on one logical line for paste.
It uses the editor's symbolic parser for example colors without expanding
variables, querying completions or running a command. Monochrome terminals
use the same layout. Pipes retain the original plain text and `--json`
goes straight to the structured description. The [terminal test](../tests/terminal.py)
resizes a live shell and pastes a displayed pipeline to find a failed job.

The [catalog](../catalog.blood) opts commands into `NAME --help` only
when that exact argument list has no valid operand meaning. A new verb
keeps its arguments by default. The native parser checks an unquoted
literal in a standalone foreground command. Inspection retains the source
words and their spans. The execution plan resolves the alias before
checking for `exit`, declarations or terminal transfers. Direct argv
resolves it after global options and before opening a home. Tab can
offer a partial flag alongside matching IDs without changing execution.

[Command diagnostics](../diagnostics.blood) use that same catalog after a
rejection. Native parsing keeps the first failed branch and uses the
original word spans to locate the stage. Some validators check a whole
command and cannot identify a single operand. They can give a correction
without a byte position. Direct CLI failures can consult argv again on
the error path. The bridge uses the same option parser as a launch so a
request key named `inspect` stays a key. Only known names and fixed syntax
go into hints. A script can add the physical source line, while
`--script-errors` keeps its existing fields and carries the advice in
`hint`. Errors from a filter reading rows still identify the data line.
These coordinates and suggestions never enter a saved plan.

`suggestions.blood` returns a shared replacement range and at most 24 items.
The prompt applies a unique candidate to the draft and leaves submission to
the user. Local queries read a directory or bounded indexes only when needed.
The filesystem provider collects a full listing before filtering, so latency
can still depend on directory size.

[Record operation descriptions](../record_catalog.blood) provide argument
counts for parsing, completion summaries and the `records.operations`
entries in the published catalog. A scoped lookup returns just that entry.
This keeps the top-level command namespace unchanged. Operation names only
have this meaning after `records`. Both native and direct callers can use
`records --help [OPERATION]` before reading stdin. A filter inside a
pipeline rejects this spelling so help text cannot reach a data consumer
accidentally.

The [catalog checks](../catalog_tests.blood) compare the ordered operation
names to the public choices and parse every example into the actual filter.
The [discovery](../tests/discovery.py) and [Git](../tests/git_status.py)
fixtures run the calling-shell examples, including the two saved references.

[Bundled skills](../skills.blood) are compiled into the executable.
The index and Markdown frontmatter use the same name and description.
The lookup accepts only catalog names. Direct discovery and a standalone
`--native -c 'skills NAME'` require no workspace and perform no filesystem search.
The reader decides what to do with the instructions. The
[portable export test](../tests/skills.py) copies the executable into an
isolated directory containing a decoy program and project skill.

A skill can consult `blush --json describe NAME` and use the declared example
and effects. An MCP adapter could map specific approved operations to tools
and pass literal argv. A description conveys no permission. Third-party
descriptors remain unsupported, including automatic discovery on PATH. Schema
compatibility, descriptor provenance and revocation need explicit decisions
before opening the catalog to plugins.

## Browser playground

The Pages build compiles the same Blood parser and record filters as the
native shell. One Worker handles one request. The browser only fetches the
module when someone runs a filter or inspects syntax. The module has no
imports and a 64 MiB memory ceiling. The worker is stopped after ten
seconds. Only the filter mode evaluates operations on pasted JSON Lines.
Inspect mode parses one native line. It cannot confirm files, environment,
job IDs or executables. A failed stage discards partial output in the tab.

On a syntax error, the worker can ask the same module for a correction
through the optional `blush_explain` export. It shares the shell's command
diagnostics. For example, in `records get | records where code` the first
filter needs a field. No data rows enter the explanation. If a filter
instead fails while reading a row, the page shows the stage and row number.
A cached engine without the export still gives the original error.

The correction is separate from the parser result. **Copy JSON** copies
the inspected arguments and original parser spans, which can include
sensitive text. A suggested insertion byte can precede a trailing comment
even when the original span points to the end of the line.

On x86-64 Linux with Nix, flakes and Node on PATH, serve a staging directory
outside the checkout. The build compares the module with the native binary,
checks its imports and limits, and installs the Blood license, Unicode license and complete upstream third-party notices
beside `engine.wasm`.

```sh
dest=$(mktemp -d)
cp -R site/. "$dest/"
nix develop -c ./scripts/build-playground "$dest"
python3 -m http.server 8000 --bind 127.0.0.1 --directory "$dest"
```

Visit [the local playground](http://127.0.0.1:8000/#playground).
