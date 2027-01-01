# Measuring Blush

Build once and then run the benchmark from the project root.

```sh
nix develop -c ./scripts/with-source blood --frozen build -o "$PWD/blush"
nix develop -c ./scripts/bench > /tmp/blush-bench.json
```

The benchmark creates a private temporary home. Each process measurement
includes launching the binary, any work it does and collecting its output.
The editor measurement uses one warm pseudo-terminal, alternating insertion
and deletion of an ASCII character. It ends when the reader receives the
last bytes of the redraw. It excludes rendering by a terminal emulator.

The human summary goes to stderr. Stdout is one JSON document with `meta`
and `results`. Each scenario records `samples_ns` in observation order and
nearest-rank `p50`, `p95` and `p99` in nanoseconds. Validation happens outside
the timed interval. A failed command or unexpected payload aborts the run.
Use `--samples 100 --warmup 10` for longer runs. Pass `--mode dev` to label
a development build. Build mode is supplied by the caller.

The native archive checks run `./scripts/bench-candidate /path/to/blush`
on both platforms. This repeats the process measurements, a 500-edit
redraw run, a three-page query scan and the 1,000-job history probe.
Run from a checkout with the pinned compiler available. Measurements
appear in the job logs. Incorrect results fail the job. No elapsed-time
threshold is used to compare different hosts. The standalone `bench`
script reports a null toolchain when Blood is absent and a null filesystem
on macOS. History memory measurements use KiB on both platforms.

## rc.7 source candidate

The [Linux](https://github.com/thehumanworks/blush/actions/runs/53062579481/job/164310863683)
and [macOS](https://github.com/thehumanworks/blush/actions/runs/53062579481/job/164310863341)
jobs measured the extracted executables at
[`83bfd06`](https://github.com/thehumanworks/blush/commit/83bfd06ded6dc1caafbecb0255a3fe54ab71160d).
These timings are medians in milliseconds. The process probes include
startup, and the redraw probe uses one running terminal.

| Operation | Hosted Linux x86-64 | Hosted macOS 15 arm64 |
| --- | ---: | ---: |
| Print the JSON version | 0.93 | 3.74 |
| Run a durable program with a new store | 6.16 | 45.39 |
| Run a durable program with an existing store | 3.68 | 34.61 |
| Read a summary after 1,000 jobs | 1.38 | 4.41 |
| Receive a redraw after one key, 500 edits | 0.036 | 0.032 |

The first three rows use the [launch probe](../scripts/bench-launch)
and its median of batch means. Local storage and host load matter.
Use [paired runs](#comparing-two-builds-on-one-machine) on one machine
to judge a change.

### Working inside the shell

On a separate Linux development host with the pinned Nix build and a
Mac Studio with the packaged shell, we measured 20 sessions per case
and 16 commands per session. These medians include submitting the line,
checking its output and receiving the next prompt. Both paths access the
same Blush operations. The Bash path starts a Blush process for each one.

| Command | Linux native | Linux through Bash | Studio native | Studio through Bash |
| --- | ---: | ---: | ---: | ---: |
| `peers` or `b peers` | 0.142 ms | 3.46 ms | 0.074 ms | 3.31 ms |
| `tasks` or `b tasks` | 2.05 ms | 5.82 ms | 0.283 ms | 3.94 ms |

This advantage concerns repeated Blush commands. In the separate
`printf` control, plain Bash reached its first prompt faster than
managed Bash on both hosts. See the [session probe](#first-prompt-and-repeated-commands).

### One hundred checkouts

With [one waiter per cell](#waiting-in-100-separate-cells), each client
listened for local and team mail. The test checked stable discovery and
each addressed wake, then required all 100 readers to disappear from
presence. In a separate run on the Blush repository, four workers
created checkouts and wrote to the same relative path in each. The
[fit probe](../scripts/bench-cells) staged a distinct change per checkout
and checked all 100 contributions against the combined tree.

| Operation | Linux x86-64 | Mac Studio arm64 |
| --- | ---: | ---: |
| Discover 100 peers, median of 30 | 4.99 ms | 4.65 ms |
| Send to reader exit, median | 21.74 ms | 10.75 ms |
| Send to reader exit, p95 | 43.57 ms | 24.88 ms |
| First checkout | 0.28 s | 0.34 s |
| Remaining 99 with four workers | 4.18 s | 6.93 s |
| Combine 100 changes | 5.66 s | 14.21 s |

Linux reported 31,679 KiB summed proportional memory for those idle
waiters. macOS has no equivalent measurement in the probe. These are
single runs without model clients. Checkout size, retained output and
guest memory are separate costs.

```sh
for op in peers tasks builtin; do
  ./scripts/bench-session ./blush --sessions 20 --lines 16 --workload "$op"
done
./scripts/bench-peers ./blush --sessions 100 --samples 30 --cells
./scripts/bench-cells ./blush --sessions 100 --parallel 4 --fit
```

## First prompt and repeated commands

```sh
./scripts/bench-session ./blush --sessions 40 --lines 20 > session.json
```

The archive checks exercise all three workloads with one measured session
per shell and one measured line. They require the expected output and next
prompt. For `tasks`, this includes the completed job’s `done 0` status.
Use larger samples for timings.

The [session benchmark](../scripts/bench-session) pairs `blush bash`
with the Bash on PATH using `--noprofile --norc -i`. It alternates
order, discards two warmup pairs and starts each in a fresh home. Startup
includes the PTY fork, Blush home creation where applicable and reading the
first prompt. Each subsequent sample runs Bash’s `printf` builtin and reads
both a known result and the next prompt. The first round trip is discarded.
RSS is measured after the final prompt. It includes shared pages.

For example, during development of [#92](https://github.com/thehumanworks/blush/issues/92),
40 pairs on x86-64 Linux with Bash 5.3.20 gave these observations.

| Session | First prompt p50 / p95 | Builtin round trip p50 / p95 | Median RSS |
| --- | --- | --- | --- |
| Plain Bash | 7.46 / 14.23 ms | 149 / 327 µs | 4,868 KiB |
| Blush with Bash | 14.32 / 32.40 ms | 205 / 471 µs | 4,904 KiB |

These describe a single machine and include local scheduling variance.
Use the raw per-session samples when comparing revisions. This measures
terminal editing and prompt overhead. The [launch tests](#separating-storage-waits-from-launch-time)
cover the cost of saving durable work.

On a Mac Studio with Darwin 27.4 and Apple Bash 3.2.57, ten pairs
showed a 5.09 ms median first prompt for plain Bash and 15.64 ms for
Blush. Median builtin round trips were 75 and 94 µs. Median RSS was
2,784 and 2,848 KiB respectively. These figures include the named
session's home creation and presence registration at startup.

### The same agent operation in two shells

The following two probes compare `peers` and `tasks` with their
`b peers` and `b tasks` equivalents through Bash. Each round trip
waits for a known answer and the next prompt. The peers probe starts
with an empty home. The tasks probe starts with one completed check.

```sh
./scripts/bench-session ./blush --workload peers --sessions 20 --lines 16
./scripts/bench-session ./blush --workload tasks --sessions 20 --lines 16
```

In [#110](https://github.com/thehumanworks/blush/issues/110) development,
20 pairs on Linux and 16 on Apple Silicon gave these p50 / p95 round
trips in milliseconds. The Bash versions were 5.3.20 and 3.2.57.

| Host | Operation | Native | Managed Bash |
| --- | --- | ---: | ---: |
| x86-64 Linux | List peers | 0.141 / 0.171 | 3.57 / 4.13 |
| x86-64 Linux | List tasks | 2.02 / 2.11 | 5.87 / 6.47 |
| Mac Studio | List peers | 0.053 / 0.069 | 2.78 / 3.36 |
| Mac Studio | List tasks | 0.242 / 0.476 | 3.64 / 9.09 |

Native reads run inside the current shell. The Bash function launches a
Blush process per call. The native prompt in the peers probe had median
RSS of 4,196 KiB on Linux and 3,464 KiB on the Mac, versus 4,916 and
2,928 KiB for managed Bash. These figures describe those queries.
Saving an external pipeline pays for a durable commit, while a Bash
builtin such as `printf` can run entirely in memory.

The [cold-start change](https://github.com/thehumanworks/blush/issues/113)
arms the native watcher before opening the database. In a separate
20-pair Linux probe, median time to the first prompt fell from 56.3 to
14.2 ms. Querying `home` immediately after startup pays the deferred
initialization. Median time from launch through that query was 57.9 ms
before and 55.4 ms after the change.

## Offline discovery

Linux x86-64, 100 fresh processes per query with one warmup. The launch
order reversed every five rounds. Each process ran in an empty directory
with an empty search path, a missing home and an invalid identity.
Timings include collecting stdout. Each response parsed as JSON and
the directory stayed empty.

| Query with `--json` | Before bytes | With result links | Before median | With links median | With links p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `--help` | 1,197 | 1,231 | 1.89 ms | 2.04 ms | 2.92 ms |
| `describe inspect` | 1,124 | 1,206 | 2.08 ms | 2.05 ms | 3.02 ms |
| `describe` | 34,335 | 35,165 | 2.18 ms | 2.35 ms | 2.95 ms |
| `describe result` | — | 6,572 | — | 2.40 ms | 2.93 ms |

The baseline was [5cf26ce](https://github.com/thehumanworks/blush/commit/5cf26ce5bbe8ddb750cd0eb25dd742bf1f4f3c25).
The full catalog grew 2.4% including the new cell skill. The schema is
returned only on request. All sizes include the final newline.

## Concurrent mail readers

```sh
./scripts/bench-peers ./blush --sessions 100 --samples 30 > peers.json
```

Each joined process waits for one distinct message. The benchmark uses
the kernel watch probe to confirm that every reader has armed. It checks
every label on every discovery query, sends mail one recipient at a time
and checks both the wake and the empty final presence list. Each delivery
includes starting the sender and collecting the recipient process. The
pool shrinks from the requested size to one. Linux reports the sum of
proportional set sizes (PSS) across the waiting shells. These are real
Blush processes, with no model clients in the measurement. For larger
runs check your open-file, process and kernel watch limits.

During [#101](https://github.com/thehumanworks/blush/issues/101), two
100-reader runs per build on the same Linux x86-64 machine gave these
observations. Entries are ranges across the two runs.

| Build | Send to exit p50 | Send to exit p95 | Combined waiter PSS |
| --- | --- | --- | --- |
| [2b6083a](https://github.com/thehumanworks/blush/commit/2b6083ad1924f544e7c274b776ebd665b4939210) | 209–309 ms | 736–1,626 ms | 27.0–27.2 MiB |
| Per-mailbox hints and adaptive lock waits | 18–23 ms | 40–48 ms | 27.1–27.2 MiB |

A separate 256-reader run with hints measured 26 ms p50 and 129 ms p95
with 64.9 MiB combined PSS. All 256 deliveries went to the expected label.
Unrelated writes still generate kernel events. Mail-only readers now
check an empty file before competing for the store lock. The job and
mixed-source wait paths still need a locked check on every store wake.

### Waiting in 100 separate cells

Add `--cells` to `scripts/bench-peers` to give each reader a checkout
and a local store. Each waits on its own inbox and one team delivery.
Cell creation is outside the timing. Registration includes entering all
the cells and probing each process for both queues. The delivery check
also verifies that the local selector remains in `next`.

| Host | 100 readers | All armed | Send to exit p50 | p95 | Linux PSS |
| --- | --- | ---: | ---: | ---: | ---: |
| Linux x86-64 | One home | 0.57 s | 17.92 ms | 46.71 ms | 28.24 MiB |
| Linux x86-64 | 100 cells | 0.88 s | 21.94 ms | 61.83 ms | 28.67 MiB |
| Mac Studio arm64 | One home | 0.98 s | 10.58 ms | 20.21 ms | — |
| Mac Studio arm64 | 100 cells | 3.77 s | 10.62 ms | 28.25 ms | — |

These are single runs on 0.1.0-rc.7-dev. The Darwin probe starts an extra
process for each registration check. Measure startup separately before
attributing time to the shell. One quiet one-second wait including launch
used 5.49 ms of CPU in one home and 6.69 ms in a cell on Linux. The Mac
used 8.13 ms and 10.63 ms respectively. The test runs no models, builds
or virtual machines. Memory and CPU for that work depend on the tools.

## Project cells

Start in a trusted project. The [cell benchmark](../scripts/bench-cells)
uses its committed HEAD and a fresh private home. It creates a first
cell, makes the remaining cells at the same base, then runs a literal
file write in each. Each entry measurement includes starting Blush,
the chosen launcher, the command and shutdown. The benchmark checks
that every marker reached only its intended checkout. Install the
[namespace](namespaces.md) or [VM](microvm.md) launcher for those rows.

```sh
./scripts/bench-cells ./blush --sessions 10 --parallel 2
./scripts/bench-cells ./blush --sessions 10 --parallel 2 --backend box
./scripts/bench-cells ./blush --sessions 6 --parallel 2 --backend vm
```

During rc.7 development, using the Blush tree at `5100c63` as input,
these runs used two workers. The first creation includes preparing
a shared bare base. Later creations still write private working trees.

| Host and backend | Cells | First creation | Later creation p50 | Command p50 | All commands wall time |
| --- | ---: | ---: | ---: | ---: | ---: |
| x86-64 Linux, host | 10 | 296 ms | 132 ms | 12.8 ms | 69 ms |
| x86-64 Linux, namespaces | 10 | 275 ms | 118 ms | 79.0 ms | 405 ms |
| x86-64 Linux, KVM | 2 | 269 ms | 118 ms | 1.95 s | 1.96 s |
| Mac Studio, host | 10 | 265 ms | 176 ms | 12.6 ms | 70 ms |
| Mac Studio, Virtualization.framework | 6 | 267 ms | 182 ms | 1.20 s | 3.91 s |

Median allocated space per cell was 3.37 MiB on Linux and 3.29 MiB
on the Mac. The KVM run's largest child RSS was 232,032 KiB. The Mac
launcher's child RSS excludes the separate virtualization service.
Each Apple guest was configured with 512 MiB. Avoid treating process
RSS as the cost of a VM or dividing total RAM by these short samples
to predict safe concurrency. The two KVM observations are a functional
check of simultaneous boots. Run more trials for capacity planning.

### Combining eight cells

Pass `--fit` to time a combination separately. After measuring entry,
the probe stages one distinct marker in each checkout. It then times
`cell fit` through publication and verifies the result tree and every
marker's bytes. Staging and verification stay outside `fit_ns`.

```sh
./scripts/bench-cells ./blush --source /path/to/project --sessions 8 --parallel 2 --fit
```

On x86-64 Linux, three alternating pairs with 10,000 small tracked
files in 100 directories gave 3.86–4.44 s with serial patch scans and
2.18–2.27 s with four scans at a time. The median dropped from 4.06 to
2.19 s. This includes making another independent checkout. With the
smaller Blush project at `597d819`, two runs with parallel scans took
549 and 553 ms. The `--parallel` argument controls the benchmark's
creators and writers. Blush bounds the scans independently, checks each
outcome in input order and publishes only after the complete fold.

## Reading source in the terminal

The [optional source viewer](../README.md#read-highlighted-source) uses
Blush’s existing terminal attachment. To reproduce [the comparison](https://github.com/thehumanworks/blush/issues/62),
use Python 3.11 or newer, `ps`, `less`, a native Blush executable and a
checkout of [Blood v0.0.28](https://github.com/anomalyco/blood/tree/c3b7430d145ebedb7248e0b92a86780d14c8c211).
With the matching compiler on PATH, build the viewer from the Blood
checkout, then run the probe from the Blush checkout.

```sh
blood build bbat.main -o /path/to/bbat
python3 scripts/bench-viewer ./blush /path/to/bbat > viewer.json
```

Each case runs under `blush interact --` on a fresh controlling terminal.
The probe compares `cat` and `bbat -p`, then `less -R` with and without
highlighting. All four read the same 1,146,917-byte Blood file. After two
warmups, eight rounds alternate case order. Each pair of raw nanosecond
values measures time from before fork to the first source marker and
to process exit. Direct views disable terminal output translation and
drain the entire file, checking every byte after removing color codes.
Paged views keep the usual terminal modes. They resize
from 80 to 40 columns, search for the last line and quit. Compare cases
within each pair of viewers. Terminal emulator rendering is excluded.

During the second warmup, `ps` samples the foreground process’s resident
memory in KiB when the first marker arrives. This single sample excludes
the test driver and any separate pager child. The JSON also reports the
uncompressed executable sizes. No time or memory threshold gates a build.

The probe checks Blood and Bash text after removing color, disabled
color, control character display, wrapping, a UTF-8 character across
64 KiB, early pager exit, terminal restoration and absence of saved
viewer jobs. Separately it compares ordinary `cat` input, saved bytes,
JSON, pipes, redirects, retry identity and alternate command lookup.
Highlighting is for display. Keep agent data paths independent of the
viewer, terminal settings and pager configuration.

## Reading Git status

Run `python3 scripts/bench-git-status ./blush` to compare private
pipelines in a Git checkout with 500 untracked files. Filenames contain
spaces, quotes, Unicode and a newline. The probe rotates the order,
warms up each case three times and reports the median of nine runs.
It checks the raw bytes or all 500 decoded records outside the timed section.

| Private pipeline | Local Linux median |
| --- | ---: |
| Git porcelain v1 with NUL delimiters | 7.30 ms |
| Same command piped through `records git-status` | 7.68 ms |
| Same command piped through a short Python converter | 42.45 ms |

These local x86-64 timings include Blush startup, Git, data transfer
and any converter process. They exclude durable admission and storage.
The Python control reproduces the single-path UTF-8 case from an agent
trial. It assumes that every NUL ends a change, so it is unsuitable for
renames or copies. This measures a specific workflow on a warm checkout.
Both native archive checks run the same probe.

## Resuming twelve compilations

```sh
./scripts/bench-batch ./blush --samples 6 --jobs 3
```

Each round compiles twelve C files in a fresh home and repeats the same
request. A batch refills slots as jobs finish. The native script starts
three named, keyed jobs and waits for the group before starting the next.
Both invocations produce JSON. Outside the timer the probe checks that the
IDs match on retry, counts one effect per source, links the objects and
runs the resulting executable. Both modes get one warm-up. Order alternates.

Medians in milliseconds on the same rc.7 development sources, six rounds.

| Host | Batch | Script | Batch retry | Script retry |
| --- | ---: | ---: | ---: | ---: |
| x86-64 Linux 6.18.63 | 618.70 | 638.59 | 4.54 | 53.61 |
| Apple Silicon macOS 27.4 | 571.99 | 559.07 | 4.47 | 8.86 |

Compilation time was close on both hosts. The clearer difference was
recovering finished jobs. A batch reads the saved positions together.
The script revisits all twelve launches and all twelve waits. Storage
latency and compiler startup can dominate these small builds.

## Starting a short command

From a checkout with Python 3.11 and Clang, run
`python3 scripts/bench-launch ./blush > launch.json`. Use
`--state-dir DIR` to put the disposable homes on a specific filesystem.
The working directory, tiny compiled child and effect log stay in a
separate temporary directory. Both native archive checks run this probe.

Each round shuffles ten cases with a fixed seed. The default is two
warmup rounds followed by 20 measured rounds. The startup case reads
the version. Cursor reads compare a fresh store with a reused empty
store. The first durable job runs once in each of two new homes, one
initialized beforehand by an untimed cursor read.

For repeated work each case runs the same child four times per round.
The control launches it directly. The other cases compare one Blush
invocation per operation with a single script in both private and
durable modes. Each durable case has its own growing history. Outside
the timer the probe checks the launch count, status and byte counts,
then reopens durable jobs and checks each saved output. Private commands
must leave no home.

The child reads the shared monotonic clock after writing stdout and
before appending a timestamp to the effect log. The final interval
includes that append, process exit, supervision and collecting the
result. A script's interval between markers includes finishing one
command and starting the next. To isolate filesystem work, compare the
same command with a separate system call trace. Timings alone cannot
assign that interval to a particular system call.

Stdout retains the raw intervals in nanoseconds for each round. Stderr
reports nearest-rank p50 and p95 across round means in milliseconds.
For scripts, elapsed time is divided by the number of commands. The
first and last marker intervals are per script. The p95 of round means
does not measure the slowest individual launches.

Two rounds of native CI measured the paths before changing foreground
admission. The [first](https://github.com/thehumanworks/blush/actions/runs/52897014234)
used the rc.3 shell. The [second](https://github.com/thehumanworks/blush/actions/runs/52898146639)
included the foreground cancellation correction. Each pair of values
below gives those two medians in order, in milliseconds per command.

| Case | Apple Silicon, APFS | x86-64 Linux, GNU stat reported ext2/ext3 |
| --- | ---: | ---: |
| Start Blush and read its version | 3.531 / 4.191 | 0.859 / 0.680 |
| Launch child directly | 2.814 / 2.996 | 0.614 / 0.511 |
| Private command per invocation | 5.498 / 6.470 | 1.469 / 1.241 |
| Private script | 3.248 / 2.839 | 0.697 / 0.616 |
| First durable job in a new home | 53.670 / 47.149 | 8.214 / 8.849 |
| First job in an initialized empty home | 30.509 / 38.000 | 4.380 / 4.193 |
| Durable command per invocation | 37.628 / 40.210 | 4.954 / 5.404 |
| Durable script | 35.896 / 37.627 | 3.992 / 3.862 |

In all four runs, private scripts saved substantial startup time.
Durable scripts still pay for each job's queue, reservation, captures
and final receipt. Reuse an existing home for related work. Creating
a different home for every command also prevents agents from recovering
prior jobs by request key. Use separate homes for distinct trust boundaries.

### Separating storage waits from launch time

Use the same executable for four runs. Each block gets fresh temporary
homes. Switch the extra filesystem operations off, on, on and off so
neither mode always goes first. To place the homes and the control on
a particular volume, pass the same `--state-dir DIR` in every block.

```sh
results=$(mktemp -d) || exit 1
for block in 1-off 2-on 3-on 4-off; do
  python3 scripts/bench-launch ./blush --storage-control "${block#*-}" > "$results/$block.json" || exit 1
done
echo "$results"
```

Both modes record the SHA-256 of the measured binary, kernel release
and state filesystem type. `same_device` compares the temporary working
directory to the state directory. Compare the same revision and configuration. For each
measured round, `rounds[i].order` lists cases in execution order and
`start_ns` gives their offsets from that round's start. Offsets include
setup and validation between timed cases. The ordinary timings are still
in `measurements[case][i]`. Without the flag the original report stays
unchanged.

With the control on, an independent random sequence inserts one extra
case among the same ten commands. In a sibling directory on the state
filesystem, it creates a new file, writes 4 KiB, calls `fsync` on the
file, closes it, renames it, then calls `fsync` on the directory twice.
`rounds[i].storage` reports nanoseconds for `create`, `write`, `file_sync`,
`rename`, `directory_sync` and `repeat_sync`. The second directory call
has no intervening write by the probe. File close and the readback check
are outside these intervals. Results depend on the filesystem and the
host's write load. A control is a separate operation and may influence
later measurements.

The package checks run these four blocks on pushes and pull requests that change the
launch probe, its compiled child or the candidate driver. Inspect
individual blocks as well as pooled percentiles. A slow control near a
slow job suggests a storage investigation. Only a trace of the actual
job can locate its waits. Memory-backed storage is useful for comparison
but cannot validate crash persistence.

#### First-open measurements for rc.6

The [hosted comparison](https://github.com/thehumanworks/blush/actions/runs/52946400059)
ran the extracted archives. A separate local Linux run used the Nix
executable. Each cell below gives a median in milliseconds over 40
measured rounds per mode, pooled across two blocks. The last two
columns time the control itself with the probe enabled.

| Machine | First command, off | First command, on | Initialized empty home, on | File sync | Directory sync |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hosted Linux x86-64 | 3.76 | 3.65 | 2.24 | 0.225 | 0.066 |
| Hosted macOS arm64 | 48.60 | 47.26 | 30.55 | 0.313 | 0.002 |
| Local Linux x86-64 | 67.11 | 66.33 | 30.57 | 3.370 | 3.215 |

Even the direct child varied between blocks. On macOS its median went
from 2.40 to 3.42 ms between the two enabled blocks. These measurements
do not establish a speedup from enabling the probe.

On the local Linux machine a trace counted 13 calls to `fsync` for a
fresh `home --cursor` and one for the same query immediately afterward.
A first foreground job took 21 calls in a new home and nine in an
initialized empty one. In a separate traced experiment, delaying each
call by 6 ms increased the median fresh launch by 129 ms and the
initialized launch by 55 ms. The direct child changed by 0.33 ms.
Tracing adds overhead. The original [251 ms block](https://github.com/thehumanworks/blush/issues/85)
did not recur, so its cause remains open.

#### First-use recovery

For [#86](https://github.com/thehumanworks/blush/issues/86), I compared
the previous build at `8f05565` (A) with the [parent sync](architecture.md#first-use)
change (D). The order was D, A, A, D. Each block ran
`scripts/bench-launch BINARY --storage-control on --samples 20`. Each
row pools two blocks. Values are medians of 40 rounds in milliseconds.
Each direct control invokes the same compiled child without Blush.

| Host | Build | Fresh cursor | First job | Initialized home | Direct | Control file sync |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Linux ext4 | A | 43.94 | 69.55 | 31.27 | 1.56 | 3.37 |
| Linux ext4 | D | 58.95 | 86.48 | 34.88 | 1.84 | 3.57 |
| Apple Silicon APFS | A | 54.08 | 79.39 | 37.32 | 3.99 | 0.08 |
| Apple Silicon APFS | D | 61.86 | 91.49 | 40.56 | 3.94 | 0.10 |

First use was slower. Controls also varied, particularly on Linux.
For a disposable home under `/tmp/DIR`, Linux `strace -f -yy -e fsync,fdatasync`
showed the number of calls for a fresh cursor increase from 13 to 16
and for a first job from 21 to 24. The walk covers `DIR`, `/tmp` and
`/`. Two more missing levels added two calls. A warm cursor kept one
sync and a job in an initialized home kept nine.

A separate experiment created the empty KV directory under the lock.
This saved one sync. In two pairs with the order reversed, median first
launch was 82.78 ms with this shortcut versus 81.00 ms without it on
Linux. On the Mac it was 113.16 versus 90.57 ms. Even the direct child
varied between 4.54 and 4.06 ms there. The measurements gave no consistent
reason to take over KV directory creation. Blush keeps the engine’s
existing code for both fresh and interrupted opens.

### Comparing two builds on one machine

To reproduce [the rc.5 investigation](https://github.com/thehumanworks/blush/issues/77)
on Apple Silicon, use a checkout with history through both pinned commits.
The wrapper builds `ce1fab4` (A) and `454e284` (B) in temporary directories
with the same pinned Blood 0.0.28 compiler. The `toolchain` field describes
Blood on the benchmark process's PATH after the builds, which can differ
or be absent. On Linux, pass two native binaries to the same driver.

```sh
./scripts/bench-pair-macos > pair.jsonl
nix develop -c python3 scripts/bench-pair /path/to/A /path/to/B > pair.jsonl
```

The driver runs `bench` in order `ABBA BAAB ABBA`. Each slot has a fresh
home, four warmups and 30 observations per case. This keeps the same
number of sends and pending messages before `durable true` in each run.
Then `bench-launch` runs in order `BAAB`, each with two warmups and 20
shuffled rounds. Compare the direct child, private commands, fresh stores
and reused stores in the same round.

Each JSON line contains slot metadata, raw data for one case in that slot,
or a summary. Within each adjacent pair, match the same sample or round
index. Summaries report nearest-rank p50 and p95 for each build and the
median of individual B minus A differences in milliseconds. There are
180 pairs per standalone case and 40 pairs of round means per launch case.
Four-command loop and script results are milliseconds per command.
Observations within a slot share a host and store history. Inspect slot
order and variation before interpreting a pooled median.

The driver enables `--observe-wal` on both probes. For `durable true`,
`durable-loop` and `durable-script`, the `wal` list starts with the
write-ahead log filenames before measurement and adds one snapshot per
process after exit. A loop adds four snapshots per round, a script adds
one. The directory reads are outside the timed intervals and may affect
later samples. A change locates a log transition within that process.
It cannot attribute the elapsed time to a particular write or sync.

## Reusing the store for an immediate reservation

The [admission change](architecture.md#foreground-admission) avoids
reopening the store between a fresh foreground submission and a successful
slot reservation. To compare it to `75bddc0`, build both Nix executables
and run `scripts/bench-launch` four times on the same machine, in order
before, after, after, before. Keep the disposable homes on the same
filesystem and collect stdout for each run separately.

These are nearest-rank milliseconds per operation across the 40 measured
rounds per build on a local x86-64 Linux 6.18.63 machine with ext4.

| Operation | Before p50 | After p50 | Before p95 | After p95 |
| --- | ---: | ---: | ---: | ---: |
| Direct control | 2.069 | 2.056 | 2.333 | 2.281 |
| Private command | 4.621 | 4.677 | 5.210 | 5.099 |
| First job in an initialized empty home | 33.773 | 30.501 | 35.219 | 31.903 |
| Durable command | 35.629 | 32.147 | 42.879 | 39.659 |
| Durable script | 32.984 | 29.118 | 40.620 | 36.821 |

The interval up to the durable command's marker fell from 21.923 to
18.566 ms at the median. The interval after it stayed near 13.35 ms.
An independent `strace -f -yy -T -e trace=fsync,fdatasync` of the
second `blush --json run -- true` in a new home showed ten syncs before
and nine after. One store directory sync disappeared. The three WAL
syncs, both capture syncs and the home and capture directory syncs
remained. These results describe this storage setup. Absolute timings
on hosted runners differ.

## Generic x86-64 Linux packages

For 0.1.0-rc.2-dev, a local comparison alternated 100 short-lived
`--help` invocations per build after ten warmups. Each measurement
included process creation and reading all stdout with an empty environment
on the same x86-64 Linux host with glibc 2.44. These are warm startup
measurements. The archive also includes the guide and installer.

| Executable | Bytes | Median | p95 |
| --- | ---: | ---: | ---: |
| Earlier Nix package at `e710143` | 2,034,080 | 0.773 ms | 0.932 ms |
| Nix package with generic CPU target | 2,079,136 | 0.803 ms | 1.518 ms |
| Extracted Linux binary | 2,083,161 | 0.826 ms | 0.973 ms |

The compressed package was 991,240 bytes. Rebuilding the executable
and archive separately with Nix's `--rebuild` produced identical outputs
on this machine.

## Three-page history scan

Run `./scripts/bench-rows ./blush` against a release build. It pins the
same 35 jobs for each scan, including a middle page with zero matches,
then repeats each request using its original key. Both paths validate
the two failed IDs. Timings include reading the cursor and decoding the
values in Python. Bytes include all CLI stdout across a scan.

On the local x86-64 Linux build of 0.1.0-rc.2-dev with Blood 0.0.28,
two warmups followed by ten alternating samples per path gave these
medians. Actual gains depend on process startup and storage latency.

| Three pages | Calls | Bytes | Time |
| --- | ---: | ---: | ---: |
| Receipt then raw `out.ref` | 6 | 1903.5 | 147.74 ms |
| `--json --rows` | 3 | 2005 | 120.63 ms |
| Retry then raw `out.ref` | 6 | 1900.5 | 36.27 ms |
| Retry with `--json --rows` | 3 | 2002 | 20.10 ms |

## Editor with workspace notifications

On the same x86-64 Linux 6.18.63 host and Blood 0.0.28, a release build
with the live directory watch enabled took 0.053 ms at p50, 0.063 ms at
p95 and 0.068 ms at p99. The 500 measured edits followed 20 warmups. The
workspace was idle while typing. This measures key delivery through receipt
of the complete redraw. Actual rendering, a remote link and periods of
intense concurrent writes can add latency.

```sh
nix develop -c ./scripts/bench --redraw-only --samples 500 --warmup 20
```

## Initial local baseline

Two runs of the release build at `652c690` on x86-64 Linux 6.18.63 with
Blood 0.0.28 and glibc 2.44. GNU stat identified the temporary filesystem
as ext2/ext3. Each run used four warmups and 30 samples per scenario.
All values below are milliseconds.

| Scenario | Median A | Median B | p95 A | p95 B |
| --- | ---: | ---: | ---: | ---: |
| help | 1.630 | 1.995 | 2.225 | 2.074 |
| home empty | 2.127 | 2.626 | 3.122 | 2.932 |
| durable send | 9.892 | 9.693 | 10.337 | 10.047 |
| home 16 | 5.131 | 5.087 | 5.308 | 5.310 |
| inbox 16 | 5.167 | 5.149 | 5.389 | 5.249 |
| private true | 7.285 | 7.226 | 8.506 | 8.333 |
| durable true | 40.584 | 40.168 | 44.081 | 41.638 |
| capture 1 MiB | 42.546 | 42.950 | 70.680 | 68.980 |
| key to redraw | 0.041 | 0.039 | 0.052 | 0.045 |

The gap between the two `true` modes includes admission, persistence,
supervision and reopening the store. Isolate those costs before optimizing.
Timing varies with scheduling, cache state and filesystem behavior. At
30 samples the p99 is simply the maximum. These observations are a local
baseline. CI gates only on correctness.

Future measurements can reuse the process setup with a pipe and a first-byte
timestamp, or throttle the reader and measure the interval until a second
job completes. Keep the consumer speed and output budget in the report.

## History growth

A local release build with the change feed ran 1,000 scripted `true`
commands in a temporary home. After the first 16 and then 1,000 jobs, we
measured 15 fresh invocations per query. The second command read just the
last 16 changes. Timing includes Python process launch and stdout capture.
Values below are single-machine observations on the same Linux environment.

| Query | Jobs | JSON bytes | Median ms |
| --- | ---: | ---: | ---: |
| `home` | 16 | 1,472 | 4.93 |
| `home` | 1,000 | 1,513 | 22.31 |
| `home --since 32` | 16 | 1,729 | 5.63 |
| `home --since 2984` | 1,000 | 1,800 | 20.88 |

The byte budget held as the home grew. Latency increased substantially.
The [subsequent measurements](https://github.com/thehumanworks/blush/issues/24)
tracked the cost of reopening state. A page contains at most 16 recent jobs
plus up to 20 other active jobs and 16 pending message IDs. A change page
holds at most 16 events. The test fixture uses short program and owner names.

### Reducing replay work

The development build now asks Blood KV to flush when its in-memory table
reaches 48 KiB. Larger values stay in table files to avoid opening many
separate value files after frequent flushes. This is a trigger checked
before a write. A single batch can be larger. The foreground supervisor
also skips its initial redundant lookup. It still requires the original
durable reservation and reads the current state under lock at reservation.

Repeat the history probe with prebuilt executables from the checkout root.

```sh
nix develop -c ./scripts/with-source "$PWD/scripts/bench-history" --jobs 1000 "$PWD/blush"
```

Pass two binary paths for a comparison. The script reports each block's
average time per job and 15 fresh reads at each checkpoint. It then runs
a project type check through Blush. The maximum resident size is the
cumulative child high-water mark in KiB for that Python process. Invoke
each build separately to isolate memory measurements.

On the same local machine, the updated 1,000-job workload measured 4.99 ms
median for `home` and 5.47 ms for the last 16 changes. The 984 commands
after warmup took 38.58 seconds, down from 75.72 seconds. Two additional
comparisons at 160 jobs gave these ranges in milliseconds.

| Scenario | Before | After |
| --- | ---: | ---: |
| Average per job, jobs 17–160 | 52.6–60.0 | 38.6–39.7 |
| Median home lookup | 16.8–19.4 | 5.7–5.9 |
| Median recent changes | 11.8–19.1 | 5.4–5.5 |
| Blush running the project type check | 71.0–93.8 | 56.8–62.1 |

The combined child high-water mark including the type check stayed below
29 MiB. The experiment measures typical reads on this filesystem. It does
not establish an upper bound on latency. A flush or compaction can still
make a single write slower, and an old large journal can persist until the
next mutation.

## 0.1.0-rc.1

This local run used the Nix package on x86-64 Linux 6.18.63 with glibc 2.44
and Blood 0.0.28, five warmups and 50 samples. Times in milliseconds include
process startup for every row except the warm PTY. At this sample count p99
is the maximum observation.

| Scenario | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| Help | 1.749 | 2.027 | 2.072 |
| Empty home | 2.727 | 3.057 | 3.315 |
| Durable send | 10.255 | 10.808 | 11.192 |
| Home with 16 messages | 5.099 | 5.821 | 6.369 |
| Inbox with 16 messages | 3.713 | 5.367 | 5.663 |
| Private true | 4.595 | 5.757 | 5.875 |
| Durable true | 34.717 | 59.838 | 61.754 |
| Capture 1 MiB | 37.657 | 42.490 | 84.348 |
| Key to redraw | 0.047 | 0.057 | 0.072 |

The separate history run measured 5.69 ms median for `home` with 16 jobs
and 5.92 ms with 1,000. The last change page took 5.53 ms median at 1,000
jobs. Commands 17 through 1,000 averaged 38.71 ms each. The final project
type check took 1.13 s and the cumulative child high-water mark reached
241 MiB including the compiler. Compiler cache warmth was uncontrolled.
These runs do not isolate shell memory from compiler memory.

## Waiting for changes on main

With the Linux Nix package at `0.1.0-rc.2-dev`, a fresh reader armed
`home --wait CURSOR 5000` in an isolated home with no active jobs. Once
the inotify descriptor appeared, we launched a separate `send` process
and timed from its launch through sender completion and receipt of the
reader's JSON on stdout. Each iteration used a new message ID and verified
its delivery. Four warmups preceded 30 samples. The local median was 32.52 ms,
p95 was 38.86 ms and the slowest sample was 40.35 ms. These times include
process startup, durable publication and shutdown.

During a separate one-second pause after registration, all counters in
`/proc/PID/io` stayed unchanged, including six read calls since startup.
Live jobs can require periodic lease checks. These timings describe one
machine and do not impose a CI threshold.

## Waiting for a quiet job

Two optimized Linux x86-64 builds ran `--json wait JOB` concurrently
against the same silent worker in an isolated tmpfs home. A script
first ran the indicated number of `true` jobs. The worker blocked on
a file lock. After a 330 ms warmup we sampled each reader's
`/proc/PID/io` twice, two seconds apart. Releasing the lock produced
identical final receipts and exit codes.

| Prior jobs | [14f7e73](https://github.com/thehumanworks/blush/commit/14f7e7326f87d18cd00ee6e6138366d2354767bc) read calls | Watched read calls | Previous bytes | Watched bytes |
| ---: | ---: | ---: | ---: | ---: |
| 50 | 650 | 80 | 1,113,775 | 137,080 |
| 500 | 520 | 64 | 2,806,505 | 345,416 |

The counters measure read calls and bytes returned, including cache hits.
This sample saw about 88% fewer reads. Ordinary completion wakes the
watcher. If a supervisor dies silently, detection can take up to the
next 250 ms lease check plus scheduling and store access time. The
previous loop checked every 30 ms. [Process tests](../tests/wait_any.py)
check registration and completion on both operating systems without
imposing a timing target.

In a second run both readers waited on the same job. After observing
inotify registration we held the worker for another 15 to 45 ms,
varying the delay to sample different points in the polling cycle.
We measured from releasing the worker to the first readable report
bytes of each process. After six warmups, all 30 receipt pairs matched.
The old reader took 19.78 ms at p50 and 35.43 ms at p95. The watched
reader took 6.73 ms and 12.44 ms respectively. These times include
worker exit, durable publication in tmpfs and contention between readers.

## Waiting for a worker slot

The [queue probe](../scripts/bench-queue) measures one supervisor while
all four slots are held. It runs on Linux with procfs. Run these commands
for each optimized binary. Each trial uses a fresh home.

```sh
TMPDIR=/dev/shm scripts/bench-queue ./blush --hold-ms 2000
TMPDIR=/dev/shm scripts/bench-queue ./blush --hold-ms 2000 --history 500
TMPDIR=/dev/shm scripts/bench-queue ./blush --hold-ms 325 --samples 5
```

This local x86-64 comparison used [bf872d4](https://github.com/thehumanworks/blush/commit/bf872d43c26938046982aad18773e7b3ecdc8cc7)
and the watched queue. The probe finds the supervisor holding the job
lease and samples `/proc/PID/io`. Each row spans four two-second windows,
one for each combination of foreground or detached execution and release
or cancellation. The ranges show read calls and bytes returned to the
process per window, including cache hits.

| Prior jobs | Earlier reads | Watched reads | Earlier bytes | Watched bytes |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 294 | 48 | 36,162–36,260 | 5,904–5,920 |
| 500 | 384–392 | 64 | 2,036,544–2,079,070 | 339,424–339,440 |

In a second run the probe varied the hold from 325 to 357 ms in
8 ms steps, covering different points in the slot polling cycle. These
are medians in milliseconds over ten observations each, five per mode.

| Interval | Earlier | Watched |
| --- | ---: | ---: |
| Silent slot release to completion of `true` and lease release | 27.71 | 24.75 |
| Cancel invocation to CLI acknowledgement | 3.38 | 3.73 |
| Cancel invocation to supervisor lease release | 15.07 | 3.84 |

The two cancellation intervals share a start time. Acknowledgement and
lease release can arrive in either order. The longest observed time
from a free slot to lease release rose from 41.68 to 46.41 ms in this
small sample. Store contention, scheduling and watch teardown affect
the timings. A busy home can still trigger a read every 40 ms. These
measurements cover an idle queue on one Linux machine.

## Live output on main

A local producer wrote one byte to stderr roughly every 0.5 ms. Three
sequential one-second waits for stdout returned empty timeouts with the
same byte offset. CPU time for the reader came from the caller's reaped
child usage. In a second fixture the producer waited on a file, then exited
without writing stdout. Each of six readers armed 50 ms before release.
The table shows medians. Time to EOF includes process exit, the durable
outcome commit and reader shutdown.

| Build | Reader CPU per second of stderr traffic | Release to EOF |
| --- | ---: | ---: |
| Development build watching the job directory alone | 197.43 ms | 210.45 ms |
| Development build watching both directories and filtering the other stream | 31.34 ms | 46.55 ms |
| Final Nix package with directory identity checks | 31.56 ms | 43.71 ms |

The package also completed 50 key-to-redraw samples with a 0.066 ms
median and a 0.086 ms p95. These are local measurements. The
[live window tests](../tests/output_wait.py) gate byte and timeout
semantics independently of the benchmark.

### Following more than one producer

Run `./scripts/bench-await ./blush --samples 50` against a development
build. Four real producers wait at FIFO gates. The probe confirms kernel
registration before releasing one byte, alternates the order of the
scenarios and checks the job, byte and next offset on every reply.
JSON keys `0`, `1` and `4` denote the original `output --wait`, `await`
with one stdout and `await` with four. Each quiet observation measures
the reader's user and system CPU time, including startup, for a single
one-second timeout. Latencies run from release to reader exit.

| Host | Wait | Quiet CPU ms | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: |
| Linux 6.18 x86-64 | output | 4.04 | 3.29 | 11.36 |
| | await one | 4.85 | 3.44 | 7.72 |
| | await four | 6.85 | 5.86 | 11.89 |
| Mac Studio arm64 | output | 6.90 | 4.57 | 5.18 |
| | await one | 14.28 | 4.66 | 5.19 |
| | await four | 15.37 | 4.76 | 8.13 |

These are local samples on 0.1.0-rc.7-dev. The Linux host was also
running integration checks. More producers add work at each observation.
All four share one deadline, one kernel queue and a 250 ms lease check.
The [producer fixture](../tests/output_wait.py) also exercises mixed
stdout and stderr, independent readers and concurrent writes.

## Traversing job history

A local Nix build ran 1,000 scripted `true` jobs in an isolated home.
We saved the original IDs as an independent check and timed 15 fresh
`--json jobs --history` calls per boundary. Each returned exactly the
expected 16 IDs and continuation. Times include process launch, store
open and stdout capture.

| Newer jobs above the page | JSON bytes | Median ms |
| ---: | ---: | ---: |
| 0 | 1,460 | 5.90 |
| 480 | 1,443 | 5.15 |
| 976 | 1,426 | 5.34 |

The query seeks to an ID and visits at most 17 index rows. These measurements
do not bound store opening, file access or lock contention on other machines.
