"""Prove the 16.24 recalls from replay files alone, then compare rofl.exe.

A recall shows in the positions as a jump to the own fountain after eight seconds of
standing still. The bytes that mark its start and its end are chosen from half of the
replays and tested on the other half. The length of the channel, the place and the
short recall that Baron gives then test the result. Prints totals only, never player
names. Needs Python 3.14+, no packages. Findings: docs/research/16.24-recalls.md

    python -I scripts/research/recalls_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
import json
from math import floor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import objectives_16_24 as taken
import packets_16_24 as survey
import positions_16_24 as moving
import rofl_16_24 as rofl

USE, EFFECT, BASE = 937, 398, 0x40000151
START, FINISH = (USE, "from end", 0, 0xd0), (EFFECT, "from end", 0, 0x6b)
CHANNELS = 8.0, 4.0  # seconds, the second with the gift of Baron
SLACK, HOME = 0.1, 1200


def load(path):
    game = moving.load(path)
    if not game:
        return None
    data = rofl.read(path)
    start, end, _, meta = rofl.envelope(data)
    game |= dict(blocks=[], monsters=[])
    died = {}
    for rec in rofl.records(data, start, end):
        if rec.tag == 1:
            body = rofl.inflate(rec)
            game["blocks"] += [(b.time, b.packet, b.param - game["base"], body[b.start:b.start + b.length])
                               for b in rofl.blocks(body) if b.packet in (USE, EFFECT) and 0 <= b.param - game["base"] < 10]
            for b in rofl.blocks(body):
                if b.packet == taken.DIES:
                    died.setdefault(taken.ms(b.time), set()).add(taken.killer(body[b.start:b.start + b.length]))
                elif b.packet == taken.EPIC and b.length > 60:
                    game["monsters"].append((b.time, taken.MONSTERS.get(body[b.start + 20:b.start + 25].hex())))
    # The time, the monster and the team that took it, if only champions of one team killed something then.
    game["monsters"] = [(t, name, teams.pop()) for t, name in game["monsters"]
                        if len(teams := {s > 4 for s in died.get(taken.ms(t), ()) if s is not None}) == 1]
    return game


def trace(steps, game):
    """Champion paths, and the time a living champion stood still before it was at its fountain."""
    paths = moving.follow(steps, game)[5]
    dead = [[t for t, s in game["deaths"] if s == slot] for slot in range(10)]
    del game["moves"], game["spans"]
    windows = [[w for w in survey.jumps(paths[s], s, dead[s]) if w[0] > 20] for s in range(10)]
    return game | dict(paths=paths, windows=windows, dead=dead)


def marks(packet, raw):
    for i, b in enumerate(raw[:16]):
        yield packet, "from start", i, b
    for i, b in enumerate(raw[::-1][:12]):
        yield packet, "from end", i, b


def choose(games):
    """For each packet, the byte that is most often inside such a time and misses the fewest of them."""
    inside, blocks, covered = Counter(), Counter(), defaultdict(set)
    for n, g in enumerate(games):
        for time, packet, slot, raw in g["blocks"]:
            hit = next((i for i, (a, b) in enumerate(g["windows"][slot]) if a - .3 <= time <= b + .1), None)
            for m in marks(packet, raw):
                blocks[m] += 1
                if hit is not None:
                    inside[m] += 1
                    covered[m].add((n, slot, hit))
    total = sum(len(w) for g in games for w in g["windows"])
    score = {m: 2 / (blocks[m] / inside[m] + total / len(covered[m])) for m in inside}
    return {packet: max(v for m, v in score.items() if m[0] == packet) for packet in (USE, EFFECT)}, score, {m: (inside[m], blocks[m], len(covered[m]), total) for m in inside}


def times(game, mark):
    out = [[] for _ in range(10)]
    for time, packet, slot, raw in game["blocks"]:
        if packet == mark[0] and mark in marks(packet, raw):
            out[slot].append(time)
    return out


def recalls(game):
    """[(slot, start, finish or None)] in order of the start, and the finishes that belong to none."""
    out, loose = [], []
    for slot, (starts, ends) in enumerate(zip(times(game, START), times(game, FINISH))):
        done = {}
        for t in ends:
            a = max((a for a in starts if a <= t), default=None)
            if a is not None and any(abs(t - a - c) <= SLACK for c in CHANNELS):
                done[a] = t
            else:
                loose.append((slot, t))
        out += [(slot, a, done.get(a)) for a in starts]
    return sorted(out, key=lambda r: (r[1], r[0])), loose


def lands(game, slot, time):
    """Distance from the own fountain at the first update after `time`, or None if there is none."""
    after = next((u for u in game["paths"][slot] if u[0] >= time - .01), None)
    return moving.apart(after[2][0], survey.FOUNTAIN[slot > 4]) if after else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    bad = []

    def check(name, got, want):
        print(f"{name}: {got:,} of {want:,}", flush=True)
        if got != want:
            bad.append(name)

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        low, _ = moving.solve([moving.lives(g) for g in games])
        other = [g["path"] for g in games if g["base"] != BASE]
        games = list(pool.map(partial(trace, bytes(low[b] for b in range(256))), [g for g in games if g["base"] == BASE]))
    print("replays with other champion ids, left out:", len(other))

    spans = sorted(b - a for g in games for w in g["windows"] for a, b in w)
    print(f"jumps of a living champion to its fountain: {len(spans)}, after standing still for",
          ", ".join(f"{q:.0%} {spans[int(len(spans) * q)]:.1f} s" for q in (.25, .5, .75)))
    for part in (0, 1):
        most, score, _ = choose(games[part::2])
        _, _, tested = choose(games[1 - part::2])
        for name, mark in (("start", START), ("finish", FINISH)):
            # Other places of the same payload can say the same but for a block or two.
            check(f"half {part + 1} alone finds no better byte for the {name}", int(score.get(mark, 0) > .995 * most[mark[0]]), 1)
            inside, blocks, covered, total = tested[mark]
            print(f"  other half: {inside} of {blocks} blocks before such a jump, {covered} of {total} jumps have one")

    found = [(g, *recalls(g)) for g in games]
    rows = [(g, *r) for g, all_of, _ in found for r in all_of]
    done = [r for r in rows if r[3] is not None]
    loose = [len(l) for *_, l in found]
    gaps = Counter(min(CHANNELS, key=lambda c: abs(b - a - c)) for _, _, a, b in done)
    off = max(min(abs(b - a - c) for c in CHANNELS) for _, _, a, b in done)
    print(f"\nrecalls started: {len(rows)}, finished: {len(done)}, after {dict(gaps)} seconds, at most {off * 1000:.0f} ms off")
    print("finishes that follow no start by one of these times:", sum(loose), "at most", max(loose), "in a replay")
    away = [lands(g, s, t) for g, l in ((g, l) for g, _, l in found) for s, t in l]
    print("  of these at the own fountain:", sum(d is not None and d < HOME for d in away))
    landed = [d for g, s, _, b in done if (d := lands(g, s, b)) is not None]
    check("finished recalls whose next update is at the own fountain", sum(d < HOME for d in landed), len(landed))
    still = sum(all(moving.apart(moving.walk(u, b), u[2][0]) < 30 for u in g["paths"][s] if a + .2 < u[0] < b - .1) for g, s, a, b in done)
    check("stood still from start to finish", still, len(done))
    def after(g, s, start, name, within, alive):
        """Whether the own team took this monster at most so long before, and the champion has not died since."""
        return any(n == name and side == (s > 4) and 0 <= start - t <= within and not (alive and any(t < d < start for d in g["dead"][s])) for t, n, side in g["monsters"])
    for seconds, pick in ((4, lambda d: d < 6), (8, lambda d: d >= 6)):
        some = [(g, s, a) for g, s, a, b in done if pick(b - a)]
        print(f"recalls of {seconds} s: {len(some)}, at most 185 s after an own Baron and alive since: {sum(after(*r, 'SRU_Baron', 185, True) for r in some)}")
        rest = [r for r in some if not after(*r, "SRU_Baron", 1e9, False)]
        print(f"  with no own Baron before: {len(rest)}, of these at most 434 s after an own Rift Herald: {sum(after(*r, 'SRU_RiftHerald', 434, False) for r in rest)}")
    why = Counter()
    for g, s, a, b in rows:
        if b is None:
            limit = a + 8.1
            why["moved" if any(a + .1 < u[0] < limit and moving.apart(u[2][0], u[2][-1]) > 10 for u in g["paths"][s]) else
                "died" if any(a < t < limit for t in g["dead"][s]) else
                "started again" if any(r[1] is s and a < r[2] < limit and r[0] is g for r in rows) else
                "game over" if g["end"] / 1000 < limit else "unknown"] += 1
    print("not finished, within 8 seconds:", dict(why.most_common()))

    if args.exe:
        def run(path):
            return rofl.ask(args.exe, "recalls", path)
        ms = lambda t: None if t is None else floor(t * 1000 + 0.5)
        with ThreadPoolExecutor(3) as pool:
            got, rest = list(pool.map(run, [g["path"] for g in games])), list(pool.map(run, other))
        want = [[dict(slot=s, startedMs=ms(a), finishedMs=ms(b)) for s, a, b in all_of] for _, all_of, _ in found]
        check("rofl.exe recalls equal to these", sum(r["timeline"] == "ok" and r["recalls"] == w for r, w in zip(got, want)), len(games))
        check("replays with other champion ids refused", sum(r["timeline"] == "unverified" and r["recalls"] is None for r in rest), len(other))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
