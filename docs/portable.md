# Blush for agents

Verify your archive against its [release](https://github.com/thehumanworks/blush/releases)
or the exact development build that produced it before running anything.
In a directory containing only the archive and
its matching checksum file, run `sha256sum --check ./*.tar.gz.sha256` on
Linux or `shasum -a 256 -c ./*.tar.gz.sha256` on macOS.

Each archive contains Blush with built-in skills, Blood Browser 0.1.14,
an optional installer and upstream notices. Keep `BLOOD-LICENSE.txt`
(the pinned compiler's `LICENSE`), `UNICODE-LICENSE.txt`,
`BLOOD-THIRD-PARTY-NOTICES.md` (its full third-party notice file) and
`.blush-browser-NOTICES.txt` with the distribution, including when you
install the executable elsewhere. Check your archive's platform suffix
before running it.

- `macos-arm64` requires Apple Silicon and macOS 15 or newer. This build
  has no Developer ID signature or notarization. If macOS blocks a
  downloaded binary, build from the trusted source revision instead.
- `linux-x86_64` requires glibc 2.39 or newer, `GLIBC_ABI_DT_RELR`,
  `/lib64/ld-linux-x86-64.so.2` and a mounted `/proc`. Use the Nix
  package on NixOS. Linux ARM and musl are outside this build.

The extracted shell runs without Blood, Nix or a compiler. Keep the
hidden files `.blush-browser` and `.blush-browser-NOTICES.txt` beside
`blush` in a directory that is not group or world writable. The web
commands find the browser there without a PATH change or a download.

Use `./blush help mcp` to configure local or remote tools. Run
`./blush mcp servers` to list names offline. The shell and agents it
launches can run each configured name as a command. A local server needs
its own executable. Streamable HTTP uses the host's `curl` on PATH.
On Linux these commands require AVX2. Check readiness offline with
`./blush web status`.

The default terminal runs native Blush. Enter one line at a time. Jobs
keep arguments and output in plaintext. Use `b --private run -- PROGRAM`
for unrecorded foreground work. Enter `bash` to use the Bash on `PATH`
with `b` for Blush commands. Set `BLUSH_SHELL=bash` for a Bash prompt on
entry. Blush scripts, literal launches, saved tasks and mail work without Bash.

When upgrading from rc.7 or earlier, change native command strings to `--native -c`.
Plain `-c` and `-lc` run the installed Bash from `PATH` without automatic receipts.
After rolling back to rc.7 or earlier, restore native `-c` and invoke Bash
directly for Bash commands. Check `./blush --help` before resuming automation.
Use `./blush script FILE` for native scripts or `./blush bash FILE` for Bash.

From the extracted directory, try an offline read and a private command.

```sh
./blush --version
./blush --json skills
./blush --private --native -c 'printf hello'
```

Use `./blush join dev` for a named prompt or `./blush join dev -- codex`
to run an existing agent on the same terminal. Its shell tools can call
`"$BLUSH" --help` even from another directory. To run a check in one
tool call use `"$BLUSH" --json task diff.1 --wait -- git diff --check`
in a trusted Git checkout. On reconnect, use the same name and home
and look up `"$BLUSH" --json task diff.1`. A lookup can succeed for
a failed command. See `./blush help tools` for outcomes and retries.

Use `./blush skills blush-cells` for separate checkouts and checked
local branches. Guest launchers are optional and installed separately. See the [source guide](https://github.com/thehumanworks/blush/blob/v0.1.0-rc.8/docs/install.md).

For a user install, run `./install ./blush` in this directory with
`/bin/sh`, `cmp` and the usual system tools (GNU coreutils on Linux). It
installs the bundle into `$HOME/.local/bin` and records all three checksums. It
leaves your login shell and startup files alone. Keep the previous
archive and back up your workspace. Run `./install --replace` from the
new bundle to upgrade or from a previous browser bundle to roll back.
To roll back to a shell-only release, run
`./install --remove` from rc.8, then install the old version with its
own installer. Restart open sessions after either change. Removing the
bundle and its receipt leaves workspace changes in place. Pass
`--prefix /absolute/path` on each operation to use another prefix. Run one
installer at a time.

If an installer fails to lock the prefix, wait for the active installer.
After an interruption, confirm that no installer or child remains.
Compare the executable and receipt with trusted builds before moving any
interrupted files aside. Keep `bin/blush`, both browser files, `bin/.blush.sha256` and
`bin/.blush-install.lock` together in a private backup outside `bin`.
Move the lock last, then install again. If files are unexpected or symlinked, leave them
alone and use a different prefix.

By default Blush keeps arguments and output in plaintext. Use a private
absolute directory for `BLUSH_HOME` when testing. Removing the executable
preserves your jobs, messages and files. Use `--private` for unrecorded
foreground work.

Keep the home outside checkouts that might move or disappear. If a
pipeline reports `directory_replaced`, another directory occupied the
path when Blush checked. Verify the checkout before choosing an absolute
`cd`. With the original home and identity, `./blush --json inspect --id KEY`
reads the saved result and `./blush --json invocation --id KEY` shows
the saved arguments. Keep that second reply private. Neither lookup starts work.
