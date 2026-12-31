# Reproducing the Windows BEFORE run

Use a native Windows x64 shell with the offline dependency cache populated
and the same seven read-only private copies on the benchmark volume.
Use the process-local environment from [native-env.ps1](../../scripts/native-env.ps1)
or the dispatch wrapper that sources it. Before each shell session verify
the worktree and effective temporary directory. Keep the private directory,
oracle, logs and all build outputs outside Git. The commands below start
at the repository root. Supply the private inputs as PowerShell variables
`$Fixtures` and `$Oracle`. Use an empty external `$Results` directory for a
new run. Do not overwrite the original results.

## Source and tools

```powershell
. .\scripts\native-env.ps1
$env:CARGO_NET_OFFLINE='true'
$env:RAYON_NUM_THREADS='1'
$env:RUST_TEST_THREADS='1'
Remove-Item Env:ROFL_X_SAMPLES_DIR -ErrorAction SilentlyContinue
$pin='88954be66da506f188fbd134944fdfd8334ad846'
git rev-parse origin/main
git rev-parse HEAD:src HEAD:tests
git diff --exit-code $pin -- src tests Cargo.toml Cargo.lock LICENSE CREDITS.md
Get-FileHash Cargo.lock,scripts/bench/Cargo.lock
rustc -Vv
cargo -V
python -V
git --version
cargo tree --offline --locked --no-default-features --depth 1
powercfg /getactivescheme
Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed
Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,OSArchitecture,TotalVisibleMemorySize
Get-CimInstance Win32_PhysicalMemory | Select-Object Capacity,ConfiguredClockSpeed
Get-CimInstance Win32_BaseBoard | Select-Object Product
Get-CimInstance Win32_BIOS | Select-Object SMBIOSBIOSVersion
Get-CimInstance Win32_VideoController | Select-Object Name
Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_Partition -Filter "DriveLetter='E'" | Select-Object DiskNumber
Get-CimInstance -Namespace root/Microsoft/Windows/Storage -ClassName MSFT_PhysicalDisk | Select-Object DeviceId,FriendlyName,MediaType,BusType,Size
Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='E:'" | Select-Object FileSystem,Size,FreeSpace
```

Compare the pin and hashes with the [report](README.md) before proceeding.
The CLI already existed at intake. Its supplied build command is below.
Keep test diagnostics private. Check each exit code separately. The first
test command is expected to fail at compile time on the pinned revision.

```powershell
cargo build --locked --release --no-default-features
cargo test --locked --release --no-default-features *> "$Results/full.log"
cargo test --locked --release --no-default-features --lib --bins --test transport_smoke *> "$Results/subset.log"
cargo test --locked --release --no-default-features --doc *> "$Results/doc.log"
$release="$env:CARGO_TARGET_DIR\release"
$smoke = @(Get-ChildItem $release -Recurse -Filter "transport_smoke-*.exe")
if ($smoke.Count -ne 1) {throw 'Check smoke targets'}
python scripts/bench/probe.py "$release\rofl-x.exe" $smoke[0].FullName $Fixtures "$Results/probes.json"
```

The probe launches `inspect --replay FILE` and `summary --replay FILE`
separately for each sorted file, then runs the compiled smoke executable
with `--exact walks_every_replay_cleanly` and ROFL_X_SAMPLES_DIR set.
Each direct child has a three-second timeout and both streams go to NUL.
No Cargo or build step is in this timeout. Only process status is recorded.

## Goldens and comparator

The independent oracle is a private UTF-8 JSON object. Its player field
holds the exact selector, games maps filename stems to five-element
arrays (champion, Win or Loss, kills, deaths, assists), and totals uses
the [v1 keys](contract.md). Preparation accepts only these seven
16.24.846.9498 copies, validates aggregate values and writes
`before.private.json` exclusively inside the fixture directory. On reuse
keep the frozen manifest and skip preparation. Never stage the manifest.

```powershell
python scripts/bench/prepare.py $Fixtures $Oracle
cargo build --locked --offline --release --manifest-path scripts/bench/Cargo.toml
cargo fmt --manifest-path scripts/bench/Cargo.toml -- --check
cargo clippy --locked --offline --release --manifest-path scripts/bench/Cargo.toml --no-deps -- -D warnings
$env:ROFL_X_SAMPLES_DIR=$Fixtures
cargo test --offline --locked --release --manifest-path scripts/bench/Cargo.toml --test upstream -- --ignored *> "$Results/upstream.log"
Remove-Item Env:ROFL_X_SAMPLES_DIR
$exe="$release\rofl-before.exe"
Get-FileHash "$release\rofl-x.exe",$exe
python scripts/bench/run.py $exe $Fixtures
```

The independent crate has defaults disabled on its path dependency.
Its lock was seeded from a copy of the upstream lock, then resolved with
`cargo build --manifest-path scripts/bench/Cargo.toml --release --offline`.
All retained registry entries match the original including checksums.
Only use the checked-in locked version for reruns.

## Timing and audit

After verification and coordination with other local workloads, run once.
Every launch must pass. The output file is created exclusively after the
final rehash. No raw stdout or stderr is persisted by the timing driver.
For AFTER substitute the equivalent native executable with the same
[contract](contract.md), use another output file and retain both runs.

```powershell
python scripts/bench/run.py $exe $Fixtures "$Results/observations.jsonl"
python scripts/bench/report.py "$Results/observations.jsonl"
git diff --exit-code $pin -- src tests Cargo.toml Cargo.lock LICENSE CREDITS.md
```

CPython on Windows retains the child handle after wait. The driver uses
that handle for GetProcessMemoryInfo before releasing the child. It checks
that the frozen expected stdout is below 4 KiB and waits before draining
the anonymous pipes. This keeps reader threads out of the wall timer.
This is specific to these small successful outputs. Larger or unexpected
output can block on a pipe and trigger the five-second child timeout.
Do not generalize the driver to other corpora without revisiting that limit.
The full selector is briefly visible to local process observers. Keep the
machine, oracle, private folder and command environment trusted.
