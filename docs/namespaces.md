# Run one command in Linux namespaces

A box gives one command a fresh process tree, home and temporary directory.
The cell's Git checkout stays writable at `/work`. Run another command
against the same cell to pick up its edits. No daemon or idle box runs
between commands.

## Start one

Use an ordinary account on x86-64 Linux with unprivileged user namespaces
enabled. Build the optional launcher with Nix and put it on the trusted
host PATH. With an existing cell named `ada`, run these on the host.

```sh
box=$(nix build .#blush-box --no-link --print-out-paths) &&
export PATH="$box/bin:$PATH"
blush cell box ada -- git status --short
blush cell box ada --offline -- bash -ec 'make && ./test'
```

In a Blush prompt use `b cell box ada -- PROGRAM ARG...`. To [save a host receipt](cells.md#keep-the-receipt-on-the-host)
with a current launcher, use `b task tests.1 --wait cell box ada --offline -- make test`.
The standalone launcher accepts `blush-box [--offline] /absolute/independent-clone -- PROGRAM ARG...`.
A command is required. Arguments pass through literally, stdin is empty,
and separate pipes carry stdout and stderr. The program's exit status
passes through, including 127 for a missing executable and 128 plus the
signal number for a signal. Preflight errors return 125. Bubblewrap
setup errors return a nonzero status. There is no fallback to a host
command. For interactive use see the [microVM](microvm.md).

When the last readers of **both** output pipes disconnect, the launcher
ends the process tree and returns 141, even for a silent command. Closing
just one pipe keeps the other available. A program that writes to the
closed stream may receive SIGPIPE as in a normal shell pipeline. Files
and `/dev/null` remain valid outputs. To stop a command with either
stream redirected there, terminate the launcher.

## What the command can reach

- **Networking is open by default.** A box shares the host network
  namespace, including loopback services, listening ports, private networks
  and abstract Unix sockets. It can transmit checkout contents or listen
  on host interfaces. The launcher copies numeric DNS server addresses.
  Use `--offline` for a separate network namespace with private loopback.
- Bubblewrap creates separate user, mount, PID, IPC, UTS and cgroup
  namespaces. The command runs without capabilities, with its own
  `/proc` process view and minimal `/dev`. It receives a fixed environment.
  Host home, Blush state, agent socket paths and configuration directories
  stay outside. The read-only tool closure includes Blush, Bash, Git,
  curl, Python, GCC, Make, ripgrep, patch and common Unix utilities.
- The checkout is the only persistent writable mount. A cell starts
  from a shallow, independent copy of a pinned commit. For direct use,
  supply a disposable clone without secrets, linked objects, a remote,
  or nested mounts. Preflight rejects hard-linked files, special files,
  Git alternates and nested mounts. Keep a single writer and prevent
  concurrent host changes during preflight and execution.
- Treat all edits as untrusted, including `.git`, hooks, links and build
  products. Review from the host before reuse. Cancellation ends the
  processes but leaves any changes already written. The next command
  gets a new home and scratch space.

Boxes share the host kernel. System information such as kernel version,
mount metadata and network statistics may be visible. There are no CPU,
memory, process count or disk quotas. Use host resource controls when
scheduling many jobs. Use the [microVM](microvm.md) when a separate
kernel is important. Neither mechanism makes unreviewed output safe
to execute on the host.

## Verify and measure

Run the opt-in check from the Blush checkout with Python 3, Git and
permission to read your subprocesses' `/proc/PID/smaps_rollup`.

```sh
python3 box/check.py "$box/bin/blush-box"
python3 isolation/check_tasks.py ./blush "$box/bin/blush-box"
nix path-info -Sh "$box"
nix path-info -Sh $(nix-store -qR "$box" | grep -- '-blush-cell-tools$')
```

The check runs one box at a time. It compares host and box namespaces,
tests stdin and descriptor isolation, builds and runs C code, checks Git
and repeated writes, sends 4 MiB on each stream, verifies exit codes and
cleanup after termination and quiet disconnect, and compares both network
modes against a local IPv4 HTTP server.

On one development host, five `true` commands on a one-file clone took
103–120 ms each including preflight, startup and teardown. With `sleep`
running, the four live processes together used 2,209 KiB proportional
set size (PSS) and 8,824 KiB summed RSS. The relay and two Bubblewrap
processes accounted for 730 KiB PSS. RSS counts shared pages repeatedly.
These are live samples. Startup, larger file scans and builds have
different costs. Measure actual jobs before choosing concurrency.

The read-only tool closure occupied 666.7 MiB and the entire launcher
closure 669.8 MiB on that host. Boxes share those store paths directly.
There is no per-command tool image copy.
