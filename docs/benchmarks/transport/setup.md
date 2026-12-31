# Reproduce legacy transport BEFORE

Use a native x64 Windows PowerShell session, the cached pinned dependencies
and a dedicated external results directory on the same SSD. Dot-source
the local worker environment before project work on this host. For an
equivalent standalone session use [native-env.ps1](../../../scripts/native-env.ps1)
and the host setup from the [metadata baseline](../setup.md). Verify the
effective temp and worktree drive before proceeding. No client, archives,
network calls or profile changes are needed.

Set these private variables outside Git.

* `$Legacy` holds the unmodified 22-file corpus.
* `$Reference` points to the independently supplied private per-file checks.
  The JSON array has SHA-256, size, numeric format, version, status and, on
  passes, chunks and game_blocks. See [gate.py](../../../scripts/bench-transport/gate.py)
  for exact keys. Reference status is checked after independent parsing.
* `$Private` is a dedicated private scratch directory outside the corpus and
  repository. Keep the generated manifest, private test logs and raw
  process streams out of Git. Only the gate creates a transient isolated
  copy for the directory-only stock smoke test. It removes that copy after
  each invocation. The measured harness always reads the originals.
* `$Results` is an empty external directory. Preserve existing observations
  and the private manifest. Reuse the original manifest for comparison.

## Source and release build

```powershell
. .\scripts\native-env.ps1
$env:CARGO_NET_OFFLINE='true'
$env:RAYON_NUM_THREADS='1'
$env:RUST_TEST_THREADS='1'
$pin='88954be66da506f188fbd134944fdfd8334ad846'
git rev-parse origin/main
git diff --exit-code $pin -- src tests Cargo.toml Cargo.lock LICENSE CREDITS.md
$bench='scripts/bench-transport'
Get-FileHash Cargo.lock,"$bench/Cargo.lock"
rustc -Vv
cargo -V
python -V
powercfg /getactivescheme
$release="$env:CARGO_TARGET_DIR\release"
cargo test --locked --release --no-default-features --test transport_smoke --no-run
$smoke=@(Get-ChildItem $release -Recurse -Filter 'transport_smoke-*.exe')
if ($smoke.Count -ne 1) {throw 'Check smoke binary'}
cargo build --locked --offline --release --manifest-path "$bench/Cargo.toml"
cargo fmt --manifest-path "$bench/Cargo.toml" -- --check
cargo clippy --locked --offline --release --manifest-path "$bench/Cargo.toml" --no-deps -- -D warnings
$exe="$release\rofl-transport-before.exe"
Get-FileHash $exe,$smoke[0].FullName
```

The recorded run reused the existing smoke binary from the release
subset test build in [metadata setup](../setup.md). The no-run command
above builds that one target when absent. The separate comparator lock
was seeded from a copy of the unchanged root lock, resolved once with
`cargo build --release --offline --manifest-path scripts/bench-transport/Cargo.toml`
and rechecked with the locked command above. All retained registry entries
and checksums match the root lock. Compare the pinned tree and hashes
before continuing. Stop on any error.

## Correctness, timing and regeneration

```powershell
$manifest="$Private\transport.private.json"
python "$bench/gate.py" $Legacy $Reference $smoke[0].FullName $exe $manifest
# After gate review and an agreed quiet window
python "$bench/run.py" $exe $Legacy $manifest "$Results/observations.jsonl"
python "$bench/report.py" "$Results/observations.jsonl" $manifest
git diff --exit-code $pin -- src tests Cargo.toml Cargo.lock LICENSE CREDITS.md
```

Gate and driver create outputs exclusively. Run the gate once for the
recorded corpus. Use a separate private directory for a fresh audit.
The gate's Python 3.14 standard library Zstandard decoder and independent
length walker check each accepted GameChunk. The original smoke test
runs once per ROFL2 input with a 15-second deadline and no public logs.
Format 0 is classified by header only. Each comparator launch has a
15-second limit. A timeout, mismatch or nonzero exit on a passing case
aborts the run.

The driver rechecks all input hashes before and after timing. For AFTER
substitute the equivalent native benchmark executable in the driver,
keep the same manifest, order and Windows settings, and choose a fresh
output. The CPython driver uses the Windows child handle retained after
wait to query GetProcessMemoryInfo. It drains the pipes after timing,
with a 4 KiB output guard. The largest expected stdout is 1,292 bytes.
Unexpected verbose output could fill a pipe and trigger the timeout.

Run `python scripts/bench-transport/report.py docs/benchmarks/transport/observations.jsonl`
to recompute all public timings and memory without private data. Supply
the frozen private manifest as the second argument to reproduce throughput
from exact byte denominators. Per-file sizes, hashes, build associations,
count vectors and paths stay in the private manifest.
