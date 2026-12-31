# BEFORE · Windows Rust metadata baseline

Seven private ROFL2 files on patch 16.24.846.9498 passed exact scoreboard
checks. **No file qualified for transport timing.** The benchmark measures
a separate Rust comparator implementing the [frozen metadata contract](contract.md).
It does not measure the speed of a working upstream end-to-end replay command.
See [setup and exact commands](setup.md) and [harness](../../scripts/bench).

## Evidence and limits

* [Upstream probes](probes.json) cover every file in ordinal filename order.
  With a three-second per-process deadline, inspect exited 1 on all seven,
  summary timed out on all seven, and the corpus smoke test exited 101.
  An earlier stalled inspect prompted the deadline. The bounded run did
  not reproduce that stall. These are compatibility outcomes only.
* The full release test command without default features failed with
  E0433 twice. The integration target decode_replays imports game, which
  requires the emulator feature. The targeted release run passed 45
  library tests. There were zero binary tests and zero doctests. The
  nominal smoke pass with the samples variable unset was an early return.
  With fixtures supplied it failed, so no count of successful corpus
  walks is inferred. No compatible older fixtures were provided.
  Transport, decompression, block framing and events remain unmeasured.
* A separate untimed integration check called unchanged Replay::parse
  on each complete file. It verified footer bounds, version, duration,
  unique selection, champion and result for all seven. This check never
  iterated chunks. The timed comparator uses upstream FileHeader::parse
  and serde_json directly. Upstream Metadata::parse discards the tag and
  most counters. Reusing that projection would require reparsing statsJson.
* The private manifest freezes seven distinct SHA-256 hashes, file sizes,
  versions, player, rows and totals. The supplied independent oracle
  provides champion, result and K/D/A by filename stem. It agrees on
  **7 games, 1 win, 6 losses, 35 kills, 41 deaths and 37 assists**.
  Python independently reads the full files and derives the remaining
  fields. Those extra values have no separate third-party ground truth.
  Every child must match the complete compact Python serialization,
  including field order, item slots, objectives, support states and LF.
* Total source size was 126,740,674 bytes. The bounded batch requests
  703,785 bytes including headers and trailers. Normalization consumes
  703,554 JSON bytes. Hashing and the separate parser check read the
  complete files outside timing.

## Provenance

The upstream Toastaspiring/ROFL-X and fork intake revision is
`88954be66da506f188fbd134944fdfd8334ad846`. Local origin/main agrees.
This is an offline pin, with no live remote refresh. Work started at
`d4e12dd84cff475145f69e0f4e337ed3878204b6`, which adds two planning
documents and a shell setup script. The upstream source, tests, package
manifest, lockfile, [MIT license](../../LICENSE) and
[Mowokuma credits](../../CREDITS.md) are unchanged.

| Artifact | Digest |
|---|---|
| src Git tree | `32b61d43d35410eda90281c848f6aa354d435581` |
| tests Git tree | `c8601862667c909c0583550d169407780877ad0b` |
| Cargo.lock SHA-256 | `03fe794da0b4a22d8b182133247b6ee505e80a448bfd10dafb51a2218f8036e5` |
| Comparator Cargo.lock SHA-256 | `95651f6f1e2a55dcd24bd3b80b2788256540f2d76b56661ce32558fe66f3cd11` |
| Supplied rofl-x.exe SHA-256 | `72b444ac699899ea43ed3a83989bd6082571678ef2e855e8ec20d0e35101e1be` |
| rofl-before.exe SHA-256 | `38845b7123a7cb66cec8b5bb476fcc86e737f0761d9327b35c5d56fab8c9a01f` |

## Test machine

| Component | Configuration |
|---|---|
| OS | Windows 11 Pro x64 10.0.26300.9711, native processes |
| CPU | Core i7-12700K, 8 performance + 4 efficiency cores, 20 logical processors, WMI 3600 MHz, 25 MiB L3 |
| Board | ASUS ROG STRIX Z690-A GAMING WIFI D4, BIOS 4505 |
| RAM | 96 GiB DDR4-3200, two 16 GiB and two 32 GiB modules, 100,398,200 KiB visible |
| GPU | GeForce RTX 3070 Ti, unused by benchmark |
| Power | Ultimate Performance, existing desktop settings, scheduler-selected core, no affinity or clock controls |
| Storage | E: NTFS, WD_BLACK SN850X 1000GB PCIe NVMe SSD, 1,000,204,886,016 device bytes, about 245 GB free at setup. Fixtures, binaries, worktree and build output on this volume |
| Toolchain | rustc 1.100.0 (0ef1bc386, LLVM 23.1.5), cargo 1.100.0 (3acc79c0c), x86_64-pc-windows-msvc, VS 2019 Build Tools 14.29.30133, linker 14.29.30159.0, SDK 10.0.22621.0 |
| Driver | CPython 3.14.0 x64, PowerShell 7.6.11, Git 2.52.0.windows.1 |
| Build | Locked Cargo release, no extra RUSTFLAGS or profile overrides. ROFL-X 0.1.0 defaults off, no Unicorn emulator, no archives. clap 4.6.1, rayon 1.12.0, serde 1.0.228, serde_json 1.0.149, thiserror 1.0.69, zip 2.4.2, zstd 0.13.3 |

## Measurement

A single sequential driver runs one native, single-threaded child at a
time. Each of nine cases starts with a separately recorded validation
launch, then three warmups and 20 measured launches. Each round rotates
the starting case by one. No outliers are removed. A gate is the first
launch of that case in this run, after build and correctness work. File
hashing warms the cache. No cold-cache or isolated-host claim is made.

[Raw observations](observations.jsonl) contain anonymous case ordinals,
phase, round, input bytes, wall and measured nanoseconds, and peak working
set bytes. Single and batch measure process wall time. Normalize measures
one in-process pass over all seven buffered footers through serialization.
Its memory is the entire process peak, including preload. Windows
GetProcessMemoryInfo supplies PeakWorkingSetSize, including shared resident
pages. It cannot isolate parser heap allocations.

The table uses the median, nearest-rank p95 (19th of 20), sample standard
deviation and coefficient of variation. Sum is elapsed time across the
20 measured samples. Throughput divides logical input MiB by median seconds.
It excludes unread body bytes and does not estimate physical disk bandwidth.
All memory columns use MiB. Build time and validation are excluded.

The coordinated run took place on 2026-12-30 from 19:21:44 to 19:21:47
Toronto time. Research had finished and the coordinator paused other
project work. All 216 launches passed byte comparison. No specific
interference was observed. The largest single-case CV was 24.1%, so
small differences in launch time need cautious interpretation.

| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s | Peak MiB median / max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| single-1 | 13.341 | 9.061 | 12.233 | 1.634 | 17.2 | 190.255 | 10.61 | 5.15 / 5.15 |
| single-2 | 12.061 | 8.897 | 10.698 | 2.004 | 21.3 | 188.076 | 10.79 | 5.15 / 5.15 |
| single-3 | 17.654 | 8.908 | 10.206 | 0.677 | 7.5 | 179.946 | 10.78 | 5.15 / 5.16 |
| single-4 | 12.112 | 8.870 | 9.598 | 1.578 | 17.3 | 182.838 | 10.81 | 5.15 / 5.16 |
| single-5 | 11.083 | 8.708 | 9.561 | 0.438 | 4.9 | 177.464 | 10.99 | 5.15 / 5.15 |
| single-6 | 10.988 | 8.824 | 9.600 | 0.575 | 6.5 | 176.541 | 10.86 | 5.15 / 5.15 |
| single-7 | 10.888 | 8.889 | 9.834 | 2.269 | 24.1 | 188.423 | 10.77 | 5.15 / 5.15 |
| batch | 18.321 | 15.744 | 18.851 | 1.901 | 11.6 | 326.855 | 42.63 | 5.86 / 5.86 |
| normalize | 6.521 | 6.489 | 7.005 | 0.313 | 4.8 | 130.624 | 103.39 | 5.86 / 5.89 |

Measured launches total 1945.833 ms wall, including 335.437 ms for the full normalization processes.
