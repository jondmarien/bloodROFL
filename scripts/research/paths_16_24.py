"""Prove that packet 666 moves every unit on 16.24, not only champions, and compare rofl.exe.

The byte table is solved from champions alone, as in positions_16_24.py. Lane minions, monsters
and their deaths come from other packets, so whether their paths fit together tests it anew.
Prints totals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-paths.md

    python -I scripts/research/paths_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import floor
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import objectives_16_24 as taken
import positions_16_24 as moving
import rofl_16_24 as rofl

LANES = {0xd9: (100, "top"), 0xf3: (100, "mid"), 0x23: (100, "bot"), 0xd7: (200, "mid"), 0xbb: (200, "bot")}  # The units study. Any other is red top.
KINDS = {0x40: "melee", 0x07: "caster", 0x5d: "siege"}  # Any other is super.
BASES = {100: (1100, 1100), 200: (13800, 13800)}


SMALLEST = "SRU_KrugMiniMini"


def ms(time):
    return floor(time * 1000 + 0.5)


def trails(steps, exe, game):
    """Every step of champions, lane minions and monsters, how well they fit, and the same from rofl.exe."""
    made = {game["base"] + s: ("champion", 0.0, None) for s in range(10)}
    for time, unit, raw in game["live"][taken.MINION]:
        made[unit] = "minion", time, LANES.get(raw[4], (200, "top"))
    for time, unit, _ in game["live"][taken.CREATED]:
        made[unit] = "monster", time, None
    died = {}
    for time, unit, raw in game["live"][taken.DIES]:
        if len(raw) > 6:
            died.setdefault(unit, time)
    paths = defaultdict(list)
    for time, raw in game["moves"]:
        (_, units), = moving.readings(raw, steps)
        for unit, speed, points in units:
            if unit in made and points:
                paths[unit].append((time, speed, points))
    count, miss, late, apart, home = Counter(), defaultdict(list), defaultdict(list), [], 0
    for unit, (kind, born, lane) in made.items():
        path = paths[unit]
        count[kind] += 1
        count[kind, "moves"] += bool(path)
        count[kind, "steps"] += len(path)
        count[kind, "in time"] += sum(born - 0.001 <= t <= died.get(unit, 1e9) + 0.001 for t, *_ in path) if kind != "champion" else len(path)
        if kind != "champion":
            miss[kind] += [moving.apart(moving.walk(a, b[0]), b[2][0]) for a, b in zip(path, path[1:])]
            late[kind] += [path[0][0] - born] if path else []
        if kind == "minion" and path:
            home += min(BASES, key=lambda t: moving.apart(path[0][2][0], BASES[t])) == lane[0]
    # A minion that dies fights an enemy unit, so an enemy minion or champion should stand near.
    crowd = [(born, died.get(u, 1e9), lane[0], paths[u]) for u, (k, born, lane) in made.items() if k == "minion" and paths[u]]
    crowd += [(0, 1e9, 100 + 100 * (s > 4), paths[game["base"] + s]) for s in range(10) if paths[game["base"] + s]]
    clocks = [[t for t, *_ in p] for *_, p in crowd]

    def spot(i, time):
        at = bisect_right(clocks[i], time) - 1
        return moving.walk(crowd[i][3][at], time) if at >= 0 else None
    for i, (_, end, team, _) in enumerate(crowd[:-10]):
        if end < 1e9 and i % 10 == 0:
            here = spot(i, end - 0.05)
            near = [moving.apart(here, p) for j, (b, e, t, _) in enumerate(crowd) if t != team and b < end - 0.05 < e and (p := spot(j, end - 0.05))]
            apart += [min(near)] if here and near else []
    same = None
    if exe:
        got = rofl.ask(exe, "paths", game["path"])
        # Pets and the smallest Krugs are created by another packet, which gives their place. The
        # units study reads it, and rofl.exe units lists it.
        rows = [u for u in got["units"] if u["kind"] != "pet" and u["name"] != SMALLEST]
        spots = defaultdict(list)
        for u in rofl.ask(exe, "units", game["path"])["units"]:
            spots[u["kind"], u["spawnedMs"]].append((u["x"], u["z"]))
        for u in got["units"]:
            if u["kind"] == "pet" or u["name"] == SMALLEST:
                kind = "smallest Krug" if u["name"] == SMALLEST else "pet"
                count[kind] += 1
                if u["path"]:
                    count[kind, "moves"] += 1
                    count[kind, "near"] += any(moving.apart(u["path"][0][2:4], p) < 1000 for p in spots[u["name"], u["bornMs"]])
        want = []
        for unit, (kind, born, lane) in made.items():
            want.append([kind, ms(born), ms(died[unit]) if kind != "champion" and unit in died else None,
                         [[ms(t), floor(s * 10 + 0.5) / 10, *(c for p in points for c in p)] for t, s, points in paths[unit]]])
        same = got["timeline"] == "ok" and [[u["kind"], u["bornMs"], u["goneMs"], u["path"]] for u in rows] == want
    return count, miss, late, apart, home, same


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    bad = []

    def check(name, got, want):
        print(f"{name}: {got:,} of {want:,}")
        if got != want:
            bad.append(name)

    with ProcessPoolExecutor(5) as pool:
        every = [g for g in pool.map(taken.load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(every), args.expect)
        low, _ = moving.solve([moving.lives(g) for g in every])
        check("table entries solved from champions", len(low), 256)
        games = [g for g in every if g["base"] == taken.BASE]
        results = list(pool.map(partial(trails, bytes(low[b] for b in range(256)), args.exe), games))
    count = sum((r[0] for r in results), Counter())
    share = lambda v, q: v[min(len(v) - 1, int(len(v) * q))]
    for kind in ("minion", "monster"):
        print(f"\n{kind}s")
        check("units with at least one path", count[kind, "moves"], count[kind])
        print(f"steps: {count[kind, 'steps']:,}, of these between birth and death: {count[kind, 'in time']:,}")
        for name, at in (("next step starts this far from where the last path leads", 1), ("seconds from birth to the first step", 2)):
            v = sorted(x for r in results for x in r[at][kind])
            print(f"{name}:", ", ".join(f"{q:.0%} {share(v, q):.1f}" for q in (0.5, 0.9, 0.95, 0.99)))
    check("minions whose first step is on the side of their team", sum(r[4] for r in results), count["minion", "moves"])
    v = sorted(x for r in results for x in r[3])
    print(f"nearest enemy minion or champion at the death of {len(v):,} minions:", ", ".join(f"{q:.0%} {share(v, q):.0f}" for q in (0.5, 0.9, 0.95)))
    if args.exe:
        for kind in ("smallest Krug", "pet"):
            print(f"{kind}s: {count[kind]:,}, with a path {count[kind, 'moves']:,}, first step within 1,000 of the place in the packet that creates them {count[kind, 'near']:,}")
        if count["smallest Krug", "moves"] != count["smallest Krug"]:
            bad.append("smallest Krugs")
        check("rofl.exe paths equal to these", sum(r[5] for r in results), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()