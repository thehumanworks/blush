# Blush handover

**Resume with [#86](https://github.com/thehumanworks/blush/issues/86).**
The first-open measurements are complete. The proposed storage change
has not been implemented. The first product feature after that experiment
is [machine-readable result descriptions](roadmap.md#priorities).

Blush is a shell in Blood for independent coding agents. A caller owns
its reasoning, credentials and retry decisions. Blush runs ordinary
programs and keeps receipts, bounded output and mail across sessions.
Use [the guide](https://thehumanworks.github.io/blush/) to try it and
the [architecture map](architecture.md#where-changes-belong) to change it.

## Which build to use

| Reference | Status at handover |
| --- | --- |
| [rc.6 at `2a3d410`](https://github.com/thehumanworks/blush/commit/2a3d410564499d4d9d25297fa660f8df5aa5b690) | [Recommended source build](install.md#build-the-reviewed-source) for x86-64 Linux and Apple Silicon on macOS 15+. [Both native jobs](https://github.com/thehumanworks/blush/actions/runs/52943240611) passed 115 Blood tests and 44 integration suites per platform. |
| [`457332e`](https://github.com/thehumanworks/blush/commit/457332ef9d1697b07c98ba9113f8441ba31a0e85) | [Verified benchmark revision](https://github.com/thehumanworks/blush/actions/runs/52946400059). Same shell version, with opt-in storage measurements. Use this revision or a descendant for #86. |
| [Public rc.1](https://github.com/thehumanworks/blush/releases/tag/v0.1.0-rc.1) | Linux only. Both rc.1 and the withheld rc.5 predate the [directory fixes](release.md#directory-fixes). Use the reviewed source for scripts that write files. |

**Publication is pending.** There is no rc.6 release or tag. Check
[#51](https://github.com/thehumanworks/blush/issues/51) for the candidate
revision, rehearsal digests and owner decision. Wait for explicit approval
before running manual release packaging, tagging or publishing. If approved,
verify the actual archives and checksums from that run, then exercise the
public downloads in disposable installs. The Mac build is unsigned and
unnotarized. [#20](https://github.com/thehumanworks/blush/issues/20) still
needs an upgrade between two published versions.

## Start a fresh session

Use a checkout with Git history. Check for local edits before building.
On Linux with Nix and flakes enabled, run these from the repository root.
The temporary build avoids replacing an existing `./blush`.

```sh
git status --short --branch
git log -1 --oneline
work=$(mktemp -d) &&
nix develop -c ./scripts/with-source blood --frozen build -o "$work/blush" &&
"$work/blush" --version &&
"$work/blush" --json describe inspect &&
nix develop -c python3 tests/release.py "$work/blush"
```

The [release drill](../tests/release.py) uses a disposable home. It
disconnects a terminal during a real compiler failure, recovers the
diagnostic in another session, checks the handoff and verifies a repair.
On Apple Silicon with Xcode Command Line Tools and Python 3.11+, run
`./scripts/build-macos --check` in a clean checkout for the native suite.
It removes its temporary build. Run `./scripts/build-macos` to keep
`./blush` for the following measurements and catalog check. On Linux,
use `"$work/blush"` from the drill wherever these steps say `./blush`.
[GitHub Actions](https://github.com/thehumanworks/blush/actions/workflows/check.yml)
checks both platforms on a push to `main` or a pull request.

## First task in detail

1. Reproduce the [four measurement blocks](benchmarks.md#separating-storage-waits-from-launch-time)
   on one volume with the same binary. Record the build hash, filesystem
   and direct control. On Linux, start the loop’s command with
   `nix develop -c python3 scripts/bench-launch "$work/blush"` to supply
   Clang and Python. The earlier slow block remains unexplained.
2. Read `ensure_home` in [main.blood](../main.blood), then `connect_store`,
   `locked_store` and `submit_locked` in [jobs.blood](../jobs.blood).
   Inspect the pinned KV dependency’s `lock_manifest` before changing
   directory creation. Its existing-empty-directory path also handles
   interrupted initialization.
3. Extend the [admission tests](../lifecycle_tests.blood) with
   `std.sim.SimDisk` and `std.sys.SimFs`. A scratch trial reopened a
   nested home and recovered a keyed job after simulated crashes. Its
   only fault case failed the first sync and retried home creation.
   No fault sweep or proof of physical persistence exists yet.
4. Cut each write and sync in turn, with and without a subsequent crash.
   A successful admission must retain the same job ID and never issue a
   second dispatch guard. After a failed admission, a retry must start
   cleanly or recover one consistent receipt. Race two real first users.
   Check what happens if the creator exits before its parent directory
   sync completes.
5. Only then measure creating the empty store directory under the existing
   lock. Compare cold and warm launches in both orders. Preserve the
   original path if the gain is negligible or any recovery case regresses.

## Rules worth preserving

- Keep validation ahead of effects. A matching request key recovers an
  earlier job. A changed request conflicts. A lost worker may leave
  `Unknown`. Check the external effect before deciding on any new launch.
- Hold the store lock only for store operations. Keep process and terminal
  waits outside it. Read [the launch boundary](architecture.md#the-launch-boundary)
  before changing the order of durable writes.
- Use an isolated, private `BLUSH_HOME` for experiments. Mailbox labels
  route messages. Any reader of the home can assume a label. Arguments,
  captures and mail are plaintext. Keep credentials and real logs out of fixtures.
- Check [the open issues](https://github.com/thehumanworks/blush/issues)
  before starting. Keep one implementation stream and a fresh independent
  reviewer. Record the invariant, actual test results and remaining limits
  in the issue. Keep the [roadmap](roadmap.md) in sync with those decisions.

## Verify and deliver

On Linux, run the following from the root. The upgrade drill needs
history through `787c3c0`. Use a clean checkout of the exact changes
for package verification.

```sh
nix develop -c ./scripts/check
nix develop -c ./scripts/check-upgrade
git diff --check
```

Check both hosted native jobs, including upgrade, rollback, packaged
examples and narrow terminals. When CLI discovery changes, compare
`./blush --json describe | python3 -m json.tool --indent 2` with
[site/catalog.json](../site/catalog.json) using a freshly built binary.
Changes under [site](../site/) deploy via the [Pages workflow](../.github/workflows/pages.yml).
Check the live examples, search, copy controls and phone widths after deployment.
Only the static site ships. The [4K artwork](https://thehumanworks.github.io/blush/assets/ruby.webp)
is already rendered and requires no asset service to build the docs.
