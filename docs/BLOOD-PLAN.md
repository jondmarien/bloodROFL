# Windows implementation and verification plan

Use [the design](BLOOD-DESIGN.md) as the contract. Keep the original Rust tree,
lockfile, MIT notice and Mowokuma attribution intact. Only local commits.
No public upload, PR, issue, personal data, secrets or screenshots.

## Native prerequisites

PowerShell 7, Windows x64, Visual Studio 2019 Build Tools 14.29.30133,
SDK 10.0.22621.0, rustc and Cargo 1.100.0 MSVC. On this host the first link
could not find legacy_stdio_definitions, msvcrt or vcruntime. Supplying the
installed x64 LIB paths fixed it. No OS changes or WSL needed.

Use a new PowerShell process for Blood builds. From the repository:

```powershell
. .\scripts\native-env.ps1
Set-Location "$Root\downloads"
# Fetch the pinned Windows ZIP, SHA256SUMS.txt and tagged source from the links below.
# Expand the tagged source as blood-0.0.28. Inspect tools/install/install.ps1.
Get-FileHash blood-0.0.28-windows-x86_64.zip
pwsh -NoProfile -File blood-0.0.28\tools\install\install.ps1 -ArchivePath blood-0.0.28-windows-x86_64.zip -ChecksumsPath SHA256SUMS.txt -InstallRoot "$Root\blood-0.0.28" -NoPathUpdate
```

* [Windows guide](https://github.com/anomalyco/blood/blob/dev/docs/windows-bootstrap.md),
  [release](https://github.com/anomalyco/blood/releases/tag/v0.0.28),
  [source](https://github.com/anomalyco/blood/archive/refs/tags/v0.0.28.zip).
  ZIP SHA-256 `096ab95093b94792736121437f43f5eed7a240d14030196c126db79dd1f6aa0b`.
  Installed compiler 0.0.28 #905363dd, store #b6a0044a.
* Extract [LLVM 22.1.8](https://github.com/llvm/llvm-project/releases/tag/llvmorg-22.1.8)
  clang+llvm-22.1.8-x86_64-pc-windows-msvc.tar.xz directly under the same root.
  Check SHA-256 `d96c2cc1736f4eb7fa43cb9bbdf56d93551a9ae0a9aadb9c99c3c3b2b712a234`
  before extraction.
* Run `. .\scripts\native-env.ps1 -Blood` in a dedicated shell. This also
  redirects HOME, USERPROFILE, APPDATA and LOCALAPPDATA for the compiler.
  From a fresh directory under scratch use `blood new hello`, enter hello,
  run `blood test`, `blood build hello.main -o hello.exe` and `.\hello.exe`.
  One native test and the greeting passed on this host.

Keep project builds, data and working files for each command and worker under
`E:\ROFL-X-Blood-work` or a verified dedicated F: root. The native agent launcher inherited C: temp paths even with Orca project
variables configured. The user subsequently permitted C: for temporary
work. Orca and agent startup, logs and hooks may use C:. Worker shells
redirect temporary paths before running tools. The checkout on J: holds
durable project files only. Redirect TEMP,
TMP, TMPDIR, Cargo home/target, compiler caches, logs, archives, tools, raw
benchmarks, private manifests and worktrees before use. Verify physical
locations and writable probes. Verify effective paths inside each worker shell.
Reject redirected build or worktree paths. No system settings, elevated installs, reboot or
WSL distribution changes. Document any native blocker first. WSL would
require both disk and scratch on E: or F:, no /tmp, both baselines rerun
together and separate reporting. Windows remains the release target.

## Work packages and gates

1. Freeze discovery, design and native smoke evidence. Review the source map,
   privacy boundary and checked-read contract before the first parser change.
2. In parallel, Opus 5.6 xHigh owns docs/research and scripts/research.
   Reproduce all seven boundaries, payload and framing failures independently.
   Publish only redacted aggregate evidence, synthetic tests and adapter design.
   No production changes. Astra High owns the remaining work.
3. BEFORE depends on step 1. Pin Git and lock SHA, record hardware, power,
   drives, flags and versions. Run unchanged offline Rust with timeouts.
   Verify each expected result before timing a separate metadata harness.
   Capture single, seven-file and JSON normalization. Only measure transport
   or events with fully passing oracles. Save raw observations and commands.
   Review evidence and reject partial or skipped runs before unlocking step 4.
4. In blood/ start with failing synthetic goldens and truncation sweeps.
   Implement header, footer and nested JSON, then player selection. Add CLI
   process tests for deterministic JSON/CSV, Unicode and spaces, permissions,
   missing flags, rename collisions and byte identity before enabling apply.
   Differential-test all private fixtures including totals 7/1/6 and 35/41/37.
5. After steps 2 and 4, test legacy blocks, malformed lengths and compressed
   data, verify against older real fixtures, then independently validate any
   16.24 adapter. Block unsupported semantics. Test cursor progress, quotas
   and malformed inputs. Never infer events from the scoreboard.
6. Independent Astra review of range arithmetic, malformed input, data leaks,
   rename races and benchmark equivalence. Fix findings, rerun all tests,
   `blood check`, `blood lint`, `blood test` and `blood build --release` to E:.
7. AFTER uses the same release harness, one thread, identical bytes, schema,
   filesystem and machine. Validate before each timing series. Separate first
   launch from warm runs. Do not claim a cold cache. Warm up and collect at
   least ten samples, median, nearest-rank p95, variability, MiB/s, peak
   working set and total elapsed. Preserve original BEFORE if rerunning.
   Report speedup as Rust/Blood and memory delta, including regressions.
   Update usage, compatibility and reproducibility, audit staged files.
