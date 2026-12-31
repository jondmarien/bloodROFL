# Supplemental BEFORE · legacy ROFL2 transport

**14 of 18 ROFL2 inputs passed.** The two fixed seven-file batches took
**502.687 ms** and **520.626 ms** at the median. Inflation accounted for
27.437 seconds of the 43.800 seconds of measured wall time. Framing took
9.112 seconds. These are single-threaded Rust measurements on the verified
GameChunk subset. No Blood code or timing is included.

The supplied legacy corpus arrived after the [metadata BEFORE](../README.md).
That run remains frozen. This supplement uses a different corpus, whole-file
reads and a different task. Compare only against a later run of the
[same contract](contract.md). See [reproduction commands](setup.md),
[driver and comparator](../../../scripts/bench-transport) and
[all anonymous observations](observations.jsonl).

## Correctness gate

All 22 file sizes, hashes and format values matched the supplied private
reference. Each of the 18 ROFL2 version strings matched. The four format-0
files were classified from the header and excluded. The independent Python
walker verified physical record boundaries before decoding any frame. For
each accepted input it inflated tag 1 bodies with the Python Zstandard
binding and walked markers and lengths independently of Rust. The stock
release transport smoke executable also ran on every ROFL2 file in
isolation. Its success message had to identify one replay and the expected
chunk and block totals. No skip or error qualified for timing.

| Outcome | Files | Observed builds and multiplicities |
|---|---:|---|
| Passed | 14 | 15.15.701.6241 ×2, 15.18.710.2811 ×4, 15.19.714.7225, 15.19.715.1836, 15.23.728.3286, 16.8.764.3737, 16.13.791.5903, 16.14.794.5912, 16.14.794.9266, 16.18.817.5716 |
| Chunk walk failed | 4 | 16.21.834.2754, 16.24.845.1217, 16.24.846.9498 ×2 |
| Outside ROFL2 | 4 | Format 0 |

For the four failed walks, Python found a physical record overrun or
incomplete header and the stock test failed in the chunk walk. The
restricted comparator rejected an unknown stream earlier. These outcomes
are consistent with incompatible framing. They do not establish that the
files are corrupt or that all files on any patch behave the same way.

| Accepted corpus, one pass | Total |
|---|---:|
| All physical records | 1,428 |
| GameChunk bodies inflated and framed | 931 |
| Keyframes counted and skipped | 469 |
| Start keyframes counted and skipped | 14 |
| Start sentinels counted and skipped | 14 |
| GameChunk blocks | 20,071,224 |
| Complete input bytes | 211,712,412 |
| Compressed GameChunk bytes | 177,667,137 |
| Inflated GameChunk bytes | 631,612,381 |
| Block payload bytes | 520,555,986 |

The supplied reference and isolated stock smoke checks cover record and
block counts. The independent walker supplies the additional stream and
byte counts. All ten integer fields in every result were compared byte
for byte, including each row of each batch. The two Zstandard bindings
share the same underlying library version. This checks length and framing
agreement, without an independent codec or an oracle for decoded payload
contents. No packet semantics, game state, keyframe decompression or
event decoding were tested. The comparator skips metadata parsing, unlike
the stock smoke test. The latter is an untimed correctness check.

## Provenance and host

Pinned offline to Toastaspiring/ROFL-X and fork intake revision
`88954be66da506f188fbd134944fdfd8334ad846`, matching local origin/main.
The source, tests, Cargo.toml, Cargo.lock, [MIT license](../../../LICENSE)
and [Mowokuma credits](../../../CREDITS.md) match that revision. The new
crate calls the unmodified FileHeader, ChunkIterator, decompress_chunk
and BlockIterator with upstream defaults disabled. It adds size, frame,
stream and consumption checks for this workload. The timed executable is
a separate comparator built from those components.

| Artifact | Digest |
|---|---|
| Source Git tree | `32b61d43d35410eda90281c848f6aa354d435581` |
| Tests Git tree | `c8601862667c909c0583550d169407780877ad0b` |
| Root lock SHA-256 | `03fe794da0b4a22d8b182133247b6ee505e80a448bfd10dafb51a2218f8036e5` |
| Transport lock SHA-256 | `6df3c5e04a8017080199db8712347afd6afbeaf0bc0c58ec8c0b4ee091353e5f` |
| Release smoke executable SHA-256 | `1c432be87c0a3d7235e179dc5ecf5b8088ec59bbf13298e9069f74782fc1afc3` |
| Release comparator SHA-256 | `a0f4d97dd8fb426850ff365ef1e1c63fe5e7ebb95ff38b65c188ccdeb5f3b075` |
| Public observations SHA-256 | `64de0134545c13e2e531fa9cf865a765d2c729c4977a365838c9af7e5f637212` |

Same native [Windows machine and toolchain](../README.md#test-machine).
Windows 11 Pro x64 10.0.26300.9711, i7-12700K (12 cores, 20 logical),
96 GiB DDR4-3200, Ultimate Performance, E: NTFS WD_BLACK SN850X 1 TB
NVMe with about 244 GB free. PowerShell 7.6.11 and CPython 3.14.0 x64.
Rust 1.100.0 (0ef1bc386), Cargo 1.100.0 (3acc79c0c), LLVM 23.1.5,
x86_64-pc-windows-msvc, linker 14.29.30159.0. Locked offline release,
no profile or RUSTFLAGS overrides, no emulator. zstd 0.13.3, zstd-safe
7.2.4 and Zstandard 1.5.7. One sequential driver, one child at a time,
no CPU affinity or OS changes.

## Reading the tables

The coordinated window ran 2026-12-30, 19:32:18–19:33:13 Toronto time
with research complete and the other project worker paused. After 16
untimed comparator checks, all 384 measured-mode launches passed.
Each case has one recorded first measured-mode launch (Gate), three
warmups and 20 retained samples. The first case rotates by one each
round within each phase. All file hashes were checked before and after.
The caches were warm. No cold-start, disk speed or exclusive-host claim
is made. No observed sample was removed. Single-file wall-time CV reached
22.3%, so small differences should be interpreted cautiously.

Each table uses median and nearest-rank p95 (19th of 20), sample standard
deviation, CV (100 × SD / mean), and sum across the 20 samples. MiB/s
divides logical input MiB by median seconds. Denominators are whole file
bytes for process wall, compressed GameChunk bytes for inflation and
inflated GameChunk bytes for framing. Framing skips payloads, so its rate
describes logical span rather than memory bandwidth. The stage clocks
sum only their respective intervals in each child. Process wall includes
startup, I/O, traversal, both stages, output and exit. Memory is the
Windows PeakWorkingSetSize of the whole child including shared pages.
Totals count both workload shapes. Compilation, verification and warmups
are excluded.

## Whole process

| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s | Peak MiB median / max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 69.141 | 72.019 | 85.223 | 6.898 | 9.5 | 1451.557 | 154.31 | 18.95 / 19.82 |
| single-02 | 51.985 | 60.069 | 89.395 | 14.281 | 22.3 | 1283.186 | 157.01 | 17.15 / 18.05 |
| single-03 | 83.028 | 83.603 | 99.343 | 7.033 | 8.3 | 1694.555 | 158.79 | 21.21 / 22.64 |
| single-04 | 103.936 | 105.928 | 125.189 | 10.151 | 9.5 | 2138.889 | 177.36 | 26.86 / 27.50 |
| single-05 | 74.446 | 74.975 | 89.849 | 6.734 | 8.8 | 1523.533 | 173.51 | 20.83 / 21.73 |
| single-06 | 103.710 | 93.548 | 105.123 | 7.663 | 8.2 | 1875.383 | 176.88 | 24.28 / 25.78 |
| single-07 | 81.121 | 78.444 | 89.247 | 6.445 | 8.1 | 1593.321 | 172.15 | 21.09 / 22.66 |
| single-08 | 85.497 | 84.061 | 97.746 | 6.650 | 7.7 | 1734.341 | 177.01 | 22.81 / 23.67 |
| single-09 | 84.732 | 86.530 | 103.471 | 9.104 | 10.3 | 1765.473 | 167.80 | 23.42 / 23.42 |
| single-10 | 83.645 | 83.626 | 113.071 | 11.711 | 13.2 | 1775.623 | 172.15 | 23.06 / 23.07 |
| single-11 | 94.629 | 81.933 | 97.246 | 7.626 | 9.0 | 1699.773 | 206.65 | 23.23 / 23.24 |
| single-12 | 91.328 | 90.073 | 107.064 | 8.181 | 9.0 | 1827.753 | 196.14 | 23.82 / 24.07 |
| single-13 | 98.944 | 94.936 | 105.419 | 6.404 | 6.7 | 1904.156 | 211.33 | 26.37 / 26.40 |
| single-14 | 44.284 | 42.743 | 50.924 | 3.751 | 8.4 | 889.098 | 182.01 | 14.15 / 14.16 |
| batch-a | 497.034 | 502.687 | 556.900 | 33.176 | 6.5 | 10226.345 | 190.31 | 26.86 / 26.86 |
| batch-b | 517.068 | 520.626 | 561.270 | 23.341 | 4.5 | 10417.107 | 204.06 | 26.54 / 26.54 |

Total across 320 measured launches was 43.800093 seconds.

## GameChunk inflation

| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 37.520 | 40.556 | 47.712 | 3.951 | 9.6 | 820.876 | 229.57 |
| single-02 | 26.485 | 33.023 | 38.818 | 3.468 | 10.5 | 660.768 | 239.90 |
| single-03 | 50.145 | 50.692 | 56.149 | 3.578 | 6.9 | 1030.054 | 221.17 |
| single-04 | 64.006 | 67.104 | 78.194 | 7.370 | 11.0 | 1342.089 | 234.00 |
| single-05 | 44.487 | 45.743 | 54.637 | 4.087 | 8.8 | 928.774 | 237.26 |
| single-06 | 65.250 | 57.984 | 66.203 | 5.852 | 10.1 | 1163.330 | 237.11 |
| single-07 | 46.444 | 46.153 | 54.320 | 4.262 | 9.0 | 945.515 | 244.03 |
| single-08 | 49.733 | 50.110 | 56.866 | 3.598 | 7.0 | 1021.890 | 249.12 |
| single-09 | 48.887 | 50.356 | 59.403 | 5.559 | 10.8 | 1028.057 | 229.89 |
| single-10 | 51.202 | 52.002 | 66.275 | 6.442 | 11.7 | 1100.815 | 251.68 |
| single-11 | 55.477 | 48.753 | 57.065 | 4.218 | 8.4 | 1001.806 | 286.64 |
| single-12 | 53.609 | 54.362 | 63.857 | 5.322 | 9.8 | 1083.456 | 271.82 |
| single-13 | 57.521 | 57.689 | 63.278 | 5.398 | 9.5 | 1141.992 | 287.44 |
| single-14 | 23.046 | 23.503 | 27.315 | 1.690 | 7.0 | 484.413 | 295.50 |
| batch-a | 325.554 | 335.652 | 371.389 | 22.398 | 6.6 | 6825.349 | 238.37 |
| batch-b | 339.149 | 343.892 | 364.738 | 15.801 | 4.6 | 6857.555 | 260.04 |

Total across 320 measured launches was 27.436740 seconds.

## GameChunk block framing

| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 14.660 | 14.672 | 16.777 | 1.013 | 6.8 | 298.087 | 2887.56 |
| single-02 | 11.472 | 12.331 | 13.762 | 0.770 | 6.2 | 249.197 | 2858.52 |
| single-03 | 15.176 | 15.883 | 16.818 | 0.659 | 4.2 | 316.984 | 2959.10 |
| single-04 | 20.431 | 21.144 | 23.154 | 1.266 | 5.9 | 426.251 | 2832.06 |
| single-05 | 13.314 | 13.403 | 15.473 | 1.051 | 7.6 | 274.742 | 3030.82 |
| single-06 | 19.898 | 18.233 | 19.464 | 0.748 | 4.1 | 367.108 | 2939.29 |
| single-07 | 16.229 | 16.409 | 18.040 | 0.945 | 5.7 | 331.398 | 2882.17 |
| single-08 | 16.923 | 17.230 | 18.911 | 0.938 | 5.3 | 352.062 | 3023.55 |
| single-09 | 18.223 | 18.737 | 21.588 | 1.379 | 7.2 | 380.910 | 2748.04 |
| single-10 | 14.453 | 15.545 | 18.710 | 1.486 | 9.4 | 317.509 | 2965.20 |
| single-11 | 20.718 | 17.749 | 19.642 | 0.926 | 5.2 | 359.274 | 2035.86 |
| single-12 | 19.348 | 18.848 | 19.963 | 0.754 | 4.0 | 373.726 | 1911.21 |
| single-13 | 18.970 | 19.068 | 19.901 | 0.575 | 3.0 | 384.337 | 2086.84 |
| single-14 | 6.807 | 6.972 | 7.514 | 0.289 | 4.1 | 140.304 | 2112.36 |
| batch-a | 113.610 | 110.393 | 122.093 | 5.913 | 5.3 | 2251.228 | 2953.08 |
| batch-b | 111.924 | 114.093 | 121.007 | 3.180 | 2.8 | 2288.940 | 2422.19 |

Total across 320 measured launches was 9.112057 seconds.
