# Native Blood replay reader for Windows x64

The executable reads local ROFL2 scoreboard metadata offline, can check
the transport layer of thirteen exact builds and reads fifteen timelines of patch 16.24. It uses Blood, Windows file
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

## Timelines of 16.24

All timelines work on builds 16.24.845.1217 and 16.24.846.9498 only, need no match token
and take one file. They share these rules:

* `timeline` is `ok`, or `unverified` with null lists when the build, the player count or the
  champion ids are not the ones studied, or no champion died. Only `deaths` gives `ok` and an
  empty list for a game without a death.
* `players` has `slot` 0 to 9 in scoreboard order, `champion` and `team`. All other lists use
  the slot. Times are milliseconds of game time.
* Each command first proves the champions with the death feed, and compares its result with
  other parts of the same file. A difference gives exit 1, `Conflict` and no output.
* `null` means that the field does not apply, that the replay does not say, or that the reader is
  not sure.
* Like `transport`, they refuse games from about 67 minutes of play.
* `objectives`, `units`, `pings` and `recalls` know the ids of one kind of game only. A replay
  with other champion ids is `unverified` there.

| Command | Since | JSON size per replay |
|---|---|---|
| [`deaths`](#death-timeline) | v0.2.0 | up to 6 KB |
| [`vision`](#vision-timeline) | v0.3.0 | 10 to 30 KB |
| [`positions`](#positions) | v0.4.0 | 140 to 340 KB |
| [`wards`](#wards) | v0.5.0 | up to 20 KB |
| [`score`](#score) | v0.6.0 | 5 to 20 KB |
| [`objectives`](#objectives) | v0.6.0 | up to 6 KB |
| [`units`](#units) | v0.6.0 | 90 to 300 KB |
| [`economy`](#economy) | v0.6.0 | 50 to 105 KB |
| [`stats`](#stats) | v0.6.0 | 50 to 105 KB |
| [`damage`](#damage) | v0.6.0 | 290 to 790 KB |
| [`health`](#health) | v0.6.0 | 0.8 to 2.1 MB |
| [`casts`](#casts) | v0.6.0 | 70 to 210 KB |
| [`pings`](#pings) | v0.6.0 | 10 to 35 KB |
| [`recalls`](#recalls) | v0.6.0 | 4 to 10 KB |
| [`all`](#all-timelines) | v0.6.1 | 1.8 to 3.9 MB |
| [`paths`](#paths) | v0.7.0 | 8 to 11 MB |
| [`buffs`](#buffs) | v0.8.0 | 0.4 to 1.3 MB |
| [`missiles`](#missiles) | v0.8.0 | 0.5 to 1.1 MB |

## Death timeline

```powershell
& $exe deaths $file
```

Lists every champion death in time order, with the killer.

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

## Score

`score` adds assists, respawns and running totals to the deaths.

| Field | Meaning |
|---|---|
| `kills` | `timeMs`, `victim`, `killer`, the slots of the `assists`, and `respawnMs`, or `null` if the game ended first |
| `players[].score` | `[timeMs, kills, deaths, assists]` after each change |
| `players[].kills`, `deaths`, `assists` | Final totals |

[The study](research/16.24-score.md) has the evidence and limits.

## Objectives

`objectives` lists epic monsters, turrets, inhibitors and the nexus in time order.

| Field | Meaning |
|---|---|
| `kind` | `dragon`, `elderDragon`, `baron`, `riftHerald`, `voidGrub`, `turret`, `inhibitor` or `nexus` |
| `element` | Of a dragon, such as `Fire` |
| `lane`, `tier` | `top`, `mid` or `bot`, and `outer`, `inner`, `inhibitor` or `nexus` for a turret |
| `team` | The team that took it, not the one that lost it |
| `killer` | The champion that the game names |
| `lastHit` | `champion` or `minion` for a building, otherwise `null` |
| `taken` | `false` if nobody took it: a herald that left, or a nexus after a surrender |
| `unnamedKills` | Kills on the scoreboard that no entry names |

The game often credits a turret to a champion although a minion hit it last, so `killer`
and `lastHit` can differ. [The study](research/16.24-objectives.md) has the evidence.

## Units

`units` lists lane minions as `waves`, and jungle and epic monsters, pets, traps, objects and
plants in `units`. Wards have their own command, and invisible helpers are left out.

| Field | Meaning |
|---|---|
| `waves[]` | `spawnedMs`, `team`, `lane`, and the times at which each `melee`, `caster`, `siege` and `super` minion went away |
| `units[].kind`, `category` | The game's own name, and `monster`, `pet`, `trap`, `object` or `plant` |
| `units[].team`, `owner` | Team, and the slot of the champion it belongs to |
| `units[].spawnedMs`, `endedMs`, `end` | Start and end. `end` is `killed`, `removed` or `null` if in doubt |
| `units[].x`, `z` | Where it appeared, if known |
| `unnamed` | Units whose name could not be read. They are left out |

It does not say who killed a minion or a camp. [The study](research/16.24-units.md) has the
evidence.

## Economy

| Field | Meaning |
|---|---|
| `players[].levels` | `timeMs` and `level` |
| `players[].minutes` | About once a minute: `exp`, `goldEarned`, `goldSpent`, `minions`, `monsters` and `itemsBought` |
| `players[].items` | `timeMs`, `event`, inventory `slot` and the public `item` number, or `null` if it is not known. `to` is the other slot of a swap. A purchase has its list `price` and the `goldLeft` after it |

`event` is `bought`, `granted` by the game, `removed`, `swapped`, `usedUp` or `undone`. A sale
and a part that goes into another item are both `removed`. If a player's events do not add
up to the final items, `items` is `null` and `itemsStatus` is `unresolved`. The levels and
minutes stay. [The study](research/16.24-economy.md) has the evidence.

## Stats

`stats` gives 60 counters of the scoreboard about once a minute, such as damage by type,
healing, wards, pings and multikills. `timesMs` holds the times, and each list in `values` has
one number for each of them. Values are those of the game, so `lastTakedownTime` is in seconds.
The field names follow those of the scoreboard, some shortened, such as `heal` and `turrets`.
[The study](research/16.24-stats.md) has the evidence.

## Damage

`damage` lists each hit on a champion: `timeMs`, `source`, `target`, `kind` (`physical`, `magic`
or `true`) and `amount`. `source` is a slot, or `null` for minions, turrets, monsters and pets.
Damage over time appears as many small hits. Before printing, the sums per player and type must
equal the scoreboard. [The study](research/16.24-combat.md) has the evidence.

## Health

`health` lists the `current` and `maximum` health of each champion at every change, at most ten
times a second. Several hits within a tenth of a second show as one step. Shields are not
part of the value. About 3.5% of deaths come without a health of 0 in time, so use `deaths`
for deaths. [The study](research/16.24-health.md) has the evidence.

## Casts

`casts` lists `timeMs`, `slot` (the player) and `spell`: `Q`, `W`, `E`, `R`, the summoner spells
`D` and `F`, or `item`, `trinket`, `recall`, or `null` for attacks and parts of spells. The scoreboard counts
about 3% more casts than the packets hold. `missing` gives the difference for each player and
spell. [The study](research/16.24-combat.md) has the evidence.

## Pings

`pings` lists `timeMs`, `slot` of the sender, `kind` as on the scoreboard or `null` for a kind
that no replay studied has, and what it was `on`: `ground`, `champion` with its slot as `target`, or `unit`. `x` and `z` are `null` for 600 of the
2,183 pings studied, because not every byte of the coordinates is known.
[The study](research/16.24-pings.md) has the evidence.

## Recalls

`recalls` lists `slot`, `startedMs` and `finishedMs`, which is `null` for a recall that was broken
off. It does not say why. `startedMs` is about half a second after the key press. Other ways home, such as a teleport, are not listed.
[The study](research/16.24-recalls.md) has the evidence.

## All timelines

```powershell
& $exe all $file | Set-Content timelines.json -Encoding utf8
```

`all` prints one object with a key for each of the fourteen timelines, such as `deaths` and
`score`. Each holds exactly what its own command prints, with its own `timeline` and `players`.

If one timeline refuses the replay, its key is `null`, `errors` has its name with the error that
its command gives, and the others are still there. The exit code is then 0, so check that
`errors` is empty. If the deaths are refused, all others would be too, and the command fails
with exit 1 and no output. For a build that is not supported every timeline is `unverified`.

It reads the replay once for all of them, so it takes little longer than a single timeline.
Only if a block stops that reading, it reads again for each timeline, which takes one to two
seconds.

## Paths

`paths` lists every step of champions, lane minions, monsters and pets, about 8 to 11 MB of JSON.
It is not part of `all`. [The study](research/16.24-paths.md) has the fields and the evidence.

## Buffs

`buffs` lists the buffs that champions get, by start. It is not part of `all`.

| Field | Meaning |
|---|---|
| `startedMs`, `endedMs` | Game times. `endedMs` is when the buff was removed, or `null` if it never was |
| `slot` | The champion that has the buff |
| `type` | The number of the game's own list of types |
| `kind` | A word for the types that the study confirmed by a readable name: `helps`, `hurts`, `stun`, `slow`, `root`, `knockUp`, `knockBack`, `silence`, `taunt`, `charm`, `flee`, `blind`, `disarm`, `nearSight`, `haste`, `heal`, `poison`, `damageOverTime`, `spellShield` or `invulnerable`. Otherwise `null` |
| `nameHash` | The hash of the script name, such as `0x64acc95` for `SummonerHaste`. The replay does not hold the name |
| `caster` | The champion that gave it, or `null` for any other unit |

**Buffs that run from the start of the game can be missing.** The replay states them in keyframes only, which this
command does not read. Stacks and planned ends are not listed either.

A buff that does not read to its last byte, or a removal that names another buff than the one in its slot, gives
exit 1 and no output. [The study](research/16.24-buffs.md) has the evidence.

## Missiles

`missiles` lists what champions fire, by launch. It is not part of `all`.

| Field | Meaning |
|---|---|
| `launchedMs`, `endedMs` | Game times. The end is a hit, the end of its way, or the last touch if no end was seen. One that follows a target ends where it stops |
| `slot` | The champion that fired it |
| `kind` | `spell` for one with a packet of its own, `attack` for a basic attack, `cast` for one that is made from the cast |
| `from`, `to` | `[x, z]` in map units. `to` is the end of the range for a `spell`, the place of the target for an `attack` and the aimed place for a `cast`. A missile can stop before it |
| `speed` | The stored speed in map units per second. `null` if there is none, as for every `attack` and `cast`. It is the speed at the launch: some missiles speed up, slow down or turn on the way |
| `target` | The slot of the champion it is meant for. `null` if that is another unit or nobody, and for every `cast` |

Two missiles of one spell that fly the same way at once are listed once. Left out are missiles that would fly less than
50 units or longer than 12 seconds, those without any end, attacks of a champion that has not moved since its death,
and the 0.2% of spell missiles that cannot be read, none of which was fired by a champion in the replays studied. A replay with other champion ids is `unverified`.

If a launch lacks the packet that comes with each, or more than a tenth of the spell missiles cannot be read, the
command gives exit 1, `Conflict` and no output. [The study](research/16.24-missiles.md) has the evidence.

## Match viewer

`rofl-viewer.exe` plays a 16.24 replay on a drawn map. It is in the release ZIP since v0.7.0, beside
`rofl.exe`, and needs neither that program nor the game. It is not code signed either.

### Open a replay

Do one of these:

- Double-click `rofl-viewer.exe`, press **Open replay** and choose a `.rofl` file.
- Drag a `.rofl` file onto `rofl-viewer.exe` in Explorer.
- Start it from PowerShell. `--at` starts at a time in the match, in seconds:

```powershell
.\rofl-viewer.exe 'C:\Replays\QA-1.rofl'
.\rofl-viewer.exe 'C:\Replays\QA-1.rofl' --at 900
```

The match starts to play at once. No console window opens, and a terminal does not wait for the viewer.

It shows the builds and the kind of game that `objectives` supports. For any other replay it says
`This replay cannot be shown` and why. If a timeline such as health, wards or economy does
not add up for a replay, it says so and shows the rest.

The viewer needs Windows 10 or later with Direct3D 12, and the same Visual C++ runtime as `rofl.exe`.
It uses the `ui` package of Blood, whose Windows UI Blood calls experimental.

### Controls

| Where | What it shows | What you can do |
|---|---|---|
| Map | Champions with a green ring for health, a white part for shields, and a cyan ring while they recall. Missiles with a trail, attacks as small dots, and a line that fades for spells without a missile | During a fight **Whole map** and **Zoom to the fight** change the view. The small map shows where you are |
| Teams | Level, kills / deaths / assists, CS, and health with shields such as `94% +348`, `recalling` or the time until the respawn. Tags say what is on the champion, and crowd control how long it takes in all | Click a champion for its items and gold, and for what is on it now: dragons, runes, buffs of items and champions, with stacks and the time left |
| Events | Every kill and objective, gray if still to come | Click one to go to ten seconds before it. The wheel holds the list until you click or seek |
| Fight | After a click on a kill: the health of the victim with a dot for each hit by a champion, who did how much damage with what, who held it for how long, and what it dealt back. `Q` `W` `E` `R` are the spells, `P` is the passive and `Summoner` a summoner spell | Click or drag on the health to go there. **Close** ends it |
| Graph | Gold earned by blue less that of red. Above the line blue leads | Click or drag to go there |
| Bar | The time and the length of the match | Play and pause, jump ten seconds, drag the slider, open another replay. `1x` doubles the speed with each click, up to 16x, and then starts again. **Teams**, **Events** and **Gold** make that part small or full again, and **Hide lists** takes teams and events away. The map takes the room |
| Keys | | Space plays and pauses, left and right jump ten seconds, Ctrl+O opens a replay. T, E and G do the same as **Teams**, **Events** and **Gold**, and H as **Hide lists** |

The events need a window at least 1,150 wide, or 794 if teams and events are small. The graph needs one at least 700 high.
Small teams and events lie on the map at its top right, and are equally high. The small teams show names, scores and
health. A click on a champion there opens the full list with its items. The small events say who killed whom as
`Ryze › Lux`, in the color of the side. With a fight open they keep five lines, and the fight stands below them.

### What to know when reading it

- Gold and CS are known about once a minute, so the text says when the number is from.
- An unfinished recall has no end in the file. Its ring stops when the champion walks, dies or starts
  again, and after eight seconds at the latest. [The study](research/16.24-recalls.md) has the counts.
- Shields against all damage and those against magic damage count together. A shield against physical
  damage only may be missing. [The study](research/16.24-shields.md) has the evidence.
- `Unknown item` is a slot that holds something whose id was not understood. If the inventory of a
  champion could not be rebuilt to its final items, none is shown.
- Names of items, champions and spells come from Riot's public Data Dragon lists. `scripts/item-names.py` and
  `scripts/spell-names.py` make the tables.
- A fight goes back from the death for as long as champions hit the victim at least every ten seconds. The
  game gives assists for the same time. Damage is what the scoreboard counts, after armour and magic resistance.
- The name beside damage comes from a number in the file. Many items share one number, and so do many runes. Where
  nothing tells them apart, the panel says `Unnamed` beside `Item` or `Rune`. `Unknown` is a number without a known name, about 2%
  of the damage between champions. A spell that a champion borrowed keeps the name that its owner gives it.
  [The study](research/16.24-effects.md) has the evidence.
- Missiles are those of champions. They speed up, slow down and follow their target as the file says. They end where
  they hit something, where their range ends, or where
  anything else stopped them. A hollow one is a spell whose speed is not in the file, so it flies evenly to where
  it was aimed. [The study](research/16.24-missiles.md) has the evidence and the errors.
- Tags show crowd control by its type and the big buffs. The time of a tag is from its start to its real end. The list
  below the items has every buff with a known name, 655 in all. The names come from hidden numbers, and a few may be
  wrong, most likely among the items. Buffs without a known name are left out, and so are those from before the start.
  [The study](research/16.24-buffs.md) has the evidence.
- A line goes to where a spell was aimed, which need not be where it lands: it can hit something on the
  way, stop at its range or go on. Spells with a missile have none. Attacks and casts on oneself have no line. [The study](research/16.24-aim.md)
  has the evidence.
- A champion can jump after a dash or teleport.

### Build the viewer

The script checks, lints, tests and builds it. It fetches the UI packages of Blood once.

```powershell
pwsh -File scripts/build-viewer.ps1 -Root E:\ROFL-X-Blood-work -Zstd $folderWithZstdLib
E:\ROFL-X-Blood-work\viewer\rofl-viewer.exe 'QA-1.rofl'
```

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
foreach ($study in 'score', 'objectives', 'units', 'economy', 'stats', 'combat', 'health', 'pings', 'recalls', 'paths', 'buffs', 'missiles') {
    python -I "scripts/research/${study}_16_24.py" $corpus $legacy --expect 10 --exe "$out\rofl.exe"
}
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
all 17 Blood tests passed, one of them also over 500 generated seeds. All 123
release process tests passed, 7 of them for transport and the rest but 19 for the
timelines of 16.24. The metadata tests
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
