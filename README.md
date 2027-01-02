<div align="center">

# 🩸 bloodROFL

### Read League of Legends replays offline, _in native Blood._

Two small Windows programs: one turns `.rofl` files into scoreboards, timelines and tidy filenames, the other plays them on a map. No game client, no network, no Python or Rust at run time.

[![Release v0.8.0](https://img.shields.io/badge/release-v0.8.0-8b5cf6)](https://github.com/jondmarien/bloodROFL/releases/tag/v0.8.0)
[![Blood 0.0.28](https://img.shields.io/badge/lang-Blood_0.0.28-b91c1c)](https://github.com/anomalyco/blood)
[![Windows x64](https://img.shields.io/badge/runs_on-Windows_x64-0078d4)](#-quick-start)
[![Zstandard 1.5.7](https://img.shields.io/badge/zstd-1.5.7-4a5568)](THIRD-PARTY-NOTICES.md)
[![Replay builds](https://img.shields.io/badge/replay_builds-13_checked-2b6cb0)](#-what-it-supports)
[![Rust reference](https://img.shields.io/badge/reference-Rust_crate-dea584?logo=rust&logoColor=black)](docs/RUST.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Commands](#-commands) · [Match viewer](#-match-viewer) · [Quick start](#-quick-start) · [What it supports](#-what-it-supports) · [How it works](#-how-it-works) · [Speed](#-speed) · [Limits](#-limits) · [Docs](#-docs) · [Credits](#-credits)

</div>

---

## 💡 What is this?

League saves a replay of every match you download, but Riot does not document the format. **bloodROFL** reads those files straight from your disk with a parser written in [Blood](https://github.com/anomalyco/blood).

- 📊 **Scoreboards.** KDA, gold, CS, damage, vision, items and objectives for one player.
- 📁 **Whole folders.** Up to 64 replays as JSON or CSV, with wins, losses and KDA totals in the JSON.
- 🏷️ **Readable filenames.** `QA-1.rofl` becomes `QA-1_Ahri_Win_9k3d11a.rofl`, with a dry run first and no overwriting.
- ⚔️ **Kills and score.** Every death with killer, assists and respawn, and the running KDA. This and the next five are for patch 16.24.
- 🏰 **Objectives.** Dragons, barons, heralds, grubs, turrets, inhibitors and the nexus, with who took them.
- 💥 **Fights.** Every hit on a champion, their health at each change, and the spells they cast.
- ✨ **Buffs and missiles.** Every buff and crowd control on a champion with its source and length, and every missile with its path, speed and target.
- 💰 **Economy.** Levels, gold and CS per minute, and every item bought, sold or swapped.
- 🗺️ **Map.** Champion positions, enemy vision, wards, pings, recalls, minion waves and jungle monsters.
- 🎬 **Match viewer.** Plays a 16.24 replay on a drawn map, with missiles, buffs, crowd control and the gold lead. Click a kill to see which spells, items and runes did it. [How to use it](#-match-viewer).
- 🔍 **Integrity check.** Walks every record, compressed frame and block of 13 exact game builds.
- 🔒 **Private by default.** Output leaves out player names, account IDs and full filenames. Only the match ID is kept.

This is a fork of [Toastaspiring/ROFL-X](https://github.com/Toastaspiring/ROFL-X), a Rust parser that decodes packets on some older patches. Its source is kept here unchanged and is the reference the Blood reader is tested against.

| In this repo | Good for | Start at |
|---|---|---|
| **Blood reader** (`blood/`) | Scoreboards, 16.24 timelines, batches, renaming and structure checks on Windows | This page |
| **Rust crate** (`src/`) | Packet decoding on 16.9, positions and wards on 15.1 to 15.5, file-only analysis of later patches | [docs/RUST.md](docs/RUST.md) |

> Not affiliated with or endorsed by Riot Games.

## 🧰 Commands

| Command | What it does |
|---|---|
| `inspect FILE` | Version, duration, player count and support level |
| `summary FILE --player NAME#TAG` | One player's scoreboard row as JSON |
| `batch DIR --player NAME#TAG --format json\|csv` | A row for every replay in a folder |
| `rename DIR --player NAME#TAG --dry-run\|--apply` | Plans or applies descriptive filenames |
| `transport FILE` | Checks the structure of every record and block |

These timelines work on patch 16.24 only, and each prints one JSON object:

| Command | What it lists |
|---|---|
| `deaths FILE` | Every champion death with time and killer |
| `score FILE` | Kills with assists and respawn time, and each player's running KDA |
| `objectives FILE` | Epic monsters, turrets, inhibitors and nexus, with killer and last hit |
| `units FILE` | Minion waves, jungle monsters, pets, traps and plants, with start and end |
| `economy FILE` | Levels, gold, CS and experience per minute, and item events |
| `stats FILE` | 60 scoreboard counters, about once a minute |
| `damage FILE` | Every hit on a champion with source, type and amount |
| `health FILE` | Current and maximum health of each champion at every change |
| `casts FILE` | Abilities and summoner spells each champion cast |
| `positions FILE` | Where each champion is, once per second |
| `vision FILE` | When the enemy team sees each champion |
| `wards FILE` | Every ward with owner, kind, place, start and end |
| `pings FILE` | Every ping with sender, kind and, where known, place |
| `recalls FILE` | Every recall started, and when it finished |
| `buffs FILE` | Every buff a champion gets, with type, source, start and end |
| `missiles FILE` | Every missile of a champion, with start, end, speed and target |
| `all FILE` | All sixteen in one object |
| `paths FILE` | Every step of champions, minions, monsters and pets, about 10 MB. Not part of `all` |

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

To save everything a replay gives as one file:

```powershell
.\rofl.exe all 'QA-1.rofl' | Set-Content 'QA-1.json' -Encoding utf8
```

The timelines number the players 0 to 9 in scoreboard order, with champion and team. Times are milliseconds of game time. A kill in `score` and an inhibitor in `objectives` look like this, with made-up values:

```json
{ "timeMs": 61500, "victim": 0, "killer": 5, "assists": [6, 8], "respawnMs": 71500 }
{ "timeMs": 1500000, "kind": "inhibitor", "element": null, "lane": "top", "tier": null, "team": 100, "killer": 3, "lastHit": "champion", "taken": true }
```

A `null` means that the field does not apply, that no champion is named, or that the reader is not sure. The [usage guide](docs/BLOOD-USAGE.md#timelines-of-1624) explains every command and field.

## 🎬 Match viewer

![The match viewer 12:47 into a match, close up on a fight. Lux is rooted for 1.6 seconds while a missile of Kai'Sa flies in. Beside the map are both teams with their scores and tags such as Ghost and Ignited, the list of kills and objectives, and what killed Lux: health falling over seven seconds, and the damage of every spell, attack, item and rune of Kai'Sa, Ryze and Milio. Below is the gold graph.](docs/images/match-viewer.png)

`rofl-viewer.exe` plays a 16.24 replay on a drawn map, without the game and without its art: champions with names, health and shields, minion waves, monsters, buildings and wards. Missiles speed up, slow down and follow their target as the replay says, a line shows where other spells were aimed, and a ring fills up while a champion recalls. Beside the map are both teams with level, score, CS, and tags such as `Stunned`, `Baron` or `Ignited`, the items and buffs of the champion you click, a list of every kill and objective that you can click to jump there, and a graph of the gold lead.

**Click a kill and the map zooms in on the fight.** A panel shows how the health of the victim went, which spells, attacks, items and runes of every attacker did how much damage, and how long each of them stunned, rooted or slowed it. Below stands what the victim dealt back.

It is in the [release ZIP](#download) since v0.7.0. To open a replay, do one of these:

- Double-click `rofl-viewer.exe`, press **Open replay** and choose a `.rofl` file.
- Drag a `.rofl` file onto `rofl-viewer.exe`.
- Start it from PowerShell. `--at` starts at a time in the match, in seconds:

```powershell
.\rofl-viewer.exe '.\Replay copies\QA-1.rofl' --at 900
```

| To | Do this |
|---|---|
| Play or pause | Space |
| Jump ten seconds | Left or right arrow |
| Go to any time | Drag the slider, or click the gold graph |
| Play faster | Click `1x`. Each click doubles the speed, up to 16x, and then it starts again |
| Go to a kill or an objective | Click it in the list. It starts ten seconds before |
| See how somebody died | Click the kill. The map zooms in, and the fight stands below the list. **Close** ends it |
| See the whole map during a fight | Click **Whole map** on the map |
| Get a bigger map | Click **Teams**, **Events** or **Gold** at the bottom right, or press T, E or G, to make them small. **Hide lists**, or H, takes teams and events away |
| See the items, gold and buffs of a champion | Click it in the team list |
| Open another replay | Ctrl+O |

Make the window large: the list needs a width of 1,150, or 794 if teams and events are small, and the graph a height of 700. It needs Windows 10 or later with Direct3D 12, and shows 16.24 replays of the normal game mode only. For any other file it says why it cannot show it. The [guide](docs/BLOOD-USAGE.md#match-viewer) explains what you see, and how to build the viewer yourself.

## 🚀 Quick start

### Download

1. Get `rofl-blood-windows-x64.zip` from the [v0.8.0 release](https://github.com/jondmarien/bloodROFL/releases/tag/v0.8.0) and extract it. It has `rofl.exe` for the commands and `rofl-viewer.exe`, the [match viewer](#-match-viewer).
2. Compare both programs with the included `SHA256SUMS.txt`:

```powershell
Get-FileHash .\rofl.exe, .\rofl-viewer.exe
```

3. Copy some replays into a separate folder and try it:

```powershell
.\rofl.exe inspect '.\Replay copies\QA-1.rofl'
.\rofl.exe batch '.\Replay copies' --player 'Example#TEST' --format csv
.\rofl.exe rename '.\Replay copies' --player 'Example#TEST' --dry-run
.\rofl-viewer.exe '.\Replay copies\QA-1.rofl'
```

> **The programs are not code signed. Run them at your own risk.** Windows may show a warning. The checksums show that the files were not damaged, not that they are safe. If you would rather not run unsigned programs, build them from source.

### Build from source

1. Clone this repository and install the [prerequisites](docs/BLOOD-PLAN.md#native-prerequisites): PowerShell 7, the Visual Studio C++ build tools with a Windows SDK, Rust, LLVM 22.1.8 and Blood 0.0.28.
2. Follow the [build steps](docs/BLOOD-USAGE.md#build). Rust is only used there, to produce the static Zstandard library. The setup script keeps build files in one folder on an `E:` or `F:` drive and refuses other drives.
3. For the match viewer, run [its build script](docs/BLOOD-USAGE.md#build-the-viewer).

### Before you start

Player names are case-sensitive. Only `summary`, `batch` and `rename` need the filename to contain a match ID such as `QA-1`. Running the programs needs the Microsoft Visual C++ 2015–2022 x64 runtime.

> **Rename copies, not originals.** `--apply` never overwrites a file, but it can stop partway through a folder, and the files already renamed stay renamed.

## 🎯 What it supports

| Replay | Scoreboard commands | `transport` |
|---|---|---|
| 16.24.846.9498 | ✅ Verified against an independent record of seven games | ✅ Checked |
| 12 other exact builds, 15.15 to 16.24 | Work if the metadata is valid, `inspect` reports `unverified` | ✅ Checked |
| Any other ROFL2 build | Work if the metadata is valid, `inspect` reports `unverified` | Reports `unverified` and walks nothing |
| Older containers, such as 13.10 and 13.11 | ❌ Refused | ❌ Refused |

The timelines work on 16.24.845.1217 and 16.24.846.9498 and report `unverified` for everything else. `objectives`, `units`, `pings`, `recalls` and `missiles` know the ids of one kind of game only, and report `unverified` for a replay with other champion ids. A nearby patch is never assumed to work. See the [exact build list](docs/BLOOD-USAGE.md#check-transport).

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
    BLK --> DIE["⚔️ kills · 🏰 objectives · 💥 fights<br/>✨ buffs · missiles · 💰 economy · 🗺️ map<br/>16.24 only"]
    BLK -. "not decoded" .-> EVT["All other packets"]
```

The parser treats every file as hostile. Sizes are checked before memory is allocated, and a damaged file gives an error instead of a partial answer.

The transport check was compared with a separate Python reader on 25 real replays: 2,473 records and 43,935,677 blocks, with every total equal. Both also agreed on 3,000 synthetic replays, most of them deliberately damaged.

Each timeline checks itself against other parts of the same file before it prints anything, and gives an error if they disagree. A separate Python script learned each one again from the raw bytes, and `rofl.exe` gives the same result on every replay it reads. Some of the evidence, from nine or ten replays:

| Timeline | Check | Result |
|---|---|---:|
| `deaths`, `score` | Final kills, deaths and assists equal the scoreboard | 100 of 100 players |
| `objectives` | Turrets per player equal the scoreboard | 90 of 90 players |
| `units` | Monsters killed cover every credited dragon and baron | 9 of 9 replays |
| `economy` | Final items, rebuilt from the events | 98 of 100 players |
| `damage` | Damage to champions by player and type, exact | 300 of 300 totals |
| `health` | Health is 0 within 0.15 s of a death | 577 of 598 deaths |
| `vision` | Agrees with the snapshots stored about once a minute | 2,990 of 2,990 |
| `wards` | Wards and control wards per player | 1,232 wards, all equal |
| `pings` | Counters stored about once a minute | 24,300 of 24,300 |
| `recalls` | Finished 8 or 4 seconds after the start | 589 of 590 |
| `buffs` | A removal names the buff that its slot holds | 117,384 of 117,384 |
| `missiles` | Place of spell missiles against the snapshots, median error | 0.5 map units |

The [studies](#-docs) have the full evidence and the open points.

The [format research](docs/research/legacy-builds.md) and [16.24 notes](docs/research/16.24.md) explain how the layouts were worked out.

## ⚡ Speed

Blood and Rust programs doing the same work, on one Windows 11 PC with an i7-12700K. These figures are for v0.7.0. Later releases are [timed against the one before](docs/benchmarks/releases.md), without Rust:

| Workload | Rust median | Blood median | Rust ÷ Blood | p95, Rust / Blood |
|---|---:|---:|---:|---:|
| One scoreboard | 8.94 ms | 8.77 ms | **1.02×** | 10.50 / 11.10 ms |
| Seven scoreboards | 15.56 ms | 11.25 ms | **1.38×** | 20.03 / 13.08 ms |
| Parsing only, seven footers in memory | 6.35 ms | 2.04 ms | **3.12×** | 7.08 / 2.26 ms |
| Transport, batch A | 445.87 ms | 340.33 ms | **1.31×** | 494.77 / 363.20 ms |
| Transport, batch B | 474.89 ms | 356.89 ms | **1.33×** | 548.89 / 389.62 ms |

Sessions vary, and one scoreboard was close to a tie in this one, with a slower p95 for Blood. When all programs take turns, Blood leads by 6 to 10% on one scoreboard and by 35 to 45% on seven, and no release up to v0.7.0 is slower than the one before beyond the noise.

**v0.8.0 against v0.7.0:** every command is within about 3%, except `all`. It takes 23% longer, because it has two more timelines. A timeline takes about 90 to 126 ms on a 16.24 replay, `missiles` 169 ms, all 16 together 214 ms and `paths` 219 ms, with no Rust counterpart to compare.

Every output was checked for correctness and no sample was dropped. This session had no stalls. Earlier ones had unexplained ones of up to 4.7 seconds for Blood and 2.6 for Rust. The Rust side is a comparator written for this test, not the `rofl-x` command, and part of the transport gap comes from how each side calls Zstandard. These numbers compare two programs, not two languages.

## 🚧 Limits

- **One patch.** The 17 timelines read 16.24 only, and rest on ten replays. Other builds need the same study first.
- **Not everything is known.** `casts` misses about 3% of the casts that the scoreboard counts, and says how many per player. `pings` has a place for 1,583 of 2,183 pings. `items` can be `null` for a player whose inventory does not add up. Health is given for champions only.
- **Most packets are not decoded.** The [survey](docs/research/16.24-packets.md) lists all 283 types with what is proved, likely or unknown. Attack animations and skill points are among the open ones. Buffs are read, but about one in five has no known name, and about 2% of the damage between champions has no known source.
- **Structure, not content.** These replays carry no checksum, so changed payload bytes can go unnoticed.
- **Long 16.24 games.** `transport` and the timelines refuse them from about 67 minutes of play. The clock rule was only studied in shorter games.
- **Windows x64 only,** and the released programs are unsigned.

It will also never read a running game, unpack Riot's client or work around anti-cheat. It only reads replay files you already have.

## 📚 Docs

| Want… | Go to |
|---|---|
| Building, commands, output and errors | [BLOOD-USAGE.md](docs/BLOOD-USAGE.md) |
| Design of the Blood reader | [BLOOD-DESIGN.md](docs/BLOOD-DESIGN.md) |
| The Rust crate, its status and roadmap | [RUST.md](docs/RUST.md) |
| The replay format, byte by byte | [ROFL_FORMAT.md](docs/ROFL_FORMAT.md) |
| Patch-by-patch support | [COMPATIBILITY.md](docs/COMPATIBILITY.md) |
| Format research | 16.24: [deaths](docs/research/16.24-deaths.md) · [score](docs/research/16.24-score.md) · [objectives](docs/research/16.24-objectives.md) · [units](docs/research/16.24-units.md) · [economy](docs/research/16.24-economy.md) · [stats](docs/research/16.24-stats.md) · [damage and casts](docs/research/16.24-combat.md) · [health](docs/research/16.24-health.md) · [positions](docs/research/16.24-positions.md) · [vision](docs/research/16.24-vision.md) · [wards](docs/research/16.24-wards.md) · [movement of all units](docs/research/16.24-paths.md) · [pings](docs/research/16.24-pings.md) · [shields](docs/research/16.24-shields.md) · [aim](docs/research/16.24-aim.md) · [recalls](docs/research/16.24-recalls.md) · [missiles](docs/research/16.24-missiles.md) · [buffs](docs/research/16.24-buffs.md) · [causes of damage](docs/research/16.24-effects.md) · [all packets](docs/research/16.24-packets.md) · [transport](docs/research/16.24.md) · [older builds](docs/research/legacy-builds.md) |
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
