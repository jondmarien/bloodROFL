# Handoff: after the match viewer

For the next agent or human. The work of [pull request 1](https://github.com/jondmarien/bloodROFL/pull/1) (branch
`viewer`) is done and merged. This file says what is left before a release. Update it with every finished step, and
delete it when the list is empty.

## Next steps

| # | Step | State |
|---|---|---|
| 1 | Go through the review by Devin on the pull request | done, all six findings were right and are fixed |
| 2 | Merge into `main` | done with this file |
| 3 | Benchmark the next release, `paths` included, and add it to the speed section of the README | open |
| 4 | Publish the release | waits for the owner |

**3. Benchmark.** Every release needs one before it is published, on a quiet PC with nothing else running, with
the exact program that ships. If something disturbed it, repeat it once and keep both.

- `paths` is new and has never been measured. `scripts/bench/commands.py` already runs it.
- Follow [the release benchmarks](docs/benchmarks/releases.md) and add a column there, then update the README.
- Look for a slowdown of `health`, `casts`, `economy` and `all` against v0.6.1. The parser now also reads shields and the
  aim of casts there, and nobody has timed that.

**4. Release.** The version is not decided. Ask the owner whether the viewer goes into the ZIP: it is not in a
release so far, and the README says so. If it does, its packages need their place in `THIRD-PARTY-NOTICES.md`. The notes must say that the
programs are unsigned, run at your own risk, and can be built from source.

## What was checked

- 27 viewer tests, 40 of 40 checks of `rofl.exe`, and 474 of 474 outputs the same as in v0.6.0.
- 9 of the 10 replays of 16.24 play with nothing refused. The tenth is a game mode that the viewer refuses.
- A made-up replay with a damaged health packet plays without health, and one with damaged movement is refused.
- A test that takes a picture of an idle window and closes it at once waits three seconds or more. Without the picture
  it closes in 0.2 seconds.
- The owner opened a replay with the Open button. On their PC the file manager RustyFiles replaces the Windows dialog, so
  a test that looks for a window of the viewer finds none. The dialog of Windows itself has not been tried.

## Ideas, not asked for

Names of spells beside their lines, shields and aims as commands of `rofl.exe`, pings, vision and damage per fight in the
viewer, and research on buffs (packets 587, 311, 1127 and 1259) and missiles (1021, 562 and 1099).

## Where things are

| Path | What it is |
|---|---|
| `viewer/main.blood`, `viewer/review.blood` | The window: the map, and what is beside it |
| `viewer/replay/` | The match as the viewer needs it. Its files join the parser when the viewer is built |
| `viewer/items.blood` | Item names, made by `scripts/item-names.py` |
| `blood/aim.blood`, `blood/health.blood` | Aim of casts, and health with shields |
| `docs/research/` | A study for each decoded part, with the script that proves it |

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
- The commands of `rofl.exe` must keep printing the same bytes, and its build must not need the UI packages.
  That is why the viewer is staged by a script. A Blood package with its own `main` cannot be a library too.
- Files in `viewer/replay/` join the parser's namespace `replay` when the viewer is built.
- `v.canvas` paints only when `draw` runs. The timer in `shell` (`sh.every`) makes it run while playing.
- One canvas draws at most 256 strokes and 128 triangles.
- `Runner.close()` can block for ten seconds, so the program just ends.
- Test windows open on the owner's screen: say so and give every test a time limit.
- Sources to use: the Blood skill (`blood-0.0.28\share\blood\skill\SKILL.md`), `blood guide ui`, Context7 and the web for
  other libraries, the superpowers skills for planning, tests and checking before a claim.
- No release without the owner's word. Every release needs the full benchmark on a quiet PC first.
