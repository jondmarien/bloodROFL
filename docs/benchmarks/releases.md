# Benchmarks by release

**Every release is timed against the one before it, before it is published.** Up to v0.7.0 the full series ran each
time, with Rust and all releases. It now runs only on request.

## v0.8.0 against v0.7.0

**Only `all` got slower, by 23%.** It gives sixteen timelines instead of fourteen. Both releases took turns on
the same seven 16.24 replays. The last column compares them replay by replay:

| Command | v0.7.0 | v0.8.0 | Difference |
|---|---:|---:|---:|
| `inspect` | 8.7 ms | 8.7 ms | +0.4% |
| `transport` | 85.9 ms | 86.0 ms | +0.4% |
| `deaths` | 88.3 ms | 89.7 ms | +0.8% |
| `vision` | 91.1 ms | 97.6 ms | +1.4% |
| `positions` | 127.0 ms | 125.6 ms | -1.7% |
| `wards` | 88.9 ms | 89.5 ms | +1.1% |
| `score` | 92.2 ms | 92.7 ms | +1.2% |
| `objectives` | 96.3 ms | 98.8 ms | +1.1% |
| `units` | 101.2 ms | 105.7 ms | +2.3% |
| `economy` | 102.4 ms | 98.0 ms | +0.8% |
| `stats` | 99.4 ms | 96.8 ms | -0.4% |
| `damage` | 99.8 ms | 102.9 ms | +1.6% |
| `health` | 110.4 ms | 110.6 ms | +1.5% |
| `casts` | 98.1 ms | 99.9 ms | +3.1% |
| `pings` | 99.3 ms | 99.0 ms | +2.2% |
| `recalls` | 122.0 ms | 121.2 ms | +0.5% |
| `all` | 179.0 ms | 214.2 ms | +22.9% |
| `paths` | 217.2 ms | 219.1 ms | +1.3% |
| `buffs` |  | 105.3 ms |  |
| `missiles` |  | 169.0 ms |  |

Nothing else differs by more than about 3%, and the scoreboards of both take the same time, 9.7 and 9.8 ms for one
and 12.3 and 12.2 ms for seven. The times of both are some percent above those of the v0.7.0 session below, because the
PC was busier. Turns make the comparison fair, but not the times themselves. [Raw data](v0.8.0/README.md).

## Did a release before get slower?

**No.** Here the programs of all releases and Rust take turns on the same input
within the same second, so the state of the PC affects all of them alike:

| Rust time ÷ Blood time | v0.1.0 | v0.6.1 | v0.7.0 |
|---|---:|---:|---:|
| One scoreboard, 224 launches each | 1.08 | 1.06 | 1.06 |
| Seven scoreboards, 32 launches each | 1.40 | 1.42 | 1.42 |

The same test gave 1.06 to 1.10 and 1.35 to 1.45 for all releases with [v0.4.0](v0.4.0/turns.jsonl),
[v0.5.0](v0.5.0/turns.jsonl), [v0.6.0](v0.6.0/turns.jsonl) and [v0.6.1](v0.6.1/turns.jsonl).

The shipping commands of each release, on the same seven 16.24 replays, also in turns:

| Command | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 | v0.6.1 | v0.7.0 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `inspect` | 8.6 ms | 8.8 ms | 8.7 ms | 8.9 ms | 8.8 ms | 8.8 ms | 8.7 ms | 8.7 ms |
| `transport` | 79.5 ms | 82.5 ms | 83.4 ms | 82.0 ms | 83.5 ms | 84.7 ms | 83.0 ms | 84.5 ms |
| `deaths` |  | 87.2 ms | 91.7 ms | 86.8 ms | 84.6 ms | 84.3 ms | 82.6 ms | 87.7 ms |
| `vision` |  |  | 86.4 ms | 87.3 ms | 89.9 ms | 84.9 ms | 83.9 ms | 83.6 ms |
| `positions` |  |  |  | 117.3 ms | 114.2 ms | 123.5 ms | 115.1 ms | 115.5 ms |
| `wards` |  |  |  |  | 83.8 ms | 86.3 ms | 86.1 ms | 88.1 ms |
| `score` |  |  |  |  |  | 89.3 ms | 87.9 ms | 89.2 ms |
| `objectives` |  |  |  |  |  | 91.6 ms | 90.8 ms | 91.6 ms |
| `units` |  |  |  |  |  | 98.9 ms | 95.2 ms | 100.3 ms |
| `economy` |  |  |  |  |  | 91.7 ms | 92.6 ms | 92.1 ms |
| `stats` |  |  |  |  |  | 94.7 ms | 92.9 ms | 90.6 ms |
| `damage` |  |  |  |  |  | 89.7 ms | 89.0 ms | 88.1 ms |
| `health` |  |  |  |  |  | 101.4 ms | 99.1 ms | 103.0 ms |
| `casts` |  |  |  |  |  | 89.9 ms | 89.2 ms | 90.5 ms |
| `pings` |  |  |  |  |  | 87.6 ms | 85.2 ms | 85.9 ms |
| `recalls` |  |  |  |  |  | 113.9 ms | 113.4 ms | 114.1 ms |
| `all` |  |  |  |  |  |  | 154.8 ms | 156.1 ms |
| `paths` |  |  |  |  |  |  |  | 197.2 ms |

Medians of 70 launches over replays of different length, so a median can jump from one
replay to the next. Replay by replay, no command of v0.7.0 differs from v0.6.1 by more
than 2.2% at the median. The parser of v0.7.0 also reads shields and the aim of casts, and
`health`, `casts`, `economy` and `all` did not get slower by more than that. `all` gives
fourteen timelines in less than twice the time of one. `paths` is new and takes longest,
because it prints about 10 MB. The match viewer is not part of these figures.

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

| What was timed | [v0.1.0](after/README.md) | [v0.2.0](v0.2.0/README.md) | [v0.3.0](v0.3.0/README.md) | [v0.4.0](v0.4.0/README.md) | [v0.5.0](v0.5.0/README.md) | [v0.6.0](v0.6.0/README.md) | [v0.6.1](v0.6.1/README.md) | [v0.7.0](v0.7.0/README.md) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Scoreboard summary of one replay, whole process | 1.12 to 1.15 | 1.10 to 1.16 | 1.03 to 1.07 | 0.94 to 1.02 | 1.13 to 1.24 | 1.02 to 1.05 | 1.08 to 1.19 | 1.02 to 1.05 |
| Scoreboard batch of seven replays, whole process | 1.41 | 1.47 | 1.35 | 1.23 | 1.48 | 1.37 | 1.40 | 1.38 |
| Parsing and serializing seven buffered footers | 3.13 | 3.21 | 2.94 | 3.02 | 3.15 | 3.08 | 3.24 | 3.12 |
| Legacy transport, whole process | 1.17 to 1.48 | 1.27 to 1.48 | 1.26 to 1.50 | 1.25 to 1.48 | 1.25 to 1.46 | 1.24 to 1.47 | 1.29 to 1.54 | 1.27 to 1.46 |
| Legacy transport, Zstandard inflation only | 1.13 to 1.51 | 1.18 to 1.61 | 1.18 to 1.59 | 1.18 to 1.56 | 1.17 to 1.56 | 1.17 to 1.56 | 1.23 to 1.70 | 1.22 to 1.57 |
| Legacy transport, block framing only | 2.05 to 2.20 | 2.08 to 2.21 | 2.09 to 2.22 | 2.10 to 2.24 | 2.07 to 2.18 | 2.07 to 2.21 | 2.15 to 2.31 | 2.09 to 2.23 |

Blood's peak memory was 0.1 to 3.3 MiB lower in all eight.

* **One scoreboard is close to a tie.** Most of its 8 to 10 ms is process start.
  Blood was slower than Rust for some replays in the v0.4.0 session and well ahead
  in the v0.5.0 one, which started on a busier PC. Taking turns, it leads by 6 to 10%.
  The 12 to 15% first published for v0.1.0 came from a session that suited Blood.
* **Slower p95.** Blood's p95 was worse than Rust's for metadata `single-1` in
  v0.1.0, `single-2` and `single-4` in v0.3.0, and `single-2`, `single-4`, `single-5`
  and `single-7` in v0.4.0, and `single-1` in v0.7.0. It was not worse in between.
* **Stalls.** Some launches take far longer than normal. Transport samples over
  800 ms: two for Blood in v0.1.0, one for Rust in v0.2.0, four for Blood in v0.3.0,
  one for each in v0.4.0, one for Blood in v0.5.0, two for each in v0.6.0 and one for Rust in
  v0.6.1. The slowest were 4,730 ms for Blood, in v0.6.0, and 2,604 ms for Rust, in v0.6.1. Metadata samples over 90 ms: one for Blood in v0.2.0, one in v0.3.0 and two in
  v0.4.0, up to 900 ms, one for Rust in v0.5.0, 682 ms, and two in v0.6.1, up to 821 ms. The stage timers inside the transport samples
  stayed normal, so the delay was in launch, file access or scheduling. The cause
  is not known. v0.7.0 had no such stall.

**v0.4.0 was measured twice.** During the first run, checks and commits for another
task ran on the PC, which breaks the rule below. The second run was undisturbed
and is the official one, although it is the worse one for Blood. The first gave 0.97 to
1.03 for one scoreboard, 1.30 for the batch and 1.30 to 1.54 for transport. Its
[tables and raw data](v0.4.0/disturbed/README.md) are kept.

These figures compare specific programs, not languages. Zstandard inflation
differs because Blood makes one call per record and Rust streams, with the same
library. No Rust program reads the timelines of 16.24, so there is no such comparison.

## Sessions

| | v0.1.0 | v0.2.0 | v0.3.0 | v0.4.0 | v0.5.0 | v0.6.0 | v0.6.1 | v0.7.0 |
|---|---|---|---|---|---|---|---|---|
| Time, Toronto, 2026-12-30 and 31 | 20:21 to 20:24 | 21:47 to 21:51 | 21:51 to 21:54 | 22:21 to 22:25 | 22:43 to 22:46 | 01:14 to 01:17 | 02:05 to 02:09 | 19:03 to 19:07 |
| Sampled CPU load before, between and after | 11 to 40% | 3 to 34% | 4 to 29% | 5 to 38% | 2 to 48% | 4 to 25% | 12 to 52% | 3 to 34% |
| `rofl-bench.exe` | `c54bb5dcb55f` | `dcd45b1413d9` | `5326616bef40` | `981d95ffb679` | `9f1c1d55321c` | `55742bcc84bb` | `550b7142efb3` | `c4204aaf6d4e` |
| `transport-bench.exe` | `40f108501de7` | `034fa4bcc8e6` | `27dfa5544561` | `2d7914b5a8fc` | `d5f2c789709d` | `b0d8e381526d` | `6c5b9ed19fd7` | `ce29b92e4f73` |
| `rofl.exe` | `a5075b6ea45e` | `46378fe81b30` | `e988b08045fe` | `ef51ec471d7f` | `059180e77b45` | `1907dd6e698e` | `f50504424b3a` | `a33be9c25006` |

Same [PC](README.md#test-machine), power plan, Rust programs, inputs, drivers and
expected output as in the [first comparison](after/README.md), which explains the
method. Hashes are the start of each SHA-256. Each session is 2,400 launches in
the order Rust, Blood, Blood, Rust. The two tables of turns were timed after the
v0.7.0 session, with 1,024 and 4,970 launches. Every launch returned the expected
bytes and no sample was dropped. Repeats are named above.

v0.8.0 was timed on 2027-01-02 from 02:03 to 02:09 with 2,660 and 512 launches, at a sampled load of 8 to 67%. Its
`rofl.exe` is `8fca05e2cda7` and its `rofl-bench.exe` `bd6c0689a97f`.

All of it is one PC within a day, so differences of a few percent mean little.

## For the next release

1. Commit the release source. Build `rofl.exe` and `rofl-bench.exe` from that commit, as in
   [usage](../BLOOD-USAGE.md#verify).
2. Close other work, and never run this in parallel with anything. Time both programs against those of
   the last release only, in turns, into a new `docs/benchmarks/vX.Y.Z` folder:

   ```powershell
   python -B scripts/bench/commands.py "$results\commands.jsonl" $corpus "v0.7.0=$old" "v0.8.0=$new"
   python -B scripts/bench/turns.py "$results\turns.jsonl" $corpus "v0.7.0=$oldBench" "v0.8.0=$newBench"
   ```

   It takes about five minutes. If a run was disturbed, repeat it once, keep both and say so.
3. Add the release to this page and update the README. Only then publish. The
   published `rofl.exe` must have the hash that was timed.

### The full series, on request

It times Rust and every release, and takes about 15 minutes. Build `transport-bench.exe` too. Run both
series with the [recorded commands](after/README.md#raw-data-and-reproduction), then the two scripts
above with more programs: `"rust=$rust"` for `turns.py`, and one `vX.Y.Z=` for each release.
