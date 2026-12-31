# AFTER · Rust and Blood on the same Windows machine

Blood was faster than the Rust comparators at the median in every case, and
its peak memory was slightly lower. The size of the difference depends on
what is timed.

| What was timed | Rust ÷ Blood, medians |
|---|---:|
| Scoreboard summary of one replay, whole process | 1.12 to 1.15 |
| Scoreboard batch of seven replays, whole process | 1.41 |
| Parsing and serializing seven buffered footers | 3.13 |
| Legacy transport, whole process | 1.17 to 1.48 |
| Legacy transport, Zstandard inflation only | 1.13 to 1.51 |
| Legacy transport, block framing only | 2.05 to 2.20 |

These figures hold for two narrow workloads on one desktop PC. They compare
specific programs. They do not show that one language is faster than the other.
Neither side decodes packets or events, so no event speed is claimed.

## What was compared

| | Rust | Blood |
|---|---|---|
| Metadata, [contract](../contract.md) | `rofl-before.exe` `38845b7123a7cb66cec8b5bb476fcc86e737f0761d9327b35c5d56fab8c9a01f` | `rofl-bench.exe` `c54bb5dcb55f9ee447caca05d5c8f1bb3115248de7aa67895170dde6d7c9ea23` |
| Transport, [contract](../transport/contract.md) | `rofl-transport-before.exe` `a0f4d97dd8fb426850ff365ef1e1c63fe5e7ebb95ff38b65c188ccdeb5f3b075` | `transport-bench.exe` `40f108501de7721c8e67034596ed016dba04352846b96b4127fe2f622dbf4a58` |

The Rust executables are the ones timed in the original
[metadata](../README.md) and [transport](../transport/README.md) BEFORE runs.
They are comparators written for the contracts. The upstream `rofl-x` command
is not measured. The Blood executables were built from `blood/` at commit
`76508e2`. The shipping `rofl.exe` has its own entry point and was not timed.

The drivers, contracts, private manifests, inputs and output bytes are
unchanged from BEFORE. Metadata uses seven replays of build 16.24.846.9498.
Transport uses the 14 legacy replays that the pinned Rust reader can walk, in
10 builds from 15.15 to 16.18, and stream 1 only. The 16.21 and 16.24 builds
that only Blood can walk have no Rust result, so they are not in the timing.

## How it was run

Both Rust and Blood passed the untimed metadata gate first. The timed runs
then took place on 2026-12-30, 20:21:33 to 20:24:50 Toronto time, on the
[same machine](../README.md#test-machine) with the same Windows build and
Ultimate Performance plan. Other project work was paused.

The host was busier than an idle machine. CPU samples showed 11 to 30% load
before the metadata runs, 22 to 40% before the transport runs and 26 to 35%
afterwards. Rust was therefore timed again in the same window. The order was
fixed beforehand as Rust, Blood, Blood, Rust, which exposes slow drift. Each
run is one gate, three warmups and 20 samples per case, one child process at
a time. All 2,400 launches returned the expected bytes. No run or sample was
dropped or repeated.

Each table pools the 40 samples per side. p95 is nearest rank, CV is the
sample standard deviation over the mean, and MiB/s divides logical input by
the median. The last column gives the ratio for each neighbouring pair of runs.
A value above 1 means Blood was faster.

## Metadata

`single` and `batch` are process wall time, including process start and file
reads. `normalize` is a timer inside the process that covers only JSON parsing,
row building and serialization. Do not mix the two.

### Elapsed

| Case | Rust median ms | Blood median ms | Rust p95 | Blood p95 | Rust CV % | Blood CV % | Rust MiB/s | Blood MiB/s | Rust ÷ Blood | Runs 1÷2, 4÷3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single-1 | 9.072 | 8.085 | 9.617 | 9.733 | 6.1 | 9.8 | 10.59 | 11.88 | 1.12 | 1.14, 1.11 |
| single-2 | 9.186 | 8.046 | 10.070 | 9.612 | 7.1 | 13.4 | 10.45 | 11.93 | 1.14 | 1.17, 1.12 |
| single-3 | 9.147 | 7.938 | 10.168 | 9.610 | 15.9 | 8.4 | 10.49 | 12.09 | 1.15 | 1.16, 1.13 |
| single-4 | 9.100 | 8.155 | 10.209 | 9.255 | 6.2 | 8.1 | 10.54 | 11.76 | 1.12 | 1.16, 1.08 |
| single-5 | 9.161 | 8.070 | 10.182 | 9.087 | 9.8 | 7.8 | 10.45 | 11.86 | 1.14 | 1.16, 1.10 |
| single-6 | 9.139 | 8.099 | 10.076 | 9.208 | 6.5 | 8.2 | 10.49 | 11.84 | 1.13 | 1.14, 1.07 |
| single-7 | 9.150 | 7.999 | 10.293 | 9.084 | 6.7 | 8.0 | 10.46 | 11.97 | 1.14 | 1.16, 1.12 |
| batch | 15.758 | 11.211 | 17.809 | 12.919 | 6.7 | 9.3 | 42.59 | 59.87 | 1.41 | 1.44, 1.40 |
| normalize | 6.329 | 2.024 | 7.193 | 2.226 | 5.5 | 6.6 | 106.01 | 331.57 | 3.13 | 3.11, 3.15 |

Summed samples in run order: rust 1.758 s, blood 1.403 s, blood 1.421 s, rust 1.703 s.

### Peak working set

| Case | Rust median MiB | Blood median MiB | Rust max | Blood max | Blood − Rust |
|---|---:|---:|---:|---:|---:|
| single-1 | 5.18 | 5.07 | 5.19 | 5.08 | -0.11 |
| single-2 | 5.18 | 5.07 | 5.18 | 5.09 | -0.11 |
| single-3 | 5.18 | 5.07 | 5.19 | 5.08 | -0.11 |
| single-4 | 5.18 | 5.07 | 5.19 | 5.09 | -0.11 |
| single-5 | 5.18 | 5.07 | 5.18 | 5.09 | -0.10 |
| single-6 | 5.18 | 5.07 | 5.18 | 5.08 | -0.11 |
| single-7 | 5.18 | 5.07 | 5.18 | 5.10 | -0.11 |
| batch | 5.90 | 5.30 | 5.94 | 5.31 | -0.60 |
| normalize | 5.95 | 5.30 | 5.95 | 5.31 | -0.64 |

About 8 ms of every single-file run is the cost of starting a process and
reading a file, on either side. The 3.13 ratio applies to the 2 to 6 ms of
parsing in a seven-file batch, and shrinks to 1.41 for the full batch.

## Legacy transport

The whole-process figure includes start, file reads, record traversal, both
stages, output and exit. Inflation and framing are separate timers inside the
same process.

### Whole process

| Case | Rust median ms | Blood median ms | Rust p95 | Blood p95 | Rust CV % | Blood CV % | Rust MiB/s | Blood MiB/s | Rust ÷ Blood | Runs 1÷2, 4÷3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 66.478 | 46.078 | 72.174 | 50.989 | 6.4 | 6.6 | 167.17 | 241.19 | 1.44 | 1.34, 1.49 |
| single-02 | 52.948 | 38.733 | 59.457 | 44.306 | 7.2 | 6.2 | 178.13 | 243.51 | 1.37 | 1.27, 1.43 |
| single-03 | 78.690 | 56.001 | 86.118 | 63.690 | 90.6 | 5.2 | 168.70 | 237.05 | 1.41 | 1.33, 1.46 |
| single-04 | 94.498 | 72.863 | 103.127 | 80.983 | 6.2 | 4.6 | 198.81 | 257.85 | 1.30 | 1.24, 1.33 |
| single-05 | 66.891 | 52.107 | 94.002 | 55.509 | 54.8 | 3.6 | 194.48 | 249.66 | 1.28 | 1.23, 1.29 |
| single-06 | 82.203 | 65.011 | 98.073 | 68.706 | 72.8 | 3.2 | 201.29 | 254.52 | 1.26 | 1.21, 1.33 |
| single-07 | 70.920 | 51.946 | 92.519 | 56.073 | 33.7 | 9.5 | 190.42 | 259.97 | 1.37 | 1.31, 1.43 |
| single-08 | 78.715 | 57.666 | 86.879 | 64.623 | 6.4 | 4.5 | 189.03 | 258.03 | 1.37 | 1.30, 1.40 |
| single-09 | 83.065 | 56.025 | 96.460 | 61.571 | 8.0 | 4.1 | 174.80 | 259.16 | 1.48 | 1.42, 1.50 |
| single-10 | 81.309 | 59.424 | 88.706 | 65.372 | 6.9 | 4.8 | 177.05 | 242.26 | 1.37 | 1.30, 1.42 |
| single-11 | 70.819 | 57.481 | 78.426 | 65.378 | 68.6 | 235.8 | 239.08 | 294.56 | 1.23 | 1.21, 1.24 |
| single-12 | 75.838 | 62.093 | 81.242 | 67.643 | 3.6 | 4.4 | 232.96 | 284.53 | 1.22 | 1.20, 1.23 |
| single-13 | 83.228 | 67.303 | 88.584 | 72.265 | 31.7 | 3.8 | 241.06 | 298.10 | 1.24 | 1.21, 1.26 |
| single-14 | 37.701 | 32.294 | 43.935 | 36.139 | 7.5 | 7.2 | 206.35 | 240.90 | 1.17 | 1.15, 1.20 |
| batch-a | 464.870 | 343.131 | 523.436 | 503.024 | 7.8 | 67.9 | 205.80 | 278.81 | 1.35 | 1.27, 1.43 |
| batch-b | 464.434 | 357.322 | 517.085 | 373.585 | 5.3 | 4.9 | 228.74 | 297.31 | 1.30 | 1.27, 1.34 |

Summed samples in run order: rust 38.308 s, blood 31.087 s, blood 32.070 s, rust 42.336 s.

### GameChunk inflation

| Case | Rust median ms | Blood median ms | Rust p95 | Blood p95 | Rust CV % | Blood CV % | Rust MiB/s | Blood MiB/s | Rust ÷ Blood | Runs 1÷2, 4÷3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 37.383 | 25.947 | 42.178 | 29.194 | 8.1 | 5.8 | 249.05 | 358.81 | 1.44 | 1.30, 1.54 |
| single-02 | 28.363 | 20.313 | 31.979 | 22.407 | 7.7 | 4.6 | 279.32 | 390.01 | 1.40 | 1.28, 1.46 |
| single-03 | 47.752 | 33.652 | 52.974 | 37.182 | 7.6 | 4.1 | 234.79 | 333.17 | 1.42 | 1.32, 1.50 |
| single-04 | 55.712 | 45.222 | 62.826 | 49.841 | 6.8 | 4.4 | 281.85 | 347.23 | 1.23 | 1.17, 1.29 |
| single-05 | 37.871 | 30.748 | 43.458 | 32.165 | 7.0 | 3.0 | 286.57 | 352.96 | 1.23 | 1.18, 1.23 |
| single-06 | 47.507 | 39.906 | 53.135 | 41.779 | 6.9 | 2.4 | 289.39 | 344.52 | 1.19 | 1.14, 1.24 |
| single-07 | 39.093 | 29.291 | 45.296 | 30.953 | 9.4 | 3.1 | 288.10 | 384.51 | 1.33 | 1.27, 1.41 |
| single-08 | 45.582 | 33.338 | 51.786 | 35.475 | 7.9 | 2.9 | 273.87 | 374.45 | 1.37 | 1.29, 1.44 |
| single-09 | 47.537 | 31.387 | 55.057 | 33.847 | 8.8 | 3.8 | 243.52 | 368.83 | 1.51 | 1.43, 1.58 |
| single-10 | 50.662 | 37.013 | 56.316 | 39.520 | 7.3 | 3.8 | 258.34 | 353.60 | 1.37 | 1.28, 1.45 |
| single-11 | 37.589 | 33.326 | 42.827 | 34.955 | 6.3 | 3.5 | 371.76 | 419.32 | 1.13 | 1.11, 1.14 |
| single-12 | 41.315 | 36.651 | 43.965 | 38.983 | 3.1 | 3.6 | 357.66 | 403.18 | 1.13 | 1.12, 1.13 |
| single-13 | 45.963 | 40.780 | 50.203 | 43.285 | 3.7 | 2.4 | 360.77 | 406.62 | 1.13 | 1.11, 1.16 |
| single-14 | 18.868 | 16.767 | 23.366 | 18.015 | 7.4 | 4.1 | 368.10 | 414.21 | 1.13 | 1.12, 1.16 |
| batch-a | 297.988 | 233.500 | 352.350 | 250.002 | 9.4 | 3.7 | 268.50 | 342.66 | 1.28 | 1.19, 1.35 |
| batch-b | 292.398 | 242.787 | 329.106 | 251.158 | 5.8 | 2.1 | 305.84 | 368.33 | 1.20 | 1.17, 1.25 |

Summed samples in run order: rust 22.715 s, blood 18.718 s, blood 18.760 s, rust 24.752 s.

### GameChunk block framing

| Case | Rust median ms | Blood median ms | Rust p95 | Blood p95 | Rust CV % | Blood CV % | Rust MiB/s | Blood MiB/s | Rust ÷ Blood | Runs 1÷2, 4÷3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| single-01 | 14.269 | 6.483 | 15.073 | 6.844 | 3.0 | 3.7 | 2969.10 | 6535.25 | 2.20 | 2.16, 2.21 |
| single-02 | 11.599 | 5.393 | 12.132 | 5.737 | 2.8 | 2.9 | 3038.90 | 6535.45 | 2.15 | 2.14, 2.15 |
| single-03 | 14.966 | 6.983 | 15.849 | 7.432 | 3.5 | 2.6 | 3140.44 | 6731.05 | 2.14 | 2.15, 2.14 |
| single-04 | 19.884 | 9.513 | 21.101 | 10.128 | 3.1 | 2.8 | 3011.61 | 6294.48 | 2.09 | 2.08, 2.09 |
| single-05 | 12.888 | 6.217 | 14.470 | 6.510 | 4.9 | 2.3 | 3151.93 | 6533.47 | 2.07 | 2.09, 2.08 |
| single-06 | 17.561 | 8.358 | 18.704 | 8.669 | 3.3 | 1.8 | 3051.64 | 6412.23 | 2.10 | 2.11, 2.09 |
| single-07 | 15.669 | 7.396 | 17.056 | 7.633 | 3.7 | 1.6 | 3018.16 | 6394.10 | 2.12 | 2.12, 2.14 |
| single-08 | 16.664 | 7.893 | 17.464 | 8.124 | 3.3 | 2.4 | 3126.29 | 6600.00 | 2.11 | 2.15, 2.10 |
| single-09 | 18.025 | 8.302 | 19.325 | 8.587 | 3.9 | 2.2 | 2856.62 | 6202.03 | 2.17 | 2.19, 2.17 |
| single-10 | 14.555 | 6.910 | 15.969 | 7.229 | 4.2 | 2.5 | 3166.80 | 6670.68 | 2.11 | 2.11, 2.14 |
| single-11 | 16.945 | 8.140 | 18.151 | 8.456 | 4.3 | 2.0 | 2132.54 | 4439.40 | 2.08 | 2.09, 2.07 |
| single-12 | 17.748 | 8.422 | 19.256 | 8.713 | 3.8 | 1.8 | 2029.70 | 4277.10 | 2.11 | 2.14, 2.08 |
| single-13 | 18.689 | 8.830 | 19.931 | 9.110 | 3.3 | 1.3 | 2129.07 | 4506.20 | 2.12 | 2.11, 2.12 |
| single-14 | 6.716 | 3.283 | 7.636 | 3.492 | 5.7 | 3.1 | 2192.92 | 4485.25 | 2.05 | 2.05, 2.04 |
| batch-a | 106.534 | 51.039 | 113.288 | 53.700 | 2.9 | 2.7 | 3060.05 | 6387.18 | 2.09 | 2.06, 2.12 |
| batch-b | 109.458 | 52.489 | 115.702 | 53.751 | 2.9 | 1.4 | 2524.76 | 5264.95 | 2.09 | 2.10, 2.07 |

Summed samples in run order: rust 8.722 s, blood 4.127 s, blood 4.135 s, rust 8.729 s.

### Peak working set

| Case | Rust median MiB | Blood median MiB | Rust max | Blood max | Blood − Rust |
|---|---:|---:|---:|---:|---:|
| single-01 | 19.85 | 17.97 | 19.85 | 17.99 | -1.88 |
| single-02 | 18.08 | 16.60 | 18.09 | 16.62 | -1.48 |
| single-03 | 22.68 | 19.84 | 22.68 | 19.86 | -2.84 |
| single-04 | 27.53 | 25.78 | 27.53 | 25.80 | -1.75 |
| single-05 | 21.76 | 19.40 | 21.76 | 19.41 | -2.36 |
| single-06 | 25.80 | 22.58 | 25.81 | 22.59 | -3.23 |
| single-07 | 22.69 | 20.28 | 22.70 | 20.29 | -2.41 |
| single-08 | 23.70 | 22.14 | 23.71 | 22.14 | -1.56 |
| single-09 | 23.38 | 21.43 | 23.39 | 21.44 | -1.95 |
| single-10 | 23.61 | 21.35 | 23.62 | 21.82 | -2.25 |
| single-11 | 23.48 | 22.70 | 23.48 | 22.70 | -0.78 |
| single-12 | 24.12 | 22.79 | 24.12 | 22.80 | -1.33 |
| single-13 | 26.43 | 25.22 | 26.44 | 25.23 | -1.21 |
| single-14 | 14.73 | 13.48 | 14.73 | 13.50 | -1.25 |
| batch-a | 28.49 | 25.22 | 28.50 | 25.70 | -3.27 |
| batch-b | 26.61 | 26.02 | 26.61 | 26.04 | -0.59 |

**Inflation does not compare languages.** Both sides link the same Zstandard
1.5.7 static library, `zstd.lib` SHA-256
`a5946fcec49fd27591e1bec7d5ac5b23b47cf25f8fe0de553774da88145ed736`. Blood calls
`ZSTD_decompress` once per record into a buffer of the known size. Rust goes
through the streaming decoder in the unchanged upstream `decompress_chunk`. The
contract allows both. The ratio reflects that choice of call and its buffers. A
Rust reader using the one-shot call was not measured.

**Framing is each program's own code.** Both sides decode time, packet and
parameter for all blocks. The Blood benchmark uses those results after the
timer stops so that the optimizer cannot remove the work.

## Regressions and outliers

* No case had a slower Blood median, even when its slower run is set against
  the faster Rust run. The closest was metadata `single-6` at 1.07. The
  closest whole transport process was `single-14` at 1.15.
* Blood's p95 was worse for metadata `single-1`, 9.733 ms against 9.617 ms.
  Its CV was higher for metadata `single-1`, `single-2`, `single-4`,
  `single-6`, `single-7`, `batch` and `normalize`, and for the whole transport
  process in `single-01`, `single-11`, `single-12` and `batch-a`.
* The slowest transport launch was Blood's, a `batch-a` sample of 2,030 ms
  against a median of 343 ms. A Blood `single-11` sample took 1,445 ms. Rust's
  slowest were 599 and 514 ms. In all four the two stage timers stayed near
  normal, so the delay was in launch, file access or scheduling. The
  cause was not traced. These and smaller stalls on both sides explain the CV
  values above 30%.
* Because of those stalls, compare medians rather than the summed times.
* The first launches of the second Blood metadata run took 324 ms for nine
  cases, against 92 to 109 ms in the other three runs. Gate launches are in the
  raw files and not in the tables.

## Against the original BEFORE

The original Rust observations are unchanged and stay the BEFORE record. The
Rust medians, in ms, moved between sessions as follows.

| Case | Original | Run 1 | Run 4 |
|---|---:|---:|---:|
| Metadata single-1 | 9.06 | 9.21 | 8.92 |
| Metadata batch | 15.74 | 15.92 | 15.75 |
| Metadata normalize | 6.49 | 6.32 | 6.34 |
| Transport batch-a, process | 502.69 | 436.83 | 488.98 |
| Transport batch-a, inflation | 335.65 | 279.04 | 313.31 |
| Transport batch-a, framing | 110.39 | 105.48 | 108.00 |
| Transport batch-b, process | 520.63 | 453.90 | 482.67 |

Metadata barely moved. The transport batches ran 3 to 13% faster than in the
original session, and run 4 was slower than run 1. Dividing the original Rust transport
figures by the new Blood ones would overstate the difference, so this page uses
only the Rust runs from the same window.

## Limits

* One PC, one session, warm file cache, normal desktop software running, no
  CPU affinity. Differences of a few percent mean nothing here.
* Memory is the peak working set of the whole process, including shared pages.
* The counts check framing. They cannot show whether decoded payloads, times or
  IDs are right, and both sides share libzstd, so a decoder fault would not show.
* Transport timing covers stream 1 of the supported legacy builds. The timing
  entries lack the wider checks of the shipping `transport` command.

## Raw data and reproduction

Each file holds every gate, warmup and sample launch with anonymous case names.
Wall time is in `wallNs`, the metadata timer in `elapsedNs`, and the transport
timers in `inflateNs` and `frameNs`.

| File | SHA-256 |
|---|---|
| [metadata-1-rust.jsonl](metadata-1-rust.jsonl) | `2e389b2a864589c9da27628589dca82bccdc3910c8f91a95818d5692d250966b` |
| [metadata-2-blood.jsonl](metadata-2-blood.jsonl) | `b1f33bd06240b294835cf157cb8119091e360f47cd053785f0cbc6a927f7518e` |
| [metadata-3-blood.jsonl](metadata-3-blood.jsonl) | `7dbe4b54203d452ff55cdf19b9038f6ee9bb8a948cf65442302118c478488136` |
| [metadata-4-rust.jsonl](metadata-4-rust.jsonl) | `58ac79636b1b497c723f7ff571d9994364f6098ece24bd1fbb282dd73c4ac6ac` |
| [transport-1-rust.jsonl](transport-1-rust.jsonl) | `8c7597dd90344989500f28b3447369401994d6f1af2323c7253079c2fd6fb098` |
| [transport-2-blood.jsonl](transport-2-blood.jsonl) | `343e8122e873a5c44187571843ebb3a1566ecc2a1255c4349648c6d8605a4309` |
| [transport-3-blood.jsonl](transport-3-blood.jsonl) | `7b4f5f47e26fce5e1fda5bc10523620674641104472d7d2eb158e0e10ce3f454` |
| [transport-4-rust.jsonl](transport-4-rust.jsonl) | `af7bb83b32212a1e589e360959ee7e7e000b4307fd910e52aa37d32effe0f736` |

Prepare the inputs, manifests and Rust executables as in the
[metadata](../setup.md) and [transport](../transport/setup.md) setup, and the
Blood executables as in [usage](../../BLOOD-USAGE.md#verify). `$corpus`,
`$legacy` and `$manifest` are private paths. Use a new `$results` directory.

```powershell
$env:RAYON_NUM_THREADS = '1'
$n = 0
foreach ($side in 'rust','blood','blood','rust') {
    $n++
    $exe = $side -eq 'rust' ? $rustMetadata : $bloodMetadata
    python -B scripts/bench/run.py $exe $corpus "$results\metadata-$n-$side.jsonl"
}
$n = 0
foreach ($side in 'rust','blood','blood','rust') {
    $n++
    $exe = $side -eq 'rust' ? $rustTransport : $bloodTransport
    python -B scripts/bench-transport/run.py $exe $legacy $manifest "$results\transport-$n-$side.jsonl"
}
```

The tables can be recomputed from the public files. Transport MiB/s also needs
the private manifest as a third argument and prints `private` without it.

```powershell
python -B scripts/bench/compare.py metadata docs/benchmarks/after
python -B scripts/bench/compare.py transport docs/benchmarks/after
```
