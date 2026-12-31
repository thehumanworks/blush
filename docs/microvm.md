# One Linux guest for a Blush cell

Use this when a command needs its own Linux kernel, process tree and
filesystem. Each invocation boots a fresh QEMU microVM with KVM. The
cell's Git clone stays writable at `/work`, including `.git`. A new guest
can pick up the same edits after exit.

## Start one

Use an ordinary account on x86-64 Linux with read and write access to
`/dev/kvm`. Build the optional package from the Blush checkout with Nix
flakes enabled. Put the resulting launcher on the trusted host PATH.

```sh
vm=$(nix build .#blush-vm --no-link --print-out-paths) &&
export PATH="$vm/bin:$PATH"
```

With an existing cell named `ada`, run these commands on the host.

```sh
blush cell vm ada -- git status --short
blush cell vm ada --offline -- bash -ec 'make && ./test'
blush cell vm ada
```

In a Blush prompt use `b cell vm ada`. With no command, the guest opens
Blush in interactive Bash as `@local`. Tab completion, `b`, shell variables
and foreground job control live in that terminal. Use `exit` to shut down.
The guest has its own home. Host labels, mail and saved tasks stay on the
host. Running `b task` **inside** this shell starts a guest task. Closing
the VM also ends those tasks and discards their receipts. For work that
must outlive the terminal, submit the VM command as a durable host job.

The underlying launcher is also available as
`blush-vm [--offline] /absolute/disposable-project [-- PROGRAM ARG...]`.
Pass just one independent clone with no linked Git objects, origin,
sensitive files or nested mounts. Command mode sends literal arguments,
provides empty stdin, forwards stdout and stderr separately as bytes and
returns the program's exit status. A signal yields 128 plus its number.
Launcher failures use 125. Missing programs use 127. If KVM is unavailable
the request fails without running the command on the host. This backend
does not run on macOS.

## What crosses the boundary

- The guest runs as an unprivileged user. The host provides a read-only
  tool image and one writable 9p share. It does not mount the host Nix
  store, home or Blush state, or forward environment variables, agent
  sockets or configuration files. The guest has Bash, Blush, Git, curl,
  Python, GCC, Make, ripgrep, patch and common Unix tools.
- **Networking is open by default.** QEMU user networking supplies
  outbound access without a privileged bridge or forwarded listening
  ports. Guest code can contact local services on the host via
  `10.0.2.2`, contact private networks and send project bytes elsewhere.
  `--offline` omits the network adapter and leaves guest loopback.
- Anything in the clone can be read, changed or deleted, including Git
  history, config and hooks. Review changes before using the checkout
  from the host. Use one writer per clone. A preflight scan rejects
  hard-linked files and special files. It cannot protect against
  concurrent host changes. There is no rollback on failure or cancellation.
- The VM has one vCPU and 320 MiB RAM. Guest home and temporary files
  consume memory. Writes to the clone consume host disk space without a
  separate quota. The tool image is fixed at build time. Use this for
  small builds with known dependencies. QEMU, KVM, 9p and host network
  services remain part of the trust boundary.

## Verify and measure

Run the opt-in drill from the Blush checkout with Python 3 and Git.

```sh
python3 vm/check.py "$vm/bin/blush-vm"
nix path-info -Sh "$vm"
```

It boots real guests one at a time. It checks a Git clone, a C build,
process and file isolation, offline execution, fresh home state, literal
argv, 4 MiB per stream, exit status, interactive Bash and an HTTP request
to a local fixture. No public endpoint is needed for the test.

On one Linux development machine, five sequential `blush-vm /path/to/clone
-- true` calls on a small Blush clone took 2.36–2.97 seconds each, including
the file scan, boot and shutdown. GNU time reported a peak of 227 MiB RSS
across those runs. The compressed tool image was 252 MiB, the kernel
13.3 MiB and the initial RAM filesystem 2.3 MiB. The host Nix closure
including QEMU and Python was 1.7 GiB, shared across launches.
