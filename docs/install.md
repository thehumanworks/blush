# Install Blush on Linux

Build on the x86-64 Linux machine where you plan to run Blush. From a trusted
checkout with Nix and flakes enabled, run these commands in your usual shell.

```sh
nix develop -c blood pkg fetch
nix develop -c blood --frozen build -o ./blush
./scripts/install
"$HOME/.local/bin/blush" --version
```

The installer needs `/bin/sh` and GNU coreutils. It runs the staged binary
with `--version` before installing it. To use a different build or destination,
pass a trusted executable and an absolute prefix you control.

```sh
./scripts/install --prefix "$HOME/tools" ./blush
"$HOME/tools/bin/blush" --private -c 'printf hello'
```

Use the full path or add the corresponding `bin` directory to your current
shell's search path, for example `export PATH="$HOME/.local/bin:$PATH"`.
The installer leaves startup files, login shell and system settings alone.

## Upgrade or remove

After updating the checkout, repeat the two build commands above. Then
replace the installed copy explicitly. For a custom prefix, pass the same
`--prefix DIR` to each operation.

```sh
./scripts/install --replace
"$HOME/.local/bin/blush" --version
```

To uninstall, run `./scripts/install --remove` from the checkout. This removes
only `bin/blush` and its checksum receipt, `bin/.blush.sha256`, under the prefix.
Both upgrade and removal refuse symlinks, missing receipts and changed binaries.
If another program already owns the name, choose a different prefix.

Jobs, captured output, mail and configuration survive both operations.
Blush uses `BLUSH_HOME`, an absolute `$XDG_STATE_HOME/blush`, or
`$HOME/.local/state/blush`, in that order. Reinstall with the same state
directory to resume. Back it up before changing development versions.

## Runtime dependencies

The flake build uses the x86-64 Linux loader and `libc.so.6` from glibc in
`/nix/store`. The executable records absolute paths. Its library search path
can also include GCC store directories and the build environment's output
directory. Use a trusted build directory. Blood and Clang are only needed
to build. Commands launched by Blush must be available on the host.

Copying the executable does not keep its Nix dependencies alive. To keep the
build environment across garbage collection, use `nix develop --profile
"$HOME/.blush-build" -c blood --frozen build -o ./blush` for the build step
and keep that profile. If the loader disappears, rebuild and run the installer
with `--replace`. On a different host, build there or provide the matching
Nix store paths.
