# Benchmarks by release

**The full series runs again for every release, before it is published.**

## Did a release get slower?

**No.** Here the programs of all releases and Rust take turns on the same input
within the same second, so the state of the PC affects all of them alike:

| Rust time ÷ Blood time | v0.1.0 | v0.6.0 | v0.6.1 |
|---|---:|---:|---:|
| One scoreboard, 224 launches each | 1.06 | 1.06 | 1.06 |
| Seven scoreboards, 32 launches each | 1.37 | 1.38 | 1.36 |

The same test gave 1.07 to 1.10 and 1.35 to 1.45 for all releases with
[v0.4.0](v0.4.0/turns.jsonl), [v0.5.0](v0.5.0/turns.jsonl) and [v0.6.0](v0.6.0/turns.jsonl).

The shipping commands of each release, on the same seven 16.24 replays, also in turns:

| Command | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 | v0.6.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `inspect` | 9.8 ms | 9.5 ms | 9.3 ms | 9.2 ms | 9.3 ms | 9.6 ms | 9.4 ms |
| `transport` | 86.0 ms | 88.8 ms | 93.8 ms | 89.7 ms | 87.5 ms | 84.7 ms | 86.5 ms |
| `deaths` |  | 93.4 ms | 93.5 ms | 95.1 ms | 96.5 ms | 97.1 ms | 96.5 ms |
| `vision` |  |  | 93.8 ms | 93.2 ms | 95.1 ms | 91.1 ms | 90.8 ms |
| `positions` |  |  |  | 122.6 ms | 119.9 ms | 124.0 ms | 123.5 ms |
| `wards` |  |  |  |  | 89.1 ms | 94.5 ms | 96.7 ms |
| `score` |  |  |  |  |  | 92.5 ms | 92.2 ms |
| `objectives` |  |  |  |  |  | 100.4 ms | 99.6 ms |
| `units` |  |  |  |  |  | 101.2 ms | 99.2 ms |
| `economy` |  |  |  |  |  | 97.4 ms | 97.6 ms |
| `stats` |  |  |  |  |  | 98.8 ms | 94.0 ms |
| `damage` |  |  |  |  |  | 91.8 ms | 93.2 ms |
| `health` |  |  |  |  |  | 97.9 ms | 99.1 ms |
| `casts` |  |  |  |  |  | 91.2 ms | 91.0 ms |
| `pings` |  |  |  |  |  | 87.0 ms | 88.5 ms |
| `recalls` |  |  |  |  |  | 121.7 ms | 126.0 ms |
| `all` |  |  |  |  |  |  | 161.8 ms |

Medians of 70 launches over replays of different length, so a median can jump from one
replay to the next. Replay by replay, no command of v0.6.1 differs from v0.6.0 by more
than 2.5% at the median. `all` gives fourteen timelines in less than twice the time of one.

**v0.6.1 was timed twice.** In the first run the CPU load reached 97% between two series,
from an unknown cause. The second run had no such peak and is the official one, although
the PC was a little busy throughout. The first gave 1.15 to 1.19 for one scoreboard, 1.53 for
the batch and 1.27 to 1.49 for transport. Its [raw data](v0.6.1/disturbed) is kept.

**A slower build was caught before v0.6.0 and not published.** The first program timed for v0.6.0
kept the scoreboard fields of the timelines for `summary` and `batch` too. Parsing took 3.03
instead of 2.06 ms, and the batch was at 1.29. Those commands now read only their own
fields. The [raw data](v0.6.0/unreleased) of that build is kept, and all figures of v0.6.0
on this page are of the program that was released. The `all` command of v0.6.1 first took
1.4 seconds, because it read the replay once per timeline. That was changed before the release.

The two tables of turns were timed twice for v0.5.0, because other commands ran on the PC
the first time. That [raw data](v0.5.0/disturbed) is kept as well.

## Rust and Blood, by session

Rust time divided by Blood time, from medians. Above 1 means Blood was faster.
**Do not read a trend along a row.** Each column is a separate session, and
sessions differ by more than the releases do, as the table above shows.

| What was timed | [v0.1.0](after/README.md) | [v0.2.0](v0.2.0/README.md) | [v0.3.0](v0.3.0/README.md) | [v0.4.0](v0.4.0/README.md) | [v0.5.0](v0.5.0/README.md) | [v0.6.0](v0.6.0/README.md) | [v0.6.1](v0.6.1/README.md) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Scoreboard summary of one replay, whole process | 1.12 to 1.15 | 1.10 to 1.16 | 1.03 to 1.07 | 0.94 to 1.02 | 1.13 to 1.24 | 1.02 to 1.05 | 1.08 to 1.19 |
| Scoreboard batch of seven replays, whole process | 1.41 | 1.47 | 1.35 | 1.23 | 1.48 | 1.37 | 1.40 |
| Parsing and serializing seven buffered footers | 3.13 | 3.21 | 2.94 | 3.02 | 3.15 | 3.08 | 3.24 |
| Legacy transport, whole process | 1.17 to 1.48 | 1.27 to 1.48 | 1.26 to 1.50 | 1.25 to 1.48 | 1.25 to 1.46 | 1.24 to 1.47 | 1.29 to 1.54 |
| Legacy transport, Zstandard inflation only | 1.13 to 1.51 | 1.18 to 1.61 | 1.18 to 1.59 | 1.18 to 1.56 | 1.17 to 1.56 | 1.17 to 1.56 | 1.23 to 1.70 |
| Legacy transport, block framing only | 2.05 to 2.20 | 2.08 to 2.21 | 2.09 to 2.22 | 2.10 to 2.24 | 2.07 to 2.18 | 2.07 to 2.21 | 2.15 to 2.31 |

Blood's peak memory was 0.1 to 3.3 MiB lower in all seven.

* **One scoreboard is close to a tie.** Most of its 8 to 10 ms is process start.
  Blood was slower than Rust for some replays in the v0.4.0 session and well ahead
  in the v0.5.0 one, which started on a busier PC. Taking turns, it leads by 6 to 10%.
  The 12 to 15% first published for v0.1.0 came from a session that suited Blood.
* **Slower p95.** Blood's p95 was worse than Rust's for metadata `single-1` in
  v0.1.0, `single-2` and `single-4` in v0.3.0, and `single-2`, `single-4`, `single-5`
  and `single-7` in v0.4.0. It was not worse from v0.5.0 on.
* **Stalls.** Some launches take far longer than normal. Transport samples over
  800 ms: two for Blood in v0.1.0, one for Rust in v0.2.0, four for Blood in v0.3.0,
  one for each in v0.4.0, one for Blood in v0.5.0, two for each in v0.6.0 and one for Rust in
  v0.6.1. The slowest were 4,730 ms for Blood, in v0.6.0, and 2,604 ms for Rust, in v0.6.1. Metadata samples over 90 ms: one for Blood in v0.2.0, one in v0.3.0 and two in
  v0.4.0, up to 900 ms, one for Rust in v0.5.0, 682 ms, and two in v0.6.1, up to 821 ms. The stage timers inside the transport samples
  stayed normal, so the delay was in launch, file access or scheduling. The cause
  is not known.

**v0.4.0 was measured twice.** During the first run, checks and commits for another
task ran on the PC, which breaks the rule below. The second run was undisturbed
and is the official one, although it is the worse one for Blood. The first gave 0.97 to
1.03 for one scoreboard, 1.30 for the batch and 1.30 to 1.54 for transport. Its
[tables and raw data](v0.4.0/disturbed/README.md) are kept.

These figures compare specific programs, not languages. Zstandard inflation
differs because Blood makes one call per record and Rust streams, with the same
library. No Rust program reads the timelines of 16.24, so there is no such comparison.

## Sessions

| | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 | v0.6.1 |
|---|---|---|---|---|---|---|---|
| Time, Toronto, 2026-12-30 and 31 | 20:21 to 20:24 | 21:47 to 21:51 | 21:51 to 21:54 | 22:21 to 22:25 | 22:43 to 22:46 | 01:14 to 01:17 | 02:05 to 02:09 |
| Sampled CPU load before, between and after | 11 to 40% | 3 to 34% | 4 to 29% | 5 to 38% | 2 to 48% | 4 to 25% | 12 to 52% |
| `rofl-bench.exe` | `c54bb5dcb55f` | `dcd45b1413d9` | `5326616bef40` | `981d95ffb679` | `9f1c1d55321c` | `55742bcc84bb` | `550b7142efb3` |
| `transport-bench.exe` | `40f108501de7` | `034fa4bcc8e6` | `27dfa5544561` | `2d7914b5a8fc` | `d5f2c789709d` | `b0d8e381526d` | `6c5b9ed19fd7` |
| `rofl.exe` | `a5075b6ea45e` | `46378fe81b30` | `e988b08045fe` | `ef51ec471d7f` | `059180e77b45` | `1907dd6e698e` | `f50504424b3a` |

Same [PC](README.md#test-machine), power plan, Rust programs, inputs, drivers and
expected output as in the [first comparison](after/README.md), which explains the
method. Hashes are the start of each SHA-256. Each session is 2,400 launches in
the order Rust, Blood, Blood, Rust. The two tables of turns were timed after the
v0.6.1 session, with 1,024 and 3,710 launches. Every launch returned the expected
bytes and no sample was dropped. Repeats are named above.
All of it is one PC within six hours, so differences of a few percent mean little.

## For the next release

1. Commit the release source. Build `rofl.exe`, `rofl-bench.exe` and
   `transport-bench.exe` from that commit, as in [usage](../BLOOD-USAGE.md#verify).
2. Close other work. Run both series with the
   [recorded commands](after/README.md#raw-data-and-reproduction) into a new
   `docs/benchmarks/vX.Y.Z` folder. Never run them in parallel with anything. If a run
   was disturbed, repeat it once, keep both and say so.
3. Time the programs and the shipping commands against the earlier releases, in turns:

   ```powershell
   python -B scripts/bench/turns.py "$results\turns.jsonl" $corpus "rust=$rust" "v0.3.0=$oldBench" "v0.4.0=$newBench"
   python -B scripts/bench/commands.py "$results\commands.jsonl" $corpus "v0.3.0=$old" "v0.4.0=$new"
   ```

4. Add a column to this page and update the README. Only then publish. The
   published `rofl.exe` must have the hash that was timed.
