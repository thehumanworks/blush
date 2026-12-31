# Blush for x86-64 Linux

This archive targets x86-64 Linux systems with glibc 2.39 or newer, the
standard `/lib64/ld-linux-x86-64.so.2` loader and a mounted `/proc`. It
requires support for `GLIBC_ABI_DT_RELR`. Use the Nix package on NixOS.
This archive does not support musl or ARM. It includes
the shell, its two built-in agent skills and an optional installer.
You can use the extracted executable directly. Nix, Blood and a compiler
are unnecessary on the target system.

From the extracted directory, try an offline read and a private command.

```sh
./blush --version
./blush skills
./blush --private -c 'printf hello'
```

For a user install, run `./install` in this directory with GNU coreutils
and `/bin/sh` available. It installs to `$HOME/.local/bin/blush` and
records the executable checksum. It leaves your login shell and startup
files alone. Use `./install --replace` from another extracted version to
upgrade or roll back. Use `./install --remove` to remove the managed
executable and its checksum. Pass `--prefix /absolute/path` on each
operation to use another prefix.

By default Blush keeps arguments and output in plaintext. Use a private
absolute directory for `BLUSH_HOME` when testing. Removing the executable
preserves your jobs, messages and files. Use `--private` for unrecorded
foreground work.
