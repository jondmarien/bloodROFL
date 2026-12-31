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
| 3 | Match model for the review tools: events, score, gold, levels, items, recalls | done |
| 4 | Recalling shown on the map and in the roster | done |
| 5 | Roster with level, KDA and CS; gold and items of the selected player | done |
| 6 | Clickable list of kills and objectives, follows the match | done |
| 7 | Gold graph, click or drag to seek | done |
| 8 | README, usage guide, all checks, push | done, but no picture: see below |
| 9 | Research: shields | **next** |
| 10 | Research: where a spell is aimed | open |
| 11 | Pull request to `main` (ask first), then a release only if the owner asks | open |

**Working on now:** step 9.

**Open from the finished steps**

- The "Open replay" dialog opens, seen by the owner. That a replay chosen there then plays is not confirmed yet. On
  the owner's PC the file manager RustyFiles replaces the Windows dialog and shows it from its own process, so a test
  that looks at the windows of the viewer finds nothing and the viewer seems to hang while it waits. It does not. The
  dialog of Windows itself has not been tried.
- The README has no picture. Every replay here is private, so a picture of one needs the owner's word.
- Checked after step 8: 19 viewer tests, every `rofl.exe` check, 474 of 474 outputs as before, and 9 of 10 replays
  of 16.24 played with nothing refused (the tenth is a game mode that cannot be shown).

**Where the review tools are:** `viewer/replay/review.blood` (the model, tests beside it), `viewer/review.blood` (what is
drawn beside the map), `viewer/items.blood` (names, made by `scripts/item-names.py`).

## Plan of the open steps

Test first in every step, run the checks below, commit, update this file, push the branch.

**9 and 10. Research:** see [what is known](docs/research/16.24-packets.md). Shields may be bit 3 in group 5 of
packet 693, see [health](docs/research/16.24-health.md). A cast (901) has a direction and a place, see
[casts](docs/research/16.24-combat.md). Learn on one replay and test on the others, or against another packet. If
it cannot be proved, write that down and do not show it.

## Review focus

Things that would bite a user. Each has a test: a replay whose items are unresolved, a game without a kill, a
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
| `research\shotv.ps1`, `touch.ps1`, `click.ps1`, `close.ps1` | pictures of the viewer window, key, click, wheel and close tests, with time limits |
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
