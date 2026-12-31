# Benchmarks by release

**The full series runs again for every release, before it is published.**

## Rust and Blood

Rust time divided by Blood time, from medians. Above 1 means Blood was faster.

| What was timed | [v0.1.0](after/README.md) | [v0.2.0](v0.2.0/README.md) | [v0.3.0](v0.3.0/README.md) |
|---|---:|---:|---:|
| Scoreboard summary of one replay, whole process | 1.12 to 1.15 | 1.10 to 1.16 | **1.03 to 1.07** |
| Scoreboard batch of seven replays, whole process | 1.41 | 1.47 | 1.35 |
| Parsing and serializing seven buffered footers | 3.13 | 3.21 | 2.94 |
| Legacy transport, whole process | 1.17 to 1.48 | 1.27 to 1.48 | 1.26 to 1.50 |
| Legacy transport, Zstandard inflation only | 1.13 to 1.51 | 1.18 to 1.61 | 1.18 to 1.59 |
| Legacy transport, block framing only | 2.05 to 2.20 | 2.08 to 2.21 | 2.09 to 2.22 |

Blood's peak memory was 0.1 to 3.3 MiB lower in all three.

* **One scoreboard is close to a tie in the v0.3.0 session.** The Rust program is
  the same file each time, yet its single-replay median moved from 9.1 to 9.7 to 8.7 ms
  between sessions, and Blood's from 8.0 to 8.5 to 8.3 ms. Most of that time is
  process start. The direct test below shows no slowdown for `inspect`.
* **Slower p95.** Blood's p95 was worse than Rust's for metadata `single-1` in
  v0.1.0 and for `single-2` and `single-4` in v0.3.0.
* **Stalls.** Some launches take far longer than normal. Transport samples over
  800 ms: two for Blood in v0.1.0, one for Rust in v0.2.0 and four for Blood in
  v0.3.0, the slowest 2,440 ms. One Blood metadata sample in v0.3.0 took 497 ms.
  The stage timers inside the transport samples stayed normal, so the delay was in
  launch, file access or scheduling. Blood has more of them, and the cause is not known.

These figures compare specific programs, not languages. Zstandard inflation
differs because Blood makes one call per record and Rust streams, with the same
library. No Rust program reads deaths or vision on 16.24, so there is no such
comparison.

## Release against release

The programs above have their own frozen entry points, so they cannot show a
slowdown in the shipping commands. This table times the real `rofl.exe` of each
release on the same seven 16.24 replays, in turns within each round.

| Command | v0.1.0 | v0.2.0 | v0.3.0 |
|---|---:|---:|---:|
| `inspect` | 8.4 ms | 8.3 ms | 8.3 ms |
| `transport` | 79.1 ms | 80.2 ms | 81.1 ms |
| `deaths` | | 83.3 ms | 86.7 ms |
| `vision` | | | 87.3 ms |

Medians of 70 launches. **`transport` has become slightly slower**, by a median of
3.7% per replay since v0.1.0. It shares its block walker with `deaths` and
`vision`, which now look at every block on the way.

## Sessions

| | v0.1.0 | v0.2.0 | v0.3.0 |
|---|---|---|---|
| Time, Toronto, 2026-12-30 | 20:21 to 20:24 | 21:47 to 21:51 | 21:51 to 21:54 |
| Sampled CPU load before, between and after | 11 to 40% | 3 to 34% | 4 to 29% |
| `rofl-bench.exe` | `c54bb5dcb55f` | `dcd45b1413d9` | `5326616bef40` |
| `transport-bench.exe` | `40f108501de7` | `034fa4bcc8e6` | `27dfa5544561` |
| `rofl.exe` | `a5075b6ea45e` | `46378fe81b30` | `e988b08045fe` |

Same [PC](README.md#test-machine), power plan, Rust programs, inputs, drivers and
expected output as in the [first comparison](after/README.md), which explains the
method. Hashes are the start of each SHA-256. Each session is 2,400 launches in
the order Rust, Blood, Blood, Rust. The release table is 630 more, all timed right
after the v0.3.0 session. Every launch returned the expected bytes. Nothing was dropped or repeated.
All of it is one PC on one day, so differences of a few percent mean little.

## For the next release

1. Commit the release source. Build `rofl.exe`, `rofl-bench.exe` and
   `transport-bench.exe` from that commit, as in [usage](../BLOOD-USAGE.md#verify).
2. Close other work. Run both series with the
   [recorded commands](after/README.md#raw-data-and-reproduction) into a new
   `docs/benchmarks/vX.Y.Z` folder. Never run them in parallel with anything.
3. Time the shipping commands against the earlier releases:

   ```powershell
   python -B scripts/bench/commands.py "$results\commands.jsonl" $corpus "v0.2.0=$old" "v0.3.0=$new"
   ```

4. Add a column to this page and update the README. Only then publish. The
   published `rofl.exe` must have the hash that was timed.
