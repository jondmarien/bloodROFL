# Benchmarks by release

**The full series runs again for every release, before it is published.**

## Did a release get slower?

**No.** Here the programs of all releases and Rust take turns on the same input
within the same second, so the state of the PC affects all of them alike:

| Rust time ÷ Blood time | v0.1.0 | v0.5.0 | v0.6.0 |
|---|---:|---:|---:|
| One scoreboard, 224 launches each | 1.09 | 1.10 | 1.09 |
| Seven scoreboards, 32 launches each | 1.35 | 1.37 | 1.39 |

The same test gave 1.07 to 1.10 and 1.37 to 1.45 for all releases [with v0.4.0](v0.4.0/turns.jsonl)
and [with v0.5.0](v0.5.0/turns.jsonl).

The shipping commands of each release, on the same seven 16.24 replays, also in turns:

| Command | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 |
|---|---:|---:|---:|---:|---:|---:|
| `inspect` | 9.6 ms | 9.5 ms | 9.4 ms | 9.4 ms | 9.3 ms | 9.3 ms |
| `transport` | 88.6 ms | 87.0 ms | 88.4 ms | 89.7 ms | 90.7 ms | 87.5 ms |
| `deaths` | | 88.6 ms | 91.1 ms | 91.5 ms | 92.0 ms | 91.5 ms |
| `vision` | | | 86.6 ms | 88.6 ms | 87.2 ms | 89.7 ms |
| `positions` | | | | 118.6 ms | 118.2 ms | 127.0 ms |
| `wards` | | | | | 87.7 ms | 92.4 ms |

New in v0.6.0:

| `score` | `objectives` | `units` | `economy` | `stats` | `damage` | `health` | `casts` | `pings` | `recalls` |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 89.9 ms | 93.9 ms | 93.0 ms | 96.4 ms | 94.6 ms | 92.3 ms | 103.7 ms | 91.6 ms | 88.1 ms | 117.6 ms |

Medians of 70 launches over replays of different length, so a median can jump from one
replay to the next. Replay by replay, the median difference between v0.6.0 and v0.5.0 is
at most 1.6%, for `positions`, and 0.2% for `wards`.

**A slower build was caught here and not published.** The first program timed for v0.6.0
kept the scoreboard fields of the timelines for `summary` and `batch` too. Parsing took 3.03
instead of 2.06 ms, and the batch was at 1.29. Those commands now read only their own
fields. The [raw data](v0.6.0/unreleased) of that build is kept, and all figures of v0.6.0
on this page are of the program that was released.

The two tables of turns were timed twice for v0.5.0, because other commands ran on the PC
the first time. That [raw data](v0.5.0/disturbed) is kept as well.

## Rust and Blood, by session

Rust time divided by Blood time, from medians. Above 1 means Blood was faster.
**Do not read a trend along a row.** Each column is a separate session, and
sessions differ by more than the releases do, as the table above shows.

| What was timed | [v0.1.0](after/README.md) | [v0.2.0](v0.2.0/README.md) | [v0.3.0](v0.3.0/README.md) | [v0.4.0](v0.4.0/README.md) | [v0.5.0](v0.5.0/README.md) | [v0.6.0](v0.6.0/README.md) |
|---|---:|---:|---:|---:|---:|---:|
| Scoreboard summary of one replay, whole process | 1.12 to 1.15 | 1.10 to 1.16 | 1.03 to 1.07 | 0.94 to 1.02 | 1.13 to 1.24 | 1.02 to 1.05 |
| Scoreboard batch of seven replays, whole process | 1.41 | 1.47 | 1.35 | 1.23 | 1.48 | 1.37 |
| Parsing and serializing seven buffered footers | 3.13 | 3.21 | 2.94 | 3.02 | 3.15 | 3.08 |
| Legacy transport, whole process | 1.17 to 1.48 | 1.27 to 1.48 | 1.26 to 1.50 | 1.25 to 1.48 | 1.25 to 1.46 | 1.24 to 1.47 |
| Legacy transport, Zstandard inflation only | 1.13 to 1.51 | 1.18 to 1.61 | 1.18 to 1.59 | 1.18 to 1.56 | 1.17 to 1.56 | 1.17 to 1.56 |
| Legacy transport, block framing only | 2.05 to 2.20 | 2.08 to 2.21 | 2.09 to 2.22 | 2.10 to 2.24 | 2.07 to 2.18 | 2.07 to 2.21 |

Blood's peak memory was 0.1 to 3.3 MiB lower in all six.

* **One scoreboard is close to a tie.** Most of its 8 to 10 ms is process start.
  Blood was slower than Rust for some replays in the v0.4.0 session and well ahead
  in the v0.5.0 one, which started on a busier PC. Taking turns, it leads by 7 to 10%.
  The 12 to 15% first published for v0.1.0 came from a session that suited Blood.
* **Slower p95.** Blood's p95 was worse than Rust's for metadata `single-1` in
  v0.1.0, `single-2` and `single-4` in v0.3.0, and `single-2`, `single-4`, `single-5`
  and `single-7` in v0.4.0. It was not worse in v0.5.0 and v0.6.0.
* **Stalls.** Some launches take far longer than normal. Transport samples over
  800 ms: two for Blood in v0.1.0, one for Rust in v0.2.0, four for Blood in v0.3.0,
  one for each in v0.4.0, one for Blood in v0.5.0 and two for each in v0.6.0. The slowest
  were 4,730 ms for Blood, in v0.6.0, and 2,391 ms for Rust. Metadata samples over 90 ms: one for Blood in v0.2.0, one in v0.3.0 and two in
  v0.4.0, up to 900 ms, one for Rust in v0.5.0, 682 ms, and none in v0.6.0. The stage timers inside the transport samples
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

| | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 |
|---|---|---|---|---|---|---|
| Time, Toronto, 2026-12-30 and 31 | 20:21 to 20:24 | 21:47 to 21:51 | 21:51 to 21:54 | 22:21 to 22:25 | 22:43 to 22:46 | 01:14 to 01:17 |
| Sampled CPU load before, between and after | 11 to 40% | 3 to 34% | 4 to 29% | 5 to 38% | 2 to 48% | 4 to 25% |
| `rofl-bench.exe` | `c54bb5dcb55f` | `dcd45b1413d9` | `5326616bef40` | `981d95ffb679` | `9f1c1d55321c` | `55742bcc84bb` |
| `transport-bench.exe` | `40f108501de7` | `034fa4bcc8e6` | `27dfa5544561` | `2d7914b5a8fc` | `d5f2c789709d` | `b0d8e381526d` |
| `rofl.exe` | `a5075b6ea45e` | `46378fe81b30` | `e988b08045fe` | `ef51ec471d7f` | `059180e77b45` | `1907dd6e698e` |

Same [PC](README.md#test-machine), power plan, Rust programs, inputs, drivers and
expected output as in the [first comparison](after/README.md), which explains the
method. Hashes are the start of each SHA-256. Each session is 2,400 launches in
the order Rust, Blood, Blood, Rust. The two tables of turns were timed after the
v0.6.0 session, with 1,024 and 2,520 launches. Every launch returned the expected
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
