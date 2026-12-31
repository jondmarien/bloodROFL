# Handoff: match viewer

For whoever picks this up next, human or agent. It says what is done, what comes next, how to build and
check it, and what not to do. Update it with every finished step. Delete it before the pull request to
`main` is merged.

**Goal:** a Windows program that replays a 16.24 match on a drawn map, from the `.rofl` file alone, and helps
a player review it. **Branch:** `viewer`. **Then:** a pull request to `main`, when the owner says so.

## Status

| # | Step | State |
|---|---|---|
| 1 | Movement of every unit, `rofl.exe paths`, study and proof | done, `4280650` |
| 2 | Viewer: map, names, health, minions, monsters, buildings, wards, play, seek | done, `4280650` |
| 3 | Match model for the review tools: events, score, gold, levels, items, recalls | **next** |
| 4 | Recalling shown on the map and in the roster | open |
| 5 | Roster with level, KDA, gold and CS; details and items of the selected player | open |
| 6 | Clickable list of kills and objectives | open |
| 7 | Gold graph | open |
| 8 | README, usage guide, picture, all checks, push | open |
| 9 | Research: shields | open |
| 10 | Research: where a spell is aimed | open |
| 11 | Pull request to `main` (ask first), then a release only if the owner asks | open |

**Working on now:** step 3.

## Plan of the open steps

Test first in every step, run the checks below, commit, update this file, push the branch.

**3. Match model** (`viewer/replay/film.blood`, tests in `film_tests.blood`). It takes the reports that the
commands already make and proves nothing new.

- `pub struct Event { time: f64, kind: str, team: u64, who: Option<u64>, victim: Option<u64>, what: str }`.
  `kind` is `kill`, `turret`, `inhibitor`, `nexus`, `dragon`, `elderDragon`, `baron`, `riftHerald` or `voidGrub`,
  `team` is the one that gained it, `what` the element or lane. In time order.
- `pub struct Ledger { levels, score, purse, bag }` per champion with `level_at`, `score_at`, `purse_at` and
  `bag_at(time)`. `bag` is `.None` if the inventory could not be rebuilt.
- `pub struct Channel { from: f64, to: f64, done: bool }` per champion for recalls. A recall without a finish
  ends when the champion moves, dies or starts again, and after eight seconds at the latest.
- If a report refuses the replay, its name goes to `Film.refused` and the rest still shows.

**4. Recalls:** a second ring in another colour that fills up, and `recalling` in the roster.

**5. Roster and details:** click a player to select. Item names come from the public Data Dragon list as plain
text, as a table in `viewer/items.blood`. No icons.

**6. Events:** a scrolling list. A click jumps to ten seconds before.

**7. Gold graph:** gold of blue less gold of red over time, with a mark at the current moment. Gold is known
about once a minute.

**9 and 10. Research:** see [what is known](docs/research/16.24-packets.md). Shields may be bit 3 in group 5 of
packet 693, see [health](docs/research/16.24-health.md). A cast (901) has a direction and a place, see
[casts](docs/research/16.24-combat.md). Learn on one replay and test on the others, or against another packet. If
it cannot be proved, write that down and do not show it.

## Review focus

Things that would bite a user and need a test: a replay whose items are unresolved, a game without a kill, a
recall cut short, a seek backwards, a window smaller than the layout.

## Build and check

PowerShell 7 on Windows. Everything temporary goes to E: or F:, never C:.

```powershell
# rofl.exe: see docs/BLOOD-USAGE.md#build. The viewer:
pwsh -File scripts/build-viewer.ps1 -Zstd <folder with zstd.lib>     # check, lint, test, build
E:\ROFL-X-Blood-work\viewer\rofl-viewer.exe REPLAY.rofl --at 1500 --bench 10   # closes itself, prints frame times
```

On the machine where this was made, more helpers lie in `E:\ROFL-X-Blood-work`, outside the repository:

| Path | What it is |
|---|---|
| `scratch\workers\worker-build.ps1 -Src <repo> -Name <x> -Test` | checks, tests and builds `rofl.exe` to `scratch\workers\<x>\build` |
| `scratch\workers\release\check-all.ps1 -Src <repo> -Exe <rofl.exe>` | every test, proof, fuzz and comparison, about 3 minutes |
| `scratch\workers\all\oldnew.py <rofl.exe>` | output of every command against v0.6.0 |
| `target\release\build\zstd-sys\aa87f6596a58d86b\out` | the folder with `zstd.lib` |
| `research\shotv.ps1`, `touch.ps1`, `close.ps1` | pictures of the viewer window, key and close tests, with time limits |
| `research\blood` | the source of Blood 0.0.28's `ui` package, with a README and examples |
| `fixtures`, `legacy` | private replays. Never commit them, their names, player names or match ids |

## Rules and lessons

- Blood only, with its official `ui` package. No art and no code from the game. Champion names as text are wanted.
- `rofl.exe` stays as it is: its commands must print the same bytes, and its build must not need the UI packages.
  That is why the viewer is staged by a script. A Blood package with its own `main` cannot be a library too.
- Files in `viewer/replay/` join the parser's namespace `replay` when the viewer is built.
- `v.canvas` paints only when `draw` runs. The timer in `shell` (`sh.every`) makes it run while playing.
- One canvas draws at most 256 strokes and 128 triangles.
- `Runner.close()` can block for ten seconds, so the program just ends.
- Test windows open on the owner's screen: say so and give every test a time limit.
- Sources to use: the Blood skill (`blood-0.0.28\share\blood\skill\SKILL.md`), `blood guide ui`, Context7 and the web for
  other libraries, the superpowers skills for planning, tests and checking before a claim.
- No release without the owner's word. Every release needs the full benchmark on a quiet PC first.
