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
| Install, upgrade and remove | `tests/install.py`, [install guide](install.md) | A clean-machine exercise with distinct published builds and retained runtime dependencies |
| Discover without execution | `tests/discovery.py`, `suggestions_tests.blood`, `tests/terminal.py` | Expand real-world command coverage while retaining explicit opt-in for tool schemas |
| Run normal developer work | `tests/shell.py`, `tests/terminal.py` | Full-screen editor and pager support [#18](https://github.com/thehumanworks/blush/issues/18), practical scripting [#23](https://github.com/thehumanworks/blush/issues/23) |
| Leave and resume | `lifecycle_tests.blood`, `tests/inputs.py`, crash fixtures in `tests/shell.py` | Independent change cursors [#11](https://github.com/thehumanworks/blush/issues/11), large-log tails [#17](https://github.com/thehumanworks/blush/issues/17) |
| Exchange evidence | `mailbox_model_tests.blood`, `tests/handoff.py` | Composable records [#21](https://github.com/thehumanworks/blush/issues/21), scoped sharing [#22](https://github.com/thehumanworks/blush/issues/22) |
| Keep work responsive | [Local measurements](benchmarks.md), `scripts/bench` | Profile a growing home and reduce durable latency [#24](https://github.com/thehumanworks/blush/issues/24) |

For every release candidate run `nix develop -c ./scripts/check` on a clean
checkout, repeat the benchmark, and record the version, platform, review
findings and unresolved limitations. Keep timings separate from functional
gates. Verify the [safety assumptions](architecture.md) whenever changing
execution or storage. An incomplete proof is a failed check.

The [release tracker](https://github.com/thehumanworks/blush/issues/20)
holds current work. The [vision](../VISION.md) explores longer-term ideas.
