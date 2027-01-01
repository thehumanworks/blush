# Install Blush on macOS or Linux

Install only from a repository or revision you trust. Run Blush alongside
your usual shell. The installer leaves your login shell and startup files
alone. The published 0.1.0-rc.1 prerelease is Linux-only. The following
macOS and portable Linux instructions apply to the reviewed source
revision below. The [release record](release.md) distinguishes tested builds
from published downloads.

**Use a build with the [directory fixes](release.md#directory-fixes) for
scripts that write files.** On rc.1 and rc.5, an empty `cd` can leave a
script writing in the previous directory. On Linux a redirect can also
truncate a file after the working directory loses search permission.

### Build the reviewed source

For the 0.1.0-rc.7 source candidate, start in a parent directory with no
`blush-rc7` checkout. This creates a separate clone and leaves any existing
working tree alone. Verify that the [hosted checks](https://github.com/thehumanworks/blush/actions/runs/53062579481)
cover this exact revision. Use this checkout for either platform’s build or archive
commands below.

```sh
git clone --no-checkout https://github.com/thehumanworks/blush.git blush-rc7 &&
cd blush-rc7 &&
git checkout --detach 83bfd06ded6dc1caafbecb0255a3fe54ab71160d
```

## Apple Silicon on macOS

Use macOS 15 or newer and Xcode Command Line Tools. From the
[reviewed checkout](#build-the-reviewed-source), run the following commands.

```sh
./scripts/build-macos
./blush --version
./blush skills
./scripts/install
"$HOME/.local/bin/blush" --private -c 'printf hello'
```

The build downloads the pinned [Blood compiler](https://github.com/anomalyco/blood/releases/tag/v0.0.28)
for arm64, checks its SHA-256 digest and runs it from a temporary directory.
It fetches the locked packages, builds `./blush` and removes the temporary
toolchain. The resulting shell runs without Blood or Nix. Intel Macs are
outside this build.

Run `./scripts/install --prefix "$HOME/tools"` to choose another location.
Use the same prefix for later operations. To upgrade, build the next
revision and run `./scripts/install --replace`. To remove the executable
and its checksum receipt, run `./scripts/install --remove`. Saved jobs and
mail stay in the home you used.

Open a new shell to use the new build. On current Linux builds an open
session keeps launching workers and filters from its running executable.
On macOS those launches can use the replacement at the installed path.
Restart before launching more work after an upgrade or rollback. An
older session that changed directories can give a newer worker a
different inherited directory from the one in its plan. The new worker
will refuse that launch. An older worker cannot enforce the new checks.

Linux builds through `686fb7e` can fail to launch a background job from
an open session after replacement. If a keyed launch reports `io_error`,
inspect it in the same home and identity with a current reader. Use
`blush --json inspect --id KEY` when `blush --json describe inspect`
lists `--id` in its options. On older readers such as rc.1, use
`blush --json inspect JOB` with the numeric ID if available. Reusing a
cancelled key returns the original receipt. Check for effects before
choosing a fresh key.

## Move a tested Mac build to another machine

On Apple Silicon with Python 3.11 or newer, use the
[reviewed checkout](#build-the-reviewed-source) and run
`./scripts/build-macos --package "$PWD/blush-dist"`. Use a new output
directory. This runs the native checks and creates a `macos-arm64`
archive and SHA-256 file. Copy both to an empty directory on another
Apple Silicon Mac. Compare the digest with the one from the trusted
build, then run these commands there.

```sh
shasum -a 256 -c ./*.tar.gz.sha256 &&
tar -xzf ./*.tar.gz &&
cd blush-*-macos-arm64 &&
./blush --json skills
```

This process includes no Developer ID signing or notarization. If macOS
blocks a downloaded binary, use the source build above. Keep the
included notices when moving the archive.

## Run on a machine without Nix

Build the portable archive on an x86-64 Linux machine with Nix.
The target needs x86-64 Linux, glibc 2.39 or newer,
`/lib64/ld-linux-x86-64.so.2` and `/proc`. Use the Nix profile below on
NixOS. Alpine's default musl runtime and ARM are outside this build.

From the [reviewed checkout](#build-the-reviewed-source), create a directory containing the
archive and its checksum.

```sh
mkdir -p .blood
nix build --out-link .blood/portable .#portable
ls .blood/portable/
```

Copy the two files to an empty directory on the target. Verify the digest
against the one from the trusted build. A checksum delivered with an
archive alone cannot establish who built it. From that directory run

```sh
sha256sum --check ./*.tar.gz.sha256 &&
tar -xzf ./*.tar.gz &&
cd blush-*-linux-x86_64 &&
./blush --json skills &&
./blush --private -c 'printf hello'
```

Use the executable in place or run `./install --prefix "$HOME/tools"`.
The installer needs GNU coreutils, `cmp` and `/bin/sh`. Keep a copy of the
previous archive for rollback. The same installer supports `--replace`
and `--remove`. See the [included guide](portable.md) for details.
The existing 0.1.0-rc.1 tag predates this packaging option.

## Add Blood Browser

In a checkout of Blush rc.7 or `main`, install the companion for `web search`,
`web read` and `web shot`.
Use a prefix you own. Leave its `bin` directory on `PATH` when starting Blush.

```sh
./scripts/install-browser --prefix "$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
./blush web status
```

The installer checks the SHA-256 digests of the compressed executable
and notices from [Blood Browser 0.1.14](https://github.com/context-dot-dev/blood-browser/releases/tag/v0.1.14).
It checks the version before installing and refuses to replace existing
files. For an offline install pass a directory containing the release
`.gz` for your host and `NOTICES.txt` as the final argument.
The renderer requires Apple Silicon on macOS 15 or newer, or glibc 2.28+
on Linux with x86-64 AVX2 or ARM64 dot product. On NixOS the launcher
uses the system loader and a sibling `.blood-browser-0.1.14` file.
Keep `blood-browser-NOTICES.txt` beside the executable.

A tool can reset `PATH` when it starts a login shell. Run
`"$BLUSH" --json web status` inside the agent's own shell tool after
`join`. Look for `"search":"ready"` and `"browser":"ready"`. A successful
status probe can also report a missing browser. If missing, put its
absolute directory on that tool's `PATH`. With a standalone binary you
can install both programs in the same private prefix and join from
there. From the built checkout, after installing the browser, run

```sh
./scripts/install --prefix "$HOME/.local" ./blush &&
"$HOME/.local/bin/blush" join dev -- codex
```

Use an existing installation if present. The same-prefix approach
does not apply to the read-only Nix store.

Blush checks first for a companion beside its own binary if the directory
is not group or world writable, then checks absolute directories on
`PATH`. Use trusted executables. `web status` runs local version checks.
It does not test network connectivity or search limits.
[Search and web previews](../README.md#search-and-preview-the-web) use
Blood Browser. Queries go to the public Brave Search page. No API key
is required. The previous curl-only search path was retired.

## Probe a build from an agent

Run these from either extracted directory. They work without an
interactive terminal and leave the default workspace alone.

```sh
./blush --json --version
./blush --json describe
./blush --json skills
./blush --json describe inspect
./blush --json describe wait
./blush --json describe stderr
./blush --json describe send-stderr
```

Check each probe's exit status before relying on that command. Older
versions recognize `inspect` and `wait` but may lack some options.
Look for `--id` in the `options` array from `describe inspect` and
`--any` in the array from `describe wait`. Keep the numeric ID returned
at submission so you can still use `wait JOB` on older builds.

On rc.7, run `./blush --json describe task` and look for `--wait` in
the `action` argument’s `choices`. Use `./blush help tools` to choose
between a single result in a tool call and background work. Use
`./blush --json describe cell` and `./blush --json describe web` for
optional workflows. Check for the browser with `./blush web status`.

To read a failed stage by key, check that `describe stderr` includes
`--id` in `options` and `failure` in the stage argument’s `hints`.
Otherwise use `inspect --id KEY` where available and pass the returned
`id` and one-based `failure_stage` to `stderr JOB STAGE` when present.
Check the stage hints of `describe send-stderr` separately. If `failure`
is absent, send the preview’s numeric job and stage.

To install from another directory,
supply the executable explicitly with
`"$dir/install" --prefix "$HOME/tools" "$dir/blush"`, where `dir` is the
absolute path to the extracted directory. Verify the full installed
path, `"$HOME/tools/bin/blush" --json skills`, before changing PATH.
Run one installer per prefix at a time. Removing the shell leaves its
workspace in place.

## Install from GitHub

Use x86-64 Linux and a recent Nix with `nix-command` and `flakes` enabled.

Give Blush its own Nix profile so upgrades and rollbacks affect only Blush.
Run these commands in your usual shell, from any directory. They track
development on `main`. A profile pinned to the rc.1 tag stays on that tag
when upgraded. Use a separate profile below to try the fixes.

```sh
profile="$HOME/.local/state/nix/profiles/blush"
mkdir -p "$(dirname "$profile")"
nix profile add --profile "$profile" github:thehumanworks/blush#blush
"$profile/bin/blush" --version
"$profile/bin/blush" --private -c 'printf hello'
```

Keep using the full path or run `export PATH="$profile/bin:$PATH"` in the
shell where you want to use `blush`. In a new terminal set `profile` again.
These commands leave your login shell and startup files alone.

### Pin a tested revision

This pin is the [0.1.0-rc.7 source candidate](release.md#source-candidate-for-010-rc7).
On x86-64 Linux with Nix and flakes enabled, the following probe uses a
separate profile and leaves the job store alone.

```sh
rev=83bfd06ded6dc1caafbecb0255a3fe54ab71160d
pin="$HOME/.local/state/nix/profiles/blush-$rev"
mkdir -p "$(dirname "$pin")" &&
nix profile add --profile "$pin" "github:thehumanworks/blush/${rev:?Set rev to the tested commit}#blush" &&
"$pin/bin/blush" --json --version &&
"$pin/bin/blush" --json skills &&
"$pin/bin/blush" --json describe task &&
"$pin/bin/blush" --json describe web &&
"$pin/bin/blush" --json describe cell &&
"$pin/bin/blush" --json describe cd &&
"$pin/bin/blush" --json describe invocation &&
printf '%s\n' 'printf %s $1' | "$pin/bin/blush" --private script - 'ready'
```

Check for `directory_replaced` and `no_working_directory` in the
`cd` summary. Use `"$pin"` as the profile path to list or remove this generation.
The upgrade commands below apply to the separate profile tracking `main`.

The first build needs network access for uncached inputs. Nix pins the Blood
compiler, Nixpkgs and a verified cache of the dependencies in `package.lock`.
Compilation runs offline with `blood --frozen`. The installed profile keeps
the executable, loader and libraries alive across Nix garbage collection.
You can close the build shell. Commands you run in Blush still need to be
available on your own `PATH`.

## Upgrade, roll back or remove

Back up the workspace before changing development versions. To pick up
the current default branch, run the following commands.

```sh
profile="$HOME/.local/state/nix/profiles/blush"
nix profile upgrade --refresh --profile "$profile" blush
"$profile/bin/blush" --version
nix profile list --profile "$profile"
```

The list includes the locked source revision. To switch back to the previous
profile generation, run these commands before deleting old generations.

```sh
nix profile history --profile "$profile"
nix profile rollback --profile "$profile"
"$profile/bin/blush" --version
```

Rollback switches the program. It cannot undo workspace changes. To remove
Blush from the active profile, run `nix profile remove --profile "$profile" blush`.
Older profile generations can still retain the executable for rollback.

Jobs, captured output and mail live separately in `BLUSH_HOME`, an absolute
`$XDG_STATE_HOME/blush`, or `$HOME/.local/state/blush`, in that order.
Reinstall with the same state directory to resume.

## Build a specific revision

To run a recorded revision directly from GitHub, set `rev` to its full commit
ID and run `nix run "github:thehumanworks/blush/$rev#blush" -- --version`.
For a local build, check out that commit in a trusted clone and run these
commands at the repository root. Blood rejects unrelated symlinks
among source files when run directly. On `main`, the development helper
`scripts/with-source` and `scripts/check` let you keep a default `result`
link. A nested link also works on the prerelease.

```sh
mkdir -p .blood
nix build --out-link .blood/result .#blush
./.blood/result/bin/blush --version
nix path-info --recursive .#blush
```

To install from this checkout, use `nix profile add --profile "$profile" .#blush`
in place of the GitHub command. Upgrades then read this checkout. Keep it at
the same path and update it to a reviewed revision before upgrading.
The `.blood/result` link keeps the build alive while it exists. Copying the executable
alone leaves its absolute `/nix/store` dependencies open to garbage collection.

## Development prefix installer

For a local development copy outside a Nix profile, use the installer from
the checkout. It requires `/bin/sh`, `cmp` and GNU coreutils. Keep the build profile
below so the loader and libraries used by the copied binary stay available.

```sh
nix develop --profile "$HOME/.blush-build" -c ./scripts/with-source blood --frozen build -o "$PWD/blush"
./scripts/install
"$HOME/.local/bin/blush" --version
```

The installer runs the staged program with `--version`. Use a trusted build
directory and executable. A development binary's library search path can
include the build environment's output directory. To choose a different
absolute prefix, run `./scripts/install --prefix "$HOME/tools" ./blush`.
Pass the same `--prefix DIR` to each later operation.

To upgrade, update the checkout, repeat the build command and run
`./scripts/install --replace`. To uninstall, run `./scripts/install --remove`.
This removes only `bin/blush` and its checksum receipt, `bin/.blush.sha256`,
under the prefix. Both operations refuse symlinks, missing receipts and
changed binaries. If the name belongs to another program, choose another prefix.

### Recover an interrupted prefix update

Current installers create a private `bin/.blush-install.lock` directory
before inspecting the receipt. Concurrent operations on the same prefix
fail immediately. Retry after the first installer exits. Use one installer
version throughout an update. Older installers do not honor this lock.

The executable changes with a single rename during replacement. The
receipt is a separate file. A crash can leave the lock, a partial install
or a mismatched receipt. Blush never takes over an existing lock.

1. Stop all installers for this prefix and confirm none of their children
   remain. Leave the files alone if you cannot establish that.
2. In a trusted prefix, check that the executable and receipt are regular
   files and the lock is a directory. Reject symlinks. Compare the
   executable byte for byte with a known build from before or after the
   interruption, for example `cmp "$prefix/bin/blush" "$dir/blush"`.
   The receipt may belong to the previous build. Set `known` to its trusted
   executable and compare all bytes, including the final newline.

   ```sh
   # On macOS use shasum -a 256 in place of sha256sum.
   sum=$(sha256sum < "$known") &&
   printf '%s\n' "${sum%% *}" | cmp - "$prefix/bin/.blush.sha256"
   ```

   If you cannot account for the files, install to a different prefix.
3. Preserve the interrupted files in a new private directory outside
   `bin`. Move only the verified `blush`, `.blush.sha256` and
   `.blush-install.lock` entries that exist, moving the lock last.
   Leave unrelated files and `BLUSH_HOME` untouched.
4. Run `"$dir/install" --prefix "$prefix" "$dir/blush"` from a trusted
   extraction. Check `"$prefix/bin/blush" --json --version` and inspect
   prior jobs in the same home. Retry a keyed operation with its original
   key and arguments.
