# Measuring Blush

Build once and then run the benchmark from the project root.

```sh
nix develop -c blood build -o ./blush
nix develop -c ./scripts/bench > /tmp/blush-bench.json
```

The benchmark creates a private temporary home. Each process measurement
includes launching the binary, any work it does and collecting its output.
The editor measurement uses one warm pseudo-terminal, alternating insertion
and deletion of an ASCII character. It ends when the reader receives the
last bytes of the redraw. It excludes rendering by a terminal emulator.

The human summary goes to stderr. Stdout is one JSON document with `meta`
and `results`. Each scenario records `samples_ns` in observation order and
nearest-rank `p50`, `p95` and `p99` in nanoseconds. Validation happens outside
the timed interval. A failed command or unexpected payload aborts the run.
Use `--samples 100 --warmup 10` for longer runs. Pass `--mode dev` to label
a development build. Build mode is supplied by the caller.

## Initial local baseline

Two runs of the release build at `652c690` on x86-64 Linux 6.18.63 with
Blood 0.0.28 and glibc 2.44. GNU stat identified the temporary filesystem
as ext2/ext3. Each run used four warmups and 30 samples per scenario.
All values below are milliseconds.

| Scenario | Median A | Median B | p95 A | p95 B |
| --- | ---: | ---: | ---: | ---: |
| help | 1.630 | 1.995 | 2.225 | 2.074 |
| home empty | 2.127 | 2.626 | 3.122 | 2.932 |
| durable send | 9.892 | 9.693 | 10.337 | 10.047 |
| home 16 | 5.131 | 5.087 | 5.308 | 5.310 |
| inbox 16 | 5.167 | 5.149 | 5.389 | 5.249 |
| private true | 7.285 | 7.226 | 8.506 | 8.333 |
| durable true | 40.584 | 40.168 | 44.081 | 41.638 |
| capture 1 MiB | 42.546 | 42.950 | 70.680 | 68.980 |
| key to redraw | 0.041 | 0.039 | 0.052 | 0.045 |

The gap between the two `true` modes includes admission, persistence,
supervision and reopening the store. Isolate those costs before optimizing.
Timing varies with scheduling, cache state and filesystem behavior. At
30 samples the p99 is simply the maximum. These observations are a local
baseline. CI gates only on correctness.

Future measurements can reuse the process setup with a pipe and a first-byte
timestamp, or throttle the reader and measure the interval until a second
job completes. Keep the consumer speed and output budget in the report.

## History growth

A local release build with the change feed ran 1,000 scripted `true`
commands in a temporary home. After the first 16 and then 1,000 jobs, we
measured 15 fresh invocations per query. The second command read just the
last 16 changes. Timing includes Python process launch and stdout capture.
Values below are single-machine observations on the same Linux environment.

| Query | Jobs | JSON bytes | Median ms |
| --- | ---: | ---: | ---: |
| `home` | 16 | 1,472 | 4.93 |
| `home` | 1,000 | 1,513 | 22.31 |
| `home --since 32` | 16 | 1,729 | 5.63 |
| `home --since 2984` | 1,000 | 1,800 | 20.88 |

The byte budget held as the home grew. Latency increased substantially.
The outstanding [performance work](https://github.com/thehumanworks/blush/issues/24)
tracks the cost of reopening state. A page contains at most 16 recent jobs
plus up to 20 other active jobs and 16 pending message IDs. A change page
holds at most 16 events. The test fixture uses short program and owner names.
