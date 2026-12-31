# Native Blood replay reader for Windows x64

The executable reads local ROFL2 scoreboard metadata offline. It uses Blood
and Windows file APIs directly. It never launches Rust, Python, a client or
a game. See the [MIT license](../LICENSE) and [credits](../CREDITS.md),
including Mowokuma's original parser work.

## Build

Use PowerShell 7 and the [native prerequisites](BLOOD-PLAN.md) in a fresh
shell. Start at the repository root. Pick a separate output directory and
Blood database per worktree. The example assumes the toolchain is installed
under the root configured by the environment script.

```powershell
. .\scripts\native-env.ps1 -Blood
$out = Join-Path $Root 'scratch\mvp'
New-Item -ItemType Directory -Force $out | Out-Null
$env:BLOOD_DB = Join-Path $out 'store'
$env:BLOOD_OFFLINE = '1'
Push-Location blood
blood check
blood lint
blood test
blood build --release -o "$out\rofl.exe"
Pop-Location
```

## Read a replay

Use a local directory containing copies. Replace the synthetic names below.
Keep arguments, outputs and generated filenames private. The selector is
visible to processes that can inspect the command line. Output omits player
identities, raw filenames and raw metadata but includes match tokens and
scoreboard values.

```powershell
$exe = "$out\rofl.exe"
$dir = '.\Replay copies'
$file = Join-Path $dir 'QA-1.rofl'
$player = 'Example#TEST'
& $exe inspect $file
& $exe summary $file --player $player
& $exe batch $dir --player $player --format json
& $exe batch $dir --player $player --format csv
```

* `inspect` reports schema version, container format, version, duration in
  milliseconds, player count and support states. Only the tested build
  16.24.846.9498 gets `scoreboardVerified`. Other valid versions report
  `unverified`. The opaque signature is reserved but never authenticated.
  All commands report transport as `notChecked` and events as `unsupported`
  where those fields appear.
* `summary` requires exactly one case-sensitive name and tag match and a
  unique uppercase ASCII platform and numeric match token in the basename
  (for example `QA-1`). Inspection also works without a token. Team position
  comes from the scoreboard. CS combines lane and neutral minions.
* `batch` sorts by filename in ordinal order. JSON contains rows and totals
  for games, wins, losses, kills, deaths and assists. The [v1 contract](benchmarks/contract.md)
  specifies the row fields and order. CSV expands items to `item0` through
  `item6` and flattens objective keys in contract order. Missing objective
  counters are null in JSON and empty in CSV. Zero stays zero. Import CSV as
  text if the replay is untrusted. A spreadsheet may evaluate formula-like
  text even when quoted.

The reader opens each file once and reads only the 15-byte prefix, version,
four-byte trailer and footer. The limits are 256 MiB per file, 4 MiB per
footer, 64 players and JSON depth 128. Directory commands examine up to
1,024 entries without recursion and accept 1–64 regular files with a
case-insensitive `.rofl` extension. Replay links, hard links and reparse
entries fail the command. Use local drive paths without wildcards or
alternate streams. Batch retains the bounded footers before parsing.

Success writes UTF-8 with a final LF and exits 0. Input failures return 1
with a sanitized error kind and stage on stderr and no partial rows. A
`byte` offset is absolute. A `decodedByte` index is relative to the
decoded stats string.

## Rename copies

```powershell
& $exe rename $dir --player $player --dry-run
# Review the plan before running the next command.
& $exe rename $dir --player $player --apply
```

Exactly one flag is required. Each invocation computes a fresh plan and
emits JSON with the apply flag and an ordered list of changed match tokens
and destinations. An example destination is `QA-1_Hero_Loss_4k5d6a.rofl`.
A champion outside 1–40 ASCII letters or digits becomes `Champion`.
An exact existing name is a no-op. Targets must fit 255 characters and
their full paths must be shorter than 260 UTF-16 units.

Use a case-insensitive local Windows directory below a drive root. Rename
holds directory handles, rejects junctions along the path, and requires
Windows to confirm the directory's case policy. It checks the complete
set for case-insensitive collisions before changing anything. Apply also
requires deletion access and holds the validated source handles to deny
concurrent changes. Each move uses Windows FileRenameInfo with replacement
disabled. A new destination created after enumeration is never overwritten.

**A group of moves can partially succeed.** On a move failure the diagnostic
includes `apply-completed-N` and the Win32 error number. Earlier moves stand.
Review the directory, resolve conflicts and repeat the dry run. If writing
stdout fails after apply, also recheck the directory before retrying.

## Verify

The process tests need Windows CPython 3.11+ and use disposable synthetic
files. The optional private check expects the original seven-file directory
with its frozen manifest and an independent oracle. Assign their paths to
`$corpus` and `$oracle` locally. The benchmark entry alone accepts
`normalize`. It measures parsing through batch serialization and writes
nanoseconds to stderr before writing the LF-terminated JSON to stdout.

```powershell
python -B -X utf8 scripts/test-blood "$out\rofl.exe" -v
python -B -X utf8 scripts/test-blood "$out\rofl.exe" --private $corpus $oracle
Push-Location blood
blood build replay.bench.main --release -o "$out\rofl-bench.exe"
Pop-Location
python -B scripts/bench/run.py "$out\rofl-bench.exe" $corpus
```

Windows x64 verification used Blood 0.0.28 (#905363dd, store #b6a0044a).
Check and both release builds passed. Lint reported zero findings and
all three Blood tests executed and passed. All 17 release process tests
passed, including 960 truncations, invalid Unicode and JSON, path and
directory limits, locked files, hard links, junctions, four competing
apply processes and a late collision after 15 moves.

The original seven hashes and independent oracle matched. All seven
summaries and the batch matched the frozen JSON bytes, and all seven CSV
rows matched field by field. Totals were 7 games, 1 win, 6 losses, 35
kills, 41 deaths and 37 assists. The separate driver passed one gate of
nine byte comparisons, including normalization. These are correctness
results only.
