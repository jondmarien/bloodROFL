# Vision and pings in the match viewer

A plan. Nothing here is built yet, and no code of it has been compiled.

**Vision comes first.** It answers the more useful question: was I seen before I died? It needs no
new packets, no new message and no new layout. Pings also change the event list, so they are the
larger step.

## What was measured

`rofl.exe` v0.7.0 on the ten 16.24 replays. One has other champion ids, and the viewer refuses it.
The numbers are from the other nine: 286 minutes, 20.6 to 45.8 each.

### Vision

| Fact | Value |
|---|---:|
| Windows per game | 667 to 1,519, median 1,025 |
| Windows per champion and game | 43 to 225, median 105 |
| Length of a window | median 4.5 s, a tenth below 0.5 s, a tenth above 21.9 s |
| Windows shorter than 0.1 s / 0.25 s / 1 s | 0.7% / 4.6% / 19%, and 11 of 9,586 have length 0 |
| Gaps between windows shorter than 0.25 s / 1 s | 8% / 30% |
| Changes on the map, all champions | 62 to 73 a minute |
| Share of its time alive that a champion is seen | 48%, from 15% to 68% |
| Seen at the moment of death (within 0.05 s) | 556 of 565 |
| Seconds seen in the last 10 before a death | median 9.7. All 10 in 269 of 565, under 5 in 32 |

### Pings

| Fact | Value |
|---|---:|
| Pings per game | 127 to 380, median 254 |
| Pings per minute | 5.2 to 10.0, on average 7.6 |
| Busiest 10 s / 60 s of a game | 10 to 14 / 16 to 33 |
| Within 3 s | 0.4 on average, at most 5 to 10, with a place 4 to 9 |
| Aimed at the ground / a unit / a champion | 1,626 / 361 / 196 |
| Without a place | 600 of 2,183, 27%. By game 23% to 31% |
| Of those: ground / unit / champion | 461 / 93 / 46 |
| The sender is dead or not yet placed on the map | 231 |
| Same sender, kind and target again within 2 s | 373 |
| Kills and objectives per game, for comparison | 48 to 134, median 95 |

No kind stands out: 17% to 31% of each have no place. Three kinds make up 61% of all pings:
`ON_MY_WAY` (524), `COMMAND` (430) and `ENEMY_MISSING` (375).

**The missing places are not random.** They come from 66 unsettled bytes of the coordinate table.
These hide fixed stripes of the map, 23% of each axis, in 123 strips up to 448 units wide. A ping
in a stripe never has a place. An empty part of the map therefore proves nothing.

**Can a ping without a place stand at its target?** Only if the target is a champion. 45 of those
46 targets are on the map. Where both are known (150 pings), the click is 69 units from the
champion at the median, 90% are within 200 and 97% within 300. That is 15 points on a map 750 wide,
about the ring of a champion. This is honest if the mark hangs on the champion and not on a spot.
It helps 2% of all pings. The other 554 stay off the map: nothing names a unit that is not a
champion, and the sender is no stand-in, as it is 2,157 units from its ping at the median.

## Feature 1: vision

**What the player sees.** A champion the enemy sees is a full disc, as today. One the enemy does
not see is hollow. The side panel has one line for the selected champion:

- `Seen by the enemy, 8 of the last 10 s`
- `Not seen by the enemy, 3 of the last 10 s`
- `Hollow on the map: the enemy does not see it`, if no champion is selected

**Questions it answers.** Did they know I was there? Was the enemy jungler in view before the gank?

**Why this design.** Hollow or full is a shape, so it also works without telling colors apart. It
adds no ring to a champion that may have two. "Of the last 10 s" needs no rule for short gaps. "Seen
for 4 s" would start again after each of the 30% of gaps under a second. Ten seconds is also how far
a click on an event goes back.

The close alternative is to hide what one team does not see, as in the game. It needs a choice of
side and hides what a review looks for. Hollow champions tell the same.

### Data and code

| File | Change |
|---|---|
| `viewer/replay/film.blood` | `Film.seen: Vec<Vec<(f64, f64)>> = []`, by slot, from and to in seconds. The default keeps the tests compiling. `film()` calls `vision(s)` with the same `catch` as the others and pushes `"vision"` to `refused` |
| `viewer/replay/signals.blood`, new | `seen_by_enemy(report, end)`: milliseconds to seconds, drops windows of length 0, and turns an end at or after the match end into `NEVER` |
| `viewer/sight.blood`, new | `seen(f, slot, at) -> Option<bool>`, `seen_lately(f, slot, at) -> (f64, f64)` with seconds seen and seconds looked at, and `sight(f, picked, at, v)` for the line |
| `viewer/main.blood` | `heroes`: if `seen` is `.Some(false)`, a dark disc of radius 5 on the colored one. `draw`: one call of `sight` between `players` and `details` |

- Do not add `vision` to `PARTS`. `study` always collects its packets, as deaths need the same list.
- The build script copies both folders by wildcard and needs no change. It puts `viewer/replay` and
  `blood` into one folder, so **a file there must not be called `vision.blood` or `pings.blood`**. It
  would replace the parser's own.

### Edge cases

- **Spectator side.** There is none. Each champion is judged by the other team, so blue and red can
  both be hollow. The line says "the enemy", which means the enemy of that champion.
- **Dead.** A dead champion is not drawn and has no line. `seen_lately` starts at the last respawn,
  or at 0:00, because windows run on: dead champions count as seen 64% of the time. Below one
  second the line gives the state only.
- **Seeking back.** Everything is computed from the time alone. Nothing is kept between frames.
- **16x.** A frame of 4 ms is 64 ms of the match, so shorter windows may be skipped. Changes come about
  18 times a second then, spread over ten champions.
- **The last picture.** 70 of 90 champions have a window open there. Without the `NEVER` rule they
  would turn hollow.

### Tests

- `signals_tests.blood`: seconds, a dropped empty window, and an open window on the last frame.
- `sight_tests.blood`: seen at the start of a window and not at its end. Unknown if `seen` is empty.
  The last ten seconds over two windows, at 0:04, and after a respawn.
- The same file: `heroes` on a `ui.canvas.Ctx` with ten unseen champions emits ten strokes more than
  with ten seen ones, and `dropped()` is 0.
- `viewer_tests.blood`: draw all window sizes with windows of vision.

**Cost.** At most 10 more strokes on the canvas of the champions, which has up to 70 of 256 now. At most 225
windows are compared per champion and frame. No new layer. About 17 KB per game.

**Unknown.** What revealed a champion is not in the packets. "Seen" means what the server told the other team.
Wards and minions have no state, as nothing proves who they are. If `vision` is refused, all discs
are full as today, the note names it, and the line says `Not known whether the enemy saw it`.

## Feature 2: pings

**What the player sees.** A ring in the color of the sender's team, with a sign in it. It fades
over three seconds. The sender's name stands above it in small gray text. Four signs, all our own:

| Sign | Kinds | Strokes with the ring |
|---|---|---:|
| Arrowhead | `ON_MY_WAY`, `ASSIST_ME`, `ALL_IN`, `PUSH` | 3 |
| Cross | `RETREAT`, `GET_BACK` | 3 |
| Eye | `ENEMY_MISSING`, `ENEMY_VISION`, `NEED_VISION` | 4 |
| Dot | `COMMAND`, and a kind that is not known | 2 |

A ping on a champion without a place is the sign alone, without the ring, above that champion.

Above the event list a button says `Show 254 pings, 74 not on the map`. Pressed, the pings stand
between the kills in gray, for example `12:34  Ahri: on my way`, `12:36  Ahri: enemy missing, Zed`
or `12:40  Ahri: retreat, no place`. A click goes to ten seconds before. Repeats within 2 s are one
row, `x3`.

**Questions it answers.** Did somebody warn me? Did I warn them? What was called before the fight?

**Why this design.** With 0.4 pings at once and 9 at the most, the map has room, so it needs no
switch. The list does not: a median of about 200 rows of pings would join 95 kills and objectives,
and its 32 rows would cover three minutes instead of ten. Ten different signs would be hard to
learn, so the exact kind is text.

### Data and code

| File | Change |
|---|---|
| `viewer/replay/film.blood` | `Film.signals: Vec<Signal> = []`. `"pings"` joins `PARTS`, whose length grows by one, and `ask` sets `want_pings`. `film()` calls `pings(s)` with the usual `catch` |
| `viewer/replay/signals.blood` | `pub struct Signal { time: f64, slot: u64, kind: str, on: str, target: Option<u64>, place: Option<Point> }`, with an empty `kind` if unknown, and `signals(report)` |
| `viewer/calls.blood`, new | `said(kind) -> str`, `life(speed) -> f64`, `place_of(f, signal, at)`, `calls(f, at, speed, side, c)` for the map, `callers(...)` for the names, `entries(f, lines) -> Vec<Entry>` |
| `viewer/main.blood` | `Show.entries` and `Show.chatty: bool = false`, filled in `load`. `Msg.Chatty` turns the pings on and off and clears `held`. The `spells` canvas also runs `calls`. `callers` follows `names` |
| `viewer/review.blood` | `happenings` has the button as its first row, one list row less, and reads `Entry` when pings are on. It already gets a smaller height while a fight is shown |

- `Entry { time: f64, text: str, team: u64, event: Option<u64> }` is one row. Rows with an `event`
  send `Msg.Jump` as now, so the fight view keeps working. Ping rows send the existing `Msg.Seek`.
- `ask` ends in `_ => e.want_casts = true`. Without its own arm, `pings` would quietly read casts.
- `life` is 3 s up to 4x, 6 s at 8x and 12 s at 16x, so a ping lasts at least 0.75 s on the screen.
  Within 12 s there were 16 at the most.

### Edge cases

- **Spectator side.** The pings of both teams are shown, in their colors. In the game you only saw
  your own team's. The viewer does not know who you are.
- **Dead champions.** They ping too. Nothing is drawn at the sender, so this needs no rule. A
  target that is not on the map leaves the ping to the list.
- **Seeking back and moving targets.** The pings of a moment come from `at` alone, as for spells. With
  a place a ping stays there. Without one it follows the champion.
- **Narrow windows.** Below 1,150 there is no list, so pings without a place are not shown at all.
  The usage page says so.

### Tests

- `signals_tests.blood`: a ping with a place, without one, on a champion, on a unit and of unknown kind.
- `film_tests.blood`: "each part asks for its own packets" also covers `pings`, and that it asks for
  no casts.
- `calls_tests.blood`: every kind has words. `place_of` for a place, a living, a dead and no target.
  `life` at all five speeds. Nothing before the ping or after its life. Repeats merge at 1.9 s, not
  at 2.1 s or for another kind. Rows are in time order, and only events have an `event`.
- The same file: 12 spells and 16 eyes on one `Ctx` give `dropped()` 0.
- `viewer_tests.blood`: draw all sizes with the pings on and off, and with no pings at all.

**Cost.** Spells need up to 24 strokes now, as at most 12 casts fall within 0.8 s. With 16 pings at 16x the
canvas has up to 88 of 256. No new layer. The list draws one row less. At most 380 pings are compared
per frame. Names add 0.4 texts on average, and up to 16 at 16x. Reading stays one pass: `pings` and
`deaths` took 132 and 129 ms on one replay, so loading should hardly change.

**Unknown.**

- **Place.** The button counts what is not on the map, and the row says `no place`. The usage page
  says that the gaps are fixed stripes. More replays would settle more bytes.
- **Target.** A ping on a unit says `on a unit`, never which.
- **Kind.** The words come from the scoreboard fields, not from the game. What the game shows for
  `COMMAND`, or how `RETREAT` and `GET_BACK` differ there, was not studied. `COMMAND` is `pinged`.
- If `pings` is refused, the note names it, and the button and the signs are gone.

## Order of work

Each step builds, passes its tests and leaves a viewer that works.

1. Measure `--bench 20` at the busiest fight of one replay, at 1x. This is the number to compare with.
2. `Film.seen`, `seen_by_enemy` and the refusal, with tests. Nothing is visible yet.
3. Hollow champions. Check one death by eye against `rofl.exe vision`.
4. The line in the side panel, the usage page, a screenshot and `--bench` again.
5. `Film.signals`, the part `pings` and the refusal, with tests. Nothing is visible yet.
6. Rings and signs on the map, then those on a champion without a place.
7. Names of the senders. Drop this step if the map looks crowded in the busiest ten seconds.
8. The button and the rows. Check that the longest row fits into 290 points.
9. The usage page with the controls and limits, a screenshot and `--bench` again. A step is
   too slow if the p95 of the frame time grows by more than 0.5 ms.

## Open questions for the owner

1. **Should the list show pings from the start?** Recommended: no. They would outnumber kills and
   objectives by two to one, and the list is how you move through a match. One click shows them.
2. **Should the pings of both teams be shown?** Recommended: yes. Hiding one needs a choice of side,
   which the viewer does not have.
3. **May a ping without a place hang on the champion it was aimed at?** Recommended: yes, without the
   ring. It is 2% of all pings, so leaving it out costs little.
4. **Which words for the kinds?** Recommended: those of the scoreboard, until you compare a few with
   the game.
