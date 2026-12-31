<div align="center">

# 🩸 bloodROFL

### Read League of Legends replays offline, _in native Blood._

One small Windows program that turns `.rofl` files into scoreboards, match totals and tidy filenames. No game client, no network, no Python or Rust at run time.

[![Release v0.5.0](https://img.shields.io/badge/release-v0.5.0-8b5cf6)](https://github.com/jondmarien/bloodROFL/releases/tag/v0.5.0)
[![Blood 0.0.28](https://img.shields.io/badge/lang-Blood_0.0.28-b91c1c)](https://github.com/anomalyco/blood)
[![Windows x64](https://img.shields.io/badge/runs_on-Windows_x64-0078d4)](#-quick-start)
[![Zstandard 1.5.7](https://img.shields.io/badge/zstd-1.5.7-4a5568)](THIRD-PARTY-NOTICES.md)
[![Replay builds](https://img.shields.io/badge/replay_builds-13_checked-2b6cb0)](#-what-it-supports)
[![Rust reference](https://img.shields.io/badge/reference-Rust_crate-dea584?logo=rust&logoColor=black)](docs/RUST.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Commands](#-commands) · [Quick start](#-quick-start) · [What it supports](#-what-it-supports) · [How it works](#-how-it-works) · [Speed](#-speed) · [Limits](#-limits) · [Docs](#-docs) · [Credits](#-credits)

</div>

---

## 💡 What is this?

League saves a replay of every match you download, but Riot does not document the format. **bloodROFL** reads those files straight from your disk with a parser written in [Blood](https://github.com/anomalyco/blood).

- 📊 **Scoreboards.** KDA, gold, CS, damage, vision, items and objectives for one player.
- 📁 **Whole folders.** Up to 64 replays as JSON or CSV, with wins, losses and KDA totals in the JSON.
- 🏷️ **Readable filenames.** `QA-1.rofl` becomes `QA-1_Ahri_Win_9k3d11a.rofl`, with a dry run first and no overwriting.
- ⚔️ **Death timeline.** Who died, when, and who got the kill, on patch 16.24.
- 👁️ **Vision timeline.** When the enemy team could see each champion, on patch 16.24.
- 🗺️ **Positions.** Where each champion was, second by second, on patch 16.24.
- 💡 **Wards.** Every ward with its owner, kind, place, start and end, on patch 16.24.
- 🔍 **Integrity check.** Walks every record, compressed frame and block of 13 exact game builds.
- 🔒 **Private by default.** Output leaves out player names, account IDs and full filenames. Only the match ID is kept.

This is a fork of [Toastaspiring/ROFL-X](https://github.com/Toastaspiring/ROFL-X), a Rust parser that goes further into packets on some patches. Its source is kept here unchanged and is the reference the Blood reader is tested against.

| In this repo | Good for | Start at |
|---|---|---|
| **Blood reader** (`blood/`) | Scoreboards, batches, renaming and structure checks on Windows | This page |
| **Rust crate** (`src/`) | Packet decoding on 16.9, positions and wards on 15.1 to 15.5, file-only analysis of later patches | [docs/RUST.md](docs/RUST.md) |

> Not affiliated with or endorsed by Riot Games.

## 🧰 Commands

| Command | What it does |
|---|---|
| `inspect FILE` | Version, duration, player count and support level |
| `summary FILE --player NAME#TAG` | One player's scoreboard row as JSON |
| `batch DIR --player NAME#TAG --format json\|csv` | A row for every replay in a folder |
| `rename DIR --player NAME#TAG --dry-run\|--apply` | Plans or applies descriptive filenames |
| `deaths FILE` | Every champion death with time and killer, 16.24 only |
| `vision FILE` | When the enemy team sees each champion, 16.24 only |
| `positions FILE` | Where each champion is, once per second, 16.24 only |
| `wards FILE` | Every ward with owner, kind, place, start and end, 16.24 only |
| `transport FILE` | Checks the structure of every record and block |

```powershell
.\rofl.exe summary 'QA-1.rofl' --player 'Example#TEST'
```

The result is a single line of JSON. This one comes from a made-up replay, wrapped here to fit:

```json
{
  "schemaVersion": 1, "matchId": "QA-1", "version": "16.24.846.9498", "durationMs": 1874000,
  "champion": "Ahri", "role": "MIDDLE", "team": 100, "result": "Win",
  "kills": 9, "deaths": 3, "assists": 11, "gold": 11240, "cs": 180,
  "damageToChampions": 18430, "vision": 21, "items": [0, 1, 2, 3, 4, 5, 6],
  "objectives": {
    "barons": 0, "dragons": 0, "elders": null, "heralds": null, "grubs": null,
    "turrets": null, "inhibitors": null, "nexus": null, "stolen": null
  },
  "metadata": "ok", "transport": "notChecked", "events": "unsupported"
}
```

`null` means the replay did not contain that counter. Zero stays zero.

`deaths`, `vision`, `positions` and `wards` number the players 0 to 9 in scoreboard order, with champion and team. A death looks like this:

```json
{ "timeMs": 61500, "victim": 0, "killer": 5 }
```

A `null` killer means no champion was named, usually an execute by a turret, minion or monster.

`vision` gives each champion a total and a list of windows, as from and to in milliseconds of game time:

```json
{ "slot": 0, "champion": "Ahri", "team": 100, "visibleMs": 74500, "windows": [[10500, 20000], [30000, 95000]] }
```

`positions` gives each champion one `[x, z]` place per second in map units, or `null` when it is not known:

```json
{ "slot": 0, "champion": "Ahri", "team": 100, "positions": [null, [604, 612], [604, 612], [912, 874]] }
```

A place can be out of date after a recall, teleport or dash, until the champion moves again.

`wards` lists each ward once. `JammerDevice` is the control ward, and `endedMs` is `null` if the replay shows no end:

```json
{ "placedMs": 91200, "endedMs": 186400, "owner": 4, "kind": "YellowTrinket", "x": 9860, "z": 6420 }
```

## 🚀 Quick start

### Download

1. Get `rofl-blood-windows-x64.zip` from the [v0.5.0 release](https://github.com/jondmarien/bloodROFL/releases/tag/v0.5.0) and extract it.
2. Compare `rofl.exe` with the included `SHA256SUMS.txt`:

```powershell
Get-FileHash .\rofl.exe
```

3. Copy some replays into a separate folder and try it:

```powershell
.\rofl.exe inspect '.\Replay copies\QA-1.rofl'
.\rofl.exe batch '.\Replay copies' --player 'Example#TEST' --format csv
.\rofl.exe rename '.\Replay copies' --player 'Example#TEST' --dry-run
```

> **The program is not code signed. Run it at your own risk.** Windows may show a warning. The checksum shows that the file was not damaged, not that it is safe. If you would rather not run an unsigned program, build it from source.

### Build from source

1. Clone this repository and install the [prerequisites](docs/BLOOD-PLAN.md#native-prerequisites): PowerShell 7, the Visual Studio C++ build tools with a Windows SDK, Rust, LLVM 22.1.8 and Blood 0.0.28.
2. Follow the [build steps](docs/BLOOD-USAGE.md#build). Rust is only used there, to produce the static Zstandard library. The setup script keeps build files in one folder on an `E:` or `F:` drive and refuses other drives.

### Before you start

Player names are case-sensitive. Only `summary`, `batch` and `rename` need the filename to contain a match ID such as `QA-1`. Running the program needs the Microsoft Visual C++ 2015–2022 x64 runtime.

> **Rename copies, not originals.** `--apply` never overwrites a file, but it can stop partway through a folder, and the files already renamed stay renamed.

## 🎯 What it supports

| Replay | Scoreboard commands | `transport` |
|---|---|---|
| 16.24.846.9498 | ✅ Verified against an independent record of seven games | ✅ Checked |
| 12 other exact builds, 15.15 to 16.24 | Work if the metadata is valid, `inspect` reports `unverified` | ✅ Checked |
| Any other ROFL2 build | Work if the metadata is valid, `inspect` reports `unverified` | Reports `unverified` and walks nothing |
| Older containers, such as 13.10 and 13.11 | ❌ Refused | ❌ Refused |

`deaths`, `vision`, `positions` and `wards` work on 16.24.845.1217 and 16.24.846.9498 and report `unverified` for everything else. A nearby patch is never assumed to work. See the [exact build list](docs/BLOOD-USAGE.md#check-transport).

## 🔭 How it works

A replay has two useful parts. The scoreboard sits in a JSON footer at the end, and the game itself is stored as compressed records in the middle. Most commands never open the middle.

```mermaid
flowchart LR
    FILE(["🎮 .rofl replay"]) --> HEAD["Header<br/>magic and exact build"]
    HEAD --> FOOT["Footer<br/>scoreboard JSON"]
    HEAD --> REC["Records<br/>four streams"]
    FOOT --> ROW["Player row"]
    ROW --> OUT["📊 summary · batch"]
    ROW --> REN["🏷️ rename"]
    REC --> ZSTD["Inflate<br/>Zstandard"]
    ZSTD --> BLK["Walk blocks<br/>lengths and clocks"]
    BLK --> CHECK["🔍 transport"]
    BLK --> DIE["⚔️ deaths · 👁️ vision<br/>🗺️ positions · 💡 wards<br/>16.24 only"]
    BLK -. "not decoded" .-> EVT["All other packets"]
```

The parser treats every file as hostile. Sizes are checked before memory is allocated, and a damaged file gives an error instead of a partial answer.

The transport check was compared with a separate Python reader on 25 real replays: 2,473 records and 43,935,677 blocks, with every total equal. Both also agreed on 3,000 synthetic replays, most of them deliberately damaged. The death timeline checks itself before it prints anything. Each player's deaths must equal the scoreboard in the same file, and kills may not exceed it. Across ten replays and 695 deaths, multikills rebuilt from the timeline matched the scoreboard for all 100 player-games. The vision timeline agreed with all 2,990 champion snapshots that the same replays store about once a minute. For positions, all 424,299 movement packets read to their last byte, and walking each path at its stated speed lands a median of 6.9 units from the next update, on a map about 15,000 wide. All 1,232 wards match the scoreboard player by player, control wards included. The studies of [deaths](docs/research/16.24-deaths.md), [vision](docs/research/16.24-vision.md), [positions](docs/research/16.24-positions.md) and [wards](docs/research/16.24-wards.md) have the evidence and the open points.

The [format research](docs/research/legacy-builds.md) and [16.24 notes](docs/research/16.24.md) explain how the layouts were worked out.

## ⚡ Speed

Blood and Rust programs doing the same work, on one Windows 11 PC with an i7-12700K. These figures are for v0.5.0, and [every release is timed again](docs/benchmarks/releases.md):

| Workload | Rust median | Blood median | Rust ÷ Blood | p95, Rust / Blood |
|---|---:|---:|---:|---:|
| One scoreboard | 10.47 ms | 8.42 ms | **1.24×** | 30.50 / 9.66 ms |
| Seven scoreboards | 16.48 ms | 11.17 ms | **1.48×** | 32.01 / 12.57 ms |
| Parsing only, seven footers in memory | 6.47 ms | 2.06 ms | **3.15×** | 9.00 / 2.17 ms |
| Transport, batch A | 439.87 ms | 347.55 ms | **1.27×** | 480.33 / 391.69 ms |
| Transport, batch B | 458.02 ms | 366.65 ms | **1.25×** | 512.45 / 428.30 ms |

Sessions vary, and this one suited Blood on the scoreboard rows. When all programs take turns, Blood leads by 7 to 10% on one scoreboard and by about 40% on seven, and no release is slower than the one before beyond the noise. On a 16.24 replay `deaths`, `vision` and `wards` take under 90 ms and `positions` 124 ms, with no Rust counterpart to compare.

Every output was checked for correctness and no sample was dropped, including unexplained stalls of up to 2.4 seconds on both sides. The Rust side is a comparator written for this test, not the `rofl-x` command, and part of the transport gap comes from how each side calls Zstandard. These numbers compare two programs, not two languages.
## 🚧 Limits

- **Four timelines, one patch.** Deaths, champion vision, champion positions and wards on 16.24. No minions, assists, items or objectives over time.
- **Structure, not content.** These replays carry no checksum, so changed payload bytes can go unnoticed.
- **Long 16.24 games.** `transport`, `deaths`, `vision`, `positions` and `wards` refuse them from about 67 minutes of play. The clock rule was only studied in shorter games.
- **Windows x64 only,** and the released program is unsigned.

It will also never read a running game, unpack Riot's client or work around anti-cheat. It only reads replay files you already have.

## 📚 Docs

| Want… | Go to |
|---|---|
| Building, commands, output and errors | [BLOOD-USAGE.md](docs/BLOOD-USAGE.md) |
| Design of the Blood reader | [BLOOD-DESIGN.md](docs/BLOOD-DESIGN.md) |
| The Rust crate, its status and roadmap | [RUST.md](docs/RUST.md) |
| The replay format, byte by byte | [ROFL_FORMAT.md](docs/ROFL_FORMAT.md) |
| Patch-by-patch support | [COMPATIBILITY.md](docs/COMPATIBILITY.md) |
| Format research | [16.24 deaths](docs/research/16.24-deaths.md) · [16.24 vision](docs/research/16.24-vision.md) · [16.24 positions](docs/research/16.24-positions.md) · [16.24 wards](docs/research/16.24-wards.md) · [16.24](docs/research/16.24.md) · [older builds](docs/research/legacy-builds.md) |
| Benchmarks | [by release](docs/benchmarks/releases.md) · [first comparison](docs/benchmarks/after/README.md) · [Rust scoreboard baseline](docs/benchmarks/README.md) · [Rust transport baseline](docs/benchmarks/transport/README.md) |

To run the tests, use the build shell with `zstd.lib` set up and a built `rofl.exe`. The Python line needs only Python 3.11 or later and uses synthetic replays:

```powershell
cd blood; blood check; blood lint; blood test; cd ..
python -B -X utf8 scripts/test-blood .\rofl.exe -v
```

## 🙏 Credits

This project stands on work other people published first.

- **[Mowokuma](https://github.com/Mowokuma/ROFL)** wrote the original Rust parser, worked out the block framing and had the idea of letting the game's own code decode its packets.
- **[Toastaspiring](https://github.com/Toastaspiring/ROFL-X)** built ROFL-X on top of it, with the packet catalog and format documentation this port relies on.
- **[Henry Zhu](https://maknee.github.io/blog/2025/League-Data-Scraping/)** published the most detailed public write-up of how replay packets work, along with open datasets.

[CREDITS.md](CREDITS.md) has the full story. Anyone who redistributes the code or a built program should keep that credit.

## 📄 License

[MIT](LICENSE), with an attribution section for Mowokuma's work. Built programs also contain Zstandard and the Blood runtime, so ship [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) with them.

---

<div align="center">

Not affiliated with Riot Games · [Upstream ROFL-X](https://github.com/Toastaspiring/ROFL-X) · [chron0.tech](https://chron0.tech)

</div>
