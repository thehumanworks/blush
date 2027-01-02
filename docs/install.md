# Install Blush on macOS or Linux

Install only from a source you trust. Run Blush alongside your usual shell.
The installer leaves your login shell and startup files alone.
For **0.1.0-rc.8**, [download an archive](#download-an-archive),
[build from source](#build-the-reviewed-source) or [install with Nix](#install-from-github).
The [release record](release.md) distinguishes tested builds from published
downloads. The rc.1 prerelease was Linux-only. To build with Blood 0.0.30,
use the [development checkout](#build-with-blood-0030); rc.8 predates the upgrade.

**Update command strings before upgrading.** Through rc.7, `-c` runs native
Blush. On rc.8, use [`--native -c`](../README.md#a-shell-you-can-script)
for native commands. Plain `-c` and `-lc` run Bash from `PATH` without
automatic receipts. If you roll back to rc.7 or earlier, restore native
`-c` and call Bash directly for Bash commands. Development builds on both
sides of this change can report `0.1.0-rc.8-dev`. Check `blush --help`
before resuming automation. Keep your current account shell while
[login and rollback testing](https://github.com/thehumanworks/blush/issues/171)
is pending.

**Use a build with the [directory fixes](release.md#directory-fixes) for
scripts that write files.** On rc.1 and rc.5, an empty `cd` can leave a
script writing in the previous directory. On Linux a redirect can also
truncate a file after the working directory loses search permission.

## Download an archive

Save both files for your platform from the
[rc.8 prerelease](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.8)
in an empty directory. Compare the SHA-256 digest with a trusted release
record before extracting. A checksum beside the archive alone cannot
establish who built it.

- **x86-64 Linux** · [archive](https://github.com/thehumanworks/blush/releases/download/v0.1.0-rc.8/blush-0.1.0-rc.8-linux-x86_64.tar.gz)
  and [SHA-256](https://github.com/thehumanworks/blush/releases/download/v0.1.0-rc.8/blush-0.1.0-rc.8-linux-x86_64.tar.gz.sha256).
  Requires glibc 2.39 or newer, `GLIBC_ABI_DT_RELR`,
  `/lib64/ld-linux-x86-64.so.2` and a mounted `/proc`. Only the
  [web commands](#bundled-blood-browser) need AVX2. Use the Nix profile on NixOS.

  ```sh
  bundle=blush-0.1.0-rc.8-linux-x86_64
  sha256sum --check "$bundle.tar.gz.sha256" &&
  tar -xzf "$bundle.tar.gz" && cd "$bundle"
  ```

- **Apple Silicon, macOS 15 or newer** · [archive](https://github.com/thehumanworks/blush/releases/download/v0.1.0-rc.8/blush-0.1.0-rc.8-macos-arm64.tar.gz)
  and [SHA-256](https://github.com/thehumanworks/blush/releases/download/v0.1.0-rc.8/blush-0.1.0-rc.8-macos-arm64.tar.gz.sha256).
  The build has no Developer ID signature or notarization. If macOS blocks
  it, [build from source](#apple-silicon-on-macos).

  ```sh
  bundle=blush-0.1.0-rc.8-macos-arm64
  shasum -a 256 -c "$bundle.tar.gz.sha256" &&
  tar -xzf "$bundle.tar.gz" && cd "$bundle"
  ```

After verification and extraction, run `./blush --version` and
`./blush --private --native -c 'printf hello'`. Keep the hidden browser
files beside the shell. To install in `$HOME/.local/bin`, run `./install`
from this directory. See the [included guide](portable.md) for upgrades
and rollback.

## Build the reviewed source

Start in a parent directory with no `blush-rc8` checkout. This creates a
separate clone and leaves any existing working tree alone. Use this
checkout for either platform’s build or archive commands below.

```sh
git clone --no-checkout https://github.com/thehumanworks/blush.git blush-rc8 &&
cd blush-rc8 &&
git checkout --detach refs/tags/v0.1.0-rc.8
```

## Build with Blood 0.0.30

The published rc.8 source pins Blood 0.0.28. For the newer compiler, clone
current development into a fresh directory and record its exact revision:

```sh
git clone --branch main https://github.com/thehumanworks/blush.git blush-current &&
cd blush-current &&
git rev-parse HEAD &&
grep 'toolchain:' package.blood
```

## Apple Silicon on macOS

Use macOS 15 or newer and Xcode Command Line Tools with Apple Clang 17 or newer
(or upstream Clang 18+). From the
[development checkout](#build-with-blood-0030), run the following commands.

```sh
./scripts/build-macos
./blush --version
./blush skills
./scripts/install
"$HOME/.local/bin/blush" --private --native -c 'printf hello'
```

On this checkout the build downloads the pinned [Blood compiler](https://github.com/anomalyco/blood/releases/tag/v0.0.30)
for arm64, checks its SHA-256 digest and runs it from a temporary directory.
It fetches the locked packages, builds `./blush` and removes the temporary
toolchain. The resulting shell runs without Blood or Nix. Intel Macs are
outside this build. Only the upgrade/rollback **tests** use an older
compiler in a separate directory to rebuild original Blush fixtures.
The distributed shell contains neither compiler.

Run `./scripts/install --prefix "$HOME/tools"` to choose another location.
Use the same prefix for later operations. To upgrade, build the next
revision and run `./scripts/install --replace`. To remove the bundle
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
./blush --private --native -c 'printf hello'
```

Use the executable in place or run `./install --prefix "$HOME/tools"`.
The installer needs GNU coreutils, `cmp` and `/bin/sh`. Keep a copy of the
previous archive for rollback. The same installer supports `--replace`
and `--remove`. See the [included guide](portable.md) for details.
The existing 0.1.0-rc.1 tag predates this packaging option.

## Bundled Blood Browser

Blush 0.1.0-rc.8 includes [Blood Browser 0.1.14](https://github.com/context-dot-dev/blood-browser/releases/tag/v0.1.14)
and its notices. The Linux flake and macOS build verify the release files
against pinned SHA-256 digests. Nix profiles, checkout builds and extracted
archives run `web search`, `web read` and `web shot` without a separate
install or PATH change. On x86-64 Linux the browser requires AVX2.
The rest of the shell still runs on baseline x86-64 CPUs.

Keep `.blush-browser` and `.blush-browser-NOTICES.txt` beside `blush`.
Use a directory that is not group or world writable. Blush skips sibling
executables in shared writable directories. It prefers the bundled browser
over a legacy `blood-browser` beside the shell or on PATH.

Run `./blush web status` or, in a joined agent's shell tool,
`"$BLUSH" --json web status`. Look for `ready` for both search and browser.
This checks the local executable offline. [Search](../README.md#search-and-preview-the-web)
sends queries to Brave without an API key.

## Probe a build from an agent

For [MCP commands](mcp.md), use a development build after rc.8. Verify
`./blush help mcp` and `./blush mcp servers` without connecting to a server.
Local tools need their configured executable. For HTTP, install `curl` on
the host PATH and make sure it trusts the endpoint's certificate.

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

Run `./blush --json describe task` and look for `--wait` in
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
A profile pinned to a tag stays on that tag when upgraded. Use a separate
profile for each release so you can switch back by using its full path.

### Pin a tested revision

Run these commands in your usual shell from any directory. The probes
leave the job store alone.

```sh
pin="$HOME/.local/state/nix/profiles/blush-v0.1.0-rc.8"
mkdir -p "$(dirname "$pin")" &&
nix profile add --profile "$pin" 'github:thehumanworks/blush/v0.1.0-rc.8#blush' &&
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
`cd` summary. To remove the package from this profile, run
`nix profile remove --profile "$pin" blush`.

The first build needs network access for uncached inputs. Nix pins the Blood
compiler, Nixpkgs and a verified cache of the dependencies in `package.lock`.
Compilation runs offline with `blood --frozen`. The installed profile keeps
the executable, loader and libraries alive across Nix garbage collection.
You can close the build shell. Commands you run in Blush still need to be
available on your own `PATH`.

## Upgrade, roll back or remove

Back up the workspace before changing versions. To track development on
`main`, create a separate profile in your usual shell.

```sh
profile="$HOME/.local/state/nix/profiles/blush"
mkdir -p "$(dirname "$profile")"
nix profile add --profile "$profile" github:thehumanworks/blush#blush
"$profile/bin/blush" --version
"$profile/bin/blush" --private --native -c 'printf hello'
```

Keep using the full path or run `export PATH="$profile/bin:$PATH"` in the
shell where you want to use `blush`. In a new terminal set `profile` again.
These commands leave your login shell and startup files alone.

To update this development profile, run the following commands.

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
Current installers manage `blush`, `.blush-browser`, `.blush-browser-NOTICES.txt`
and the checksum receipt `.blush.sha256` in the prefix's `bin` directory.
They accept older shell-only receipts and leave a separate `blood-browser`
alone. Both operations refuse symlinks, missing receipts and changed
files. Use a different prefix if a managed name already belongs to another program.

### Recover an interrupted prefix update

Current installers create a private `bin/.blush-install.lock` directory
before inspecting the receipt. Concurrent operations on the same prefix
fail immediately. Retry after the first installer exits. Use one installer
version throughout an update. Older installers do not honor this lock.

The installer replaces each changed file with a separate rename and
publishes the receipt last. A crash can leave the lock, a partial install
or a mismatched receipt. Blush never takes over an existing lock.

1. Stop all installers for this prefix and confirm none of their children
   remain. Leave the files alone if you cannot establish that.
2. In a trusted prefix, check that the executable and receipt are regular
   files and the lock is a directory. Reject symlinks. Compare the
   shell, browser and notices byte for byte with trusted builds from
   before or after the interruption. The receipt may belong to the previous
   build. Set `dir` to the trusted bundle directory. For older shell-only
   receipts, include only `blush` in the loop.

   ```sh
   # On macOS use shasum -a 256 in place of sha256sum.
   for name in blush .blush-browser .blush-browser-NOTICES.txt; do
       sum=$(sha256sum < "$dir/$name") || exit 1
       printf '%s\n' "${sum%% *}"
   done | cmp - "$prefix/bin/.blush.sha256"
   ```

   If you cannot account for the files, install to a different prefix.
3. Preserve the interrupted files in a new private directory outside
   `bin`. Move only the verified `blush`, browser files, `.blush.sha256` and
   `.blush-install.lock` entries that exist, moving the lock last.
   Leave unrelated files and `BLUSH_HOME` untouched.
4. Run `"$dir/install" --prefix "$prefix" "$dir/blush"` from a trusted
   extraction. Check `"$prefix/bin/blush" --json --version` and inspect
   prior jobs in the same home. Retry a keyed operation with its original
   key and arguments.
