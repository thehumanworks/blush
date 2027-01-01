# One Linux guest for a Blush cell

Keep the agent in Blush on the host and give a program a fresh Linux
kernel, process tree, home and temporary directory. The cell's independent
Git clone is writable at `/work`. Edits survive guest shutdown. A later
command can pick up those files.

These optional launchers are experimental. A missing backend or a boot
failure stops the command. Blush never retries it on the host.

| Host | Guest | Transport | Network by default |
| --- | --- | --- | --- |
| x86-64 Linux with KVM | x86-64 Linux, 1 vCPU, 320 MiB | QEMU microVM and 9p | QEMU user networking |
| Apple Silicon, macOS 15 or newer | ARM64 Linux, 1 vCPU, 512 MiB | Virtualization.framework and virtiofs | Apple NAT |

## Install one launcher

Use an ordinary account. Run the appropriate build from a trusted Blush
checkout and put only the directory it produced on your trusted PATH.

### x86-64 Linux

You need Nix with flakes enabled and access to `/dev/kvm`.

```sh
vm=$(nix build .#blush-vm --no-link --print-out-paths) &&
export PATH="$vm/bin:$PATH"
```

### Apple Silicon

Use Xcode command line tools with Swift, Python 3 and Nix. Choose a new
directory. The script assembles the pinned guest locally, compiles a small
[Virtualization.framework](https://developer.apple.com/documentation/virtualization/running-linux-in-a-virtual-machine)
helper and signs it ad hoc with the
[virtualization entitlement](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.security.virtualization).
This needs no developer certificate. The resulting directory includes
the guest files and can be moved as a unit.

```sh
./scripts/build-macos-vm "$HOME/blush-vm" &&
export PATH="$HOME/blush-vm:$PATH"
```

For an offline Mac build, the optional second argument selects a trusted
guest directory containing `Image`, `initrd` and `tools.squashfs`.
Build that directory with `nix build .#blush-vm-arm64` from the same
revision on Apple Silicon or x86-64 Linux. Keep the files together.
The guest executes binaries from that image.

## Start a command

With [a cell](cells.md) named `ada`, run these at the host Blush prompt.

```bash
b cell vm ada -- git status --short
b cell vm ada --offline -- bash -ec 'make && ./test'
```

To [keep a receipt on the host](cells.md#keep-the-receipt-on-the-host),
use the current launcher and a fresh task key. After reconnecting to
the same home and identity, use the last two commands. Inspect an
unknown or cancelled outcome before deciding on a fresh launch.

```bash
b task check.1 cell vm ada --offline -- make test
b task check.1 wait
b task check.1 err
```

A command receives literal arguments and empty stdin. Stdout and stderr
travel separately as bytes. The launcher returns the program's status or
128 plus its signal number. A missing program yields 127. Launcher failures
use 125. The lower-level form is
`blush-vm [--offline] /absolute/disposable-project -- PROGRAM [ARG...]`.

On Linux with KVM, `b cell vm ada` without a command opens interactive
Blush as `@local`. Start in the native prompt. Enter `bash` to switch to
managed Bash and `exit` to return to native Blush. Both prompts share
the guest's jobs. For example, try these lines one at a time.

```text
bash
v=check
b task "$v" -- sh -c 'exit 17'
b task check wait
exit
task check wait
```

Both waits report the same failed task. At the native prompt, `exit 0`
shuts down the guest. A task started **inside** the guest ends with it
and its receipts disappear. To retain a receipt, launch the VM under
a task on the host as above. The Apple launcher requires an explicit
program. Blush runs on the Mac.

## What crosses the boundary

- The guest command runs as an unprivileged user. It sees one writable
  checkout including `.git` and a read-only tool image with Bash, Git,
  curl, Python, GCC, Make, ripgrep, patch and common Unix tools. Host
  environment variables, credentials, Blush state and agent sockets stay
  on the host unless you explicitly put them in the checkout or arguments.
- **Networking is open by default.** Guest programs can reach host services,
  private networks and external addresses. They can send project data.
  `--offline` omits the network adapter and leaves guest loopback.
- Use an independent disposable clone without sensitive files, remotes,
  linked objects or nested mounts. Preflight rejects hard-linked files
  and special files. It cannot protect against concurrent host changes.
  The guest can read, alter and delete any checkout file including config
  and hooks. Review edits before invoking host tools there.
- The guest home and temporary files consume RAM. Checkout writes use
  host disk space without a separate quota. There is no rollback on exit.
  The hypervisor, sharing and network services are part of the trust
  boundary. These are small development guests for known dependencies.

## Verify and measure

With the launcher on PATH, run the [hardware drill](../vm/check.py)
from the Blush checkout. It needs Git and Python 3.

```sh
python3 vm/check.py "$(command -v blush-vm)"
python3 isolation/check_tasks.py ./blush "$(command -v blush-vm)"
./scripts/bench-cells ./blush --sessions 6 --parallel 2 --backend vm
```

The VM drill boots guests one at a time and checks file and process
separation, literal argv, Git, a C build, offline execution, persistent
edits, a fresh home, status and 4 MiB per output stream. It also makes an
HTTP request to a local fixture through the default network. KVM adds a
PTY and terminal restoration check. The Apple test kills the host
launcher and checks that a silent guest's helper exits. The task check
holds the queue, retries from Bash and tests checkout replacement before
the guest can see any files.

On a Mac Studio running Darwin 27.4 the ARM image occupied about 316 MiB,
including a 247 MiB tool disk. On one x86-64 Linux development machine
the corresponding compressed disk occupied 252 MiB, the kernel 13.3 MiB
and the initial RAM filesystem 2.3 MiB. See [cell measurements](benchmarks.md#project-cells)
for startup and memory observations.
