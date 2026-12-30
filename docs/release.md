# The Blush release test

**Make a terminal a dependable place for a person and an independent agent
to work together across time.** Each can discover the same operations, run
ordinary tools, leave, resume and verify exactly what happened. Neither
has to adopt the other's software. The shell owns execution and evidence.
Agents own their reasoning.

## The test drive

Give two participants fresh terminals in a real repository. One uses the
prompt, the other uses the documented command line with JSON. Repeat with
their roles reversed.

1. Install from a clean checkout. Discover how to run a build and inspect
   its output without reading the implementation or invoking a model.
2. Run an interactive tool and a script. Leave a long, noisy build running
   and close its terminal. Work elsewhere in the meantime.
3. Reopen Blush. Find what changed, recover the failing stage, and read a
   small window around the last error. Switch readers without losing either
   position. A retry after a lost receipt must not launch the build again.
4. Share only the intended evidence. An offline recipient can examine the
   result and reply. No incoming message, path, webpage or completion should
   become executable input on its own.
5. Interrupt a command, drop a supervisor and fill the output quota.
   Distinguish cancellation, unknown outcomes and missing data. Verify a
   private task leaves no retained payload.
6. Apply a fix, run the tests again, upgrade Blush and verify that both
   people can still account for the old results. Remove the binary without
   touching the project or destroying the workspace.

## Release gates

The development build is for trusted local participants on x86-64 Linux.
The following checks define what must work before a stable everyday release.
A passing test covers its stated boundary. Incomplete capabilities stay visible.

| Gate | Repeatable evidence | Still required |
| --- | --- | --- |
| Install, upgrade and remove | `tests/install.py`, [install guide](install.md) | Repeat with two published release versions |
| Discover without execution | `tests/discovery.py`, `suggestions_tests.blood`, `tests/terminal.py` | Expand real-world command coverage while retaining explicit opt-in for tool schemas |
| Run normal developer work | `tests/shell.py`, `tests/terminal.py`, `tests/interact.py` | Repeat the [build](../scripts/build.blush) and [integration](../scripts/integration.blush) scripts on release candidates |
| Leave and resume | `lifecycle_tests.blood`, `tests/inputs.py`, `tests/changes.py`, `tests/tails.py`, crash fixtures in `tests/shell.py` | Repeat the live upgrade drill across each supported data format |
| Exchange evidence | `mailbox_model_tests.blood`, `tests/handoff.py`, `tests/records.py`, `tests/record_pipelines.py`, `grant_tests.blood`, `tests/grants.py` | Test an external sandbox deployment against the [pipe contract](grants.md) |
| Keep work responsive | [Local measurements](benchmarks.md), `scripts/bench` | Repeat the [history probe](benchmarks.md) on release hardware |

## Upgrade rehearsal

From a Git clone with history, run `nix develop -c ./scripts/check-upgrade`.
It builds the public development baseline at `787c3c0` and the current Nix
package. In an isolated directory a worker starts under the old executable.
While it is still running, the fixture replaces the executable, retries the
request, receives a message and replies. After a deliberate build failure,
both binaries must read the same outcome. The new one must filter the old
log and uninstall cleanly. A separate marker counts launches independently.
Both revisions may report the same development version. Use the profile
exercise in the [install guide](install.md) to verify rollback separately.

For every release candidate run `nix develop -c ./scripts/check` on a clean
checkout, repeat the benchmark, and record the version, platform, review
findings and unresolved limitations. Keep timings separate from functional
gates. Verify the [safety assumptions](architecture.md) whenever changing
execution or storage. An incomplete proof is a failed check.

The [release tracker](https://github.com/thehumanworks/blush/issues/20)
holds current work. The [vision](../VISION.md) explores longer-term ideas.
