# Native Blood replay reader for Windows x64

The executable reads local ROFL2 scoreboard metadata offline and can check
the transport layer of thirteen exact builds. It uses Blood, Windows file
APIs and a statically linked Zstandard 1.5.7. It never launches Rust, Python, a client or
a game. See the [MIT license](../LICENSE) and [credits](../CREDITS.md),
including Mowokuma's original parser work. Anyone who passes on an executable
must include the [third-party notices](../THIRD-PARTY-NOTICES.md).

## Build

Use PowerShell 7 and the [native prerequisites](BLOOD-PLAN.md) in a fresh
shell. Start at the repository root. Pick a separate output directory and
Blood database per worktree. The example assumes the toolchain is installed
under the root configured by the environment script.

Linking needs `zstd.lib`, the static library that the pinned zstd-sys crate
builds for the [transport comparator](benchmarks/transport/setup.md). Build
that comparator first. Any static x64 build of Zstandard 1.5.7 also works.
Other versions are refused at run time. The hash depends on the C compiler.
The recorded build used SHA-256
`a5946fcec49fd27591e1bec7d5ac5b23b47cf25f8fe0de553774da88145ed736`.

The executable needs `VCRUNTIME140.dll`, part of the Microsoft Visual C++
2015–2022 x64 runtime, and otherwise only DLLs that ship with Windows 10 and
later. It never loads a Zstandard DLL, and a process test checks its imports.

```powershell
. .\scripts\native-env.ps1 -Blood
$out = Join-Path $Root 'scratch\mvp'
New-Item -ItemType Directory -Force $out | Out-Null
$env:BLOOD_DB = Join-Path $out 'store'
$env:BLOOD_OFFLINE = '1'
$zstd = @(Get-ChildItem "$env:CARGO_TARGET_DIR\release\build" -Recurse -Filter zstd.lib)
if ($zstd.Count -ne 1) { throw 'Choose one zstd.lib' }
Get-FileHash $zstd[0]
$env:LIB = "$($zstd[0].DirectoryName);$env:LIB"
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
  Scoreboard commands report transport as `notChecked` and
  events as `unsupported`.
* `summary` requires exactly one case-sensitive name and tag match and a
  unique match token in the basename (for example `QA-1`). A token is a
  platform of uppercase ASCII letters and digits that starts with a letter, a
  hyphen and a number. It must not touch other letters or digits, or continue
  a hyphenated number, so `2026-12-30` and `30-DEC-2026` are not tokens and
  `2026-12-30-QA-1` is refused. Other uppercase words before a number, such as
  `GAME-7`, cannot be told apart from a platform. Inspection also works without
  a token. Team position comes from the scoreboard. CS combines lane and
  neutral minions.
* `batch` sorts by filename in ordinal order. JSON contains rows and totals
  for games, wins, losses, kills, deaths and assists. The [v1 contract](benchmarks/contract.md)
  specifies the row fields and order. CSV expands items to `item0` through
  `item6` and flattens objective keys in contract order. Missing objective
  counters are null in JSON and empty in CSV. Zero stays zero. Import CSV as
  text if the replay is untrusted. A spreadsheet may evaluate formula-like
  text even when quoted.

Except for `transport`, `deaths`, `vision`, `positions` and `wards`, the reader opens each file once and reads only the 15-byte prefix, version,
four-byte trailer and footer. The limits are 256 MiB per file, 4 MiB per
footer, 64 players and JSON depth 128. Directory commands examine up to
1,024 entries without recursion and accept 1–64 regular files with a
case-insensitive `.rofl` extension. Replay links, hard links and reparse
entries fail the command. Use local drive paths without wildcards or
alternate streams. Batch retains the bounded footers before parsing.

## Check transport

```powershell
& $exe transport $file
```

This walks every record and block of one replay and prints counts. It is
separate from `inspect`, which never opens the record region. No match token
is needed.

| Result | Meaning |
|---|---|
| exit 0, `"transport":"ok"` | Every stream was read exactly to the signature |
| exit 0, `"transport":"unverified"`, `"counts":null` | Valid metadata, but the build is not in the table below. Nothing was walked |
| exit 1, no output | Invalid file, or a listed build that broke a rule. No partial counts |

`counts` holds records (`chunks`), Zstandard `frames`, `blocks`,
`inflatedBytes`, `payloadBytes`, and `streamChunks` and `streamBlocks` for
streams 1 to 4 in order. Counts describe framing only. Packets are not
interpreted, and no time or event is reported.

| Byte 4 after the record header | Clock after block time | Exact builds |
|---|---|---|
| no | no | 15.15.701.6241, 15.18.710.2811, 15.19.714.7225, 15.19.715.1836, 15.23.728.3286, 16.8.764.3737, 16.13.791.5903, 16.14.794.5912, 16.14.794.9266, 16.18.817.5716 |
| yes | no | 16.21.834.2754 |
| yes | yes | 16.24.845.1217, 16.24.846.9498 |

The build alone selects the two settings. The reader never tries another
layout. [Legacy builds](research/legacy-builds.md) and [16.24](research/16.24.md)
hold the evidence.

* **Records.** At most 65,536. Counters must run without gaps and match
  `lastGameChunkId` and `lastKeyFrameId`, or the command reports `Conflict`.
  The four slot bytes are opaque and not checked.
* **Frames.** Exactly one single-segment frame that fills the record, states
  the declared size and inflates to it, including sizes below 256 bytes.
  Dictionaries are refused. Limits are 64 MiB per record and 1 GiB
  per replay, checked before allocation. These frames have no checksum, so
  changed payload bytes can go unnoticed.
* **Blocks.** All state starts again in each record. Low marker bits must be 1
  to 3, the first block must store every field, and time must be finite and
  never decrease. Time counts whole milliseconds since the last absolute value.
* **Clock.** It must stay within 2 ms of its offset in the first block of the
  same record. Offsets are never compared between records. A 16.24 replay whose
  time or clock reaches 4,096 seconds is refused in full with `clock-range`. The
  clock runs 19 to 68 seconds ahead, so this starts at about 67 minutes of play.
  It is a policy margin: the rule should hold up to 8,192 seconds, but the
  longest clock studied is 2,788 seconds.

Success writes UTF-8 with a final LF and exits 0. Input failures return 1
with a sanitized error kind and stage on stderr and no partial rows. A
`byte` offset is absolute. A `decodedByte` index is relative to the
decoded stats string.

## Death timeline

```powershell
& $exe deaths $file
```

Lists every champion death in time order, with the killer. It works on builds
16.24.845.1217 and 16.24.846.9498 only, and needs no match token. Like `transport`,
it refuses games from about 67 minutes of play. It was added in v0.2.0.

| Field | Meaning |
|---|---|
| `timeline` | `ok`, or `unverified` with null `players` and `deaths` when the build, player count or champion ids are not the ones studied |
| `players` | `slot` 0 to 9 in scoreboard order, `champion`, `team`, `kills` and `deaths` from the scoreboard |
| `deaths` | `timeMs` of game time, and the slots of `victim` and `killer` |
| `unnamedKills` | Kills on the scoreboard that no death names |

A null `killer` means the packet names no champion, usually an execute. Before
printing, the feed is compared with the scoreboard in the same file. A
difference in deaths, too many kills, a killer on the victim's own team or more
than two unnamed kills gives exit 1, `Conflict` and no output.
[The study](research/16.24-deaths.md) has the evidence and limits.

`events` stays `unsupported` in the other commands, which do not read events.

## Vision timeline

```powershell
& $exe vision $file
```

Lists when the enemy team sees each champion. Builds, limits and checks are the
same as for `deaths`, which runs first to prove who the champions are. A game
without a champion death is therefore `unverified`. Added in v0.3.0.

Each of the `players` has `slot`, `champion`, `team`, `visibleMs` and `windows`.
A window is a pair of game times in milliseconds, from and to. `visibleMs` is
their sum. A window still open at the end runs to the length of the game. The
output does not say what revealed the champion.

A block that names the wrong team, or two opens or closes in a row, gives exit
1, `Conflict` and no output. [The study](research/16.24-vision.md) has the
evidence and limits.

## Positions

```powershell
& $exe positions $file
```

Gives one position per second for each champion. Builds, limits and first checks
are the same as for `deaths`. Added in v0.4.0.

Each of the `players` has `slot`, `champion`, `team` and `positions`. Entry `n` of
`positions` is the place at second `n` of the game (`stepMs` is 1000), as `[x, z]`
in map units, or `null` if it is not known. The blue base is near 0, 0 and the red
one near 14800, 14800. A replay gives roughly 150 to 350 KB of JSON.

**A position can be old.** Champions report movement, not presence. After a recall,
teleport or dash the last position stays until the champion moves again. After a
death it is `null` until then.

A movement packet that does not read to its last byte, leaves the map or makes the
champions jump around gives exit 1 and no output.
[The study](research/16.24-positions.md) has the evidence and limits.

## Wards

```powershell
& $exe wards $file
```

Lists every ward in the order they were placed. Builds, limits and first checks are
the same as for `deaths`. Added in v0.5.0.

| Field | Meaning |
|---|---|
| `players` | `slot`, `champion` and `team` |
| `placedMs`, `endedMs` | Game times. `endedMs` is `null` if no end was seen |
| `owner` | Slot of the player who placed it |
| `kind` | `YellowTrinket`, `SightWard`, `BlueTrinket` or `JammerDevice`, which is the control ward |
| `x`, `z` | Place in map units, as in `positions` |

Before printing, the wards and control wards of every player are compared with the
scoreboard. A difference gives exit 1, `Conflict` and no output. The output does
not say who destroyed a ward. [The study](research/16.24-wards.md) has the evidence
and limits.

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
python -I scripts/research/transport_diff.py "$out\rofl.exe" --fuzz 3000
python -I scripts/research/transport_diff.py "$out\rofl.exe" --corpus $corpus $legacy --expect 29
python -I scripts/research/deaths_16_24.py $corpus $legacy --expect 10 --exe "$out\rofl.exe"
python -I scripts/research/vision_16_24.py $corpus $legacy --expect 10 --exe "$out\rofl.exe"
python -I scripts/research/positions_16_24.py $corpus $legacy --expect 10 --exe "$out\rofl.exe"
python -I scripts/research/wards_16_24.py $corpus $legacy --expect 10 --exe "$out\rofl.exe"
Push-Location blood
blood build replay.bench.main --release -o "$out\rofl-bench.exe"
Pop-Location
python -B scripts/bench/run.py "$out\rofl-bench.exe" $corpus
```

The separate [transport benchmark](benchmarks/transport/contract.md) has its
own entry and keeps its own frozen block and frame rules. The
[Rust and Blood comparison](benchmarks/after/README.md) holds the timings, raw
observations and limits.

```powershell
Push-Location blood
blood build replay.transport_bench.main --release -o "$out\transport-bench.exe"
Pop-Location
```

Read that comparison, and any later one, with these points in mind:

* **Report inflation and framing separately, beside any overall figure.** Both
  sides use Zstandard 1.5.7, but Blood makes one `ZSTD_decompress` call per
  record and Rust uses the streaming decoder. The contract allows both. A
  difference there shows how the library is called, not which language is
  faster, and inflation was 27 of the 44 seconds in the Rust run.
* **Framing decodes time, packet and parameter for every block on both sides.**
  Blood uses the three results after the timer stops, because the optimizer
  otherwise deletes that work. In the recorded executable the f32 conversion,
  multiplication and addition sit in the block loop between the two clock
  reads, and the decoded buffer is freed after the second. Check this again in
  the disassembly after any change of compiler or source.

Process tests allow 30 seconds per launch. The limit only stops hangs. Five
seconds was exceeded once under parallel load, and 1,500 trivial launches on
a loaded host took up to 2.9 seconds. The timing drivers keep their own limits.

Windows x64 verification used Blood 0.0.28 (#905363dd, store #b6a0044a).
Check and all three release builds passed. Lint reported zero findings and
all 17 Blood tests passed, one of them also over 500 generated seeds. All 46
release process tests passed, seven of them for transport, six for deaths, four
for vision, five for positions and five for wards. The metadata tests
include 960 truncations, invalid Unicode and JSON, dates in filenames, path and
directory limits, locked files, hard links, junctions, four competing
apply processes and a late collision after 15 moves.

The original seven hashes and independent oracle matched. All seven
summaries and the batch matched the frozen JSON bytes, and all seven CSV
rows matched field by field. Totals were 7 games, 1 win, 6 losses, 35
kills, 41 deaths and 37 assists. The separate driver passed one gate of
nine byte comparisons, including normalization. These are correctness
results only.

Transport was checked on 25 private ROFL2 replays of the 13 listed builds.
Every total matched [transport_diff.py](../scripts/research/transport_diff.py),
which uses the Python research readers: 2,473 records, 2,448 frames and
43,935,677 blocks across all four streams. Both refused the four format 0
replays. In 3,000 seeded synthetic replays, most of them damaged, both
accepted and counted the same ones. The script needs Python 3.14 and prints
totals, seeds and ordinals only. On the 14 replays that the pinned Rust reader
supports, the transport benchmark entry returned the same bytes: 1,428 records
and 20,071,224 stream 1 blocks. No Rust result exists for the other 11 replays.
All readers use libzstd, so a shared decoder fault would not show.
