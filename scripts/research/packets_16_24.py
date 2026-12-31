"""Survey every 16.24 packet type and print a table of what each one may be.

Nothing here decodes a payload. Each type is measured from outside: how often it
comes, for whom, how long it is, whether its count per champion equals a field of the
scoreboard, and whether it comes at the moment of something known. Shapes are compared
with the 16.9 catalog, and that comparison is graded on classes whose answer is known.
Prints packet ids and totals only, never player names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-packets.md

    python -I scripts/research/packets_16_24.py DIR [DIR ...] --expect 10 [--table FILE]
"""
import argparse
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import combinations
import json
from math import log
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl
import wards_16_24 as units

MANY = 60000     # times are not kept for a type with more blocks than this in one replay
NEAR = 0.05      # seconds between a block and the moment it belongs to
CATALOG = Path(__file__).parents[2] / "docs" / "FIELDS.md"
FOUNTAIN = ((400, 420), (14340, 14390))

# What other studies of 16.24 settled: id, meaning, file.
KNOWN = {
    197: ("champion death with killer", "deaths"), 958: ("score of kills, deaths and assists", "deaths"),
    494: ("seen by the other team", "vision"), 1160: ("no longer seen", "vision"), 666: ("movement", "positions"),
    1248: ("unit created, with name, owner and place", "wards"), 1004: ("ping", "pings"),
}
# The same classes on 16.9, to grade the comparison of shapes.
SAME = {472: 197, 1068: 494, 920: 1160, 916: 666, 214: 1248, 64: 204, 306: 1288, 1045: 225, 378: 252, 1196: 937, 652: 1268, 985: 901, 296: 111}


def load(path):
    """Everything about one replay that needs no payload, plus what the known events need."""
    game = moving.load(path)
    if not game:
        return None
    data = path.read_bytes()
    start, end, _, meta = rofl.envelope(data)
    base, kinds, keys = game["base"], {}, Counter()
    spawns = []
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if rec.tag == 2:
                keys[b.packet] += 1
                continue
            k = kinds.get(b.packet)
            if k is None:
                k = kinds[b.packet] = dict(n=0, bytes=0, sizes=Counter(), slots=[0] * 10, zero=0, unit=0, times=array("f"), params=array("I"))
            k["n"] += 1
            k["bytes"] += b.length
            k["sizes"][b.length] += 1
            if 0 <= b.param - base < 10:
                k["slots"][b.param - base] += 1
            elif b.param:
                k["unit"] += 1
            else:
                k["zero"] += 1
            if k["n"] <= MANY:
                k["times"].append(b.time)
                k["params"].append(b.param)
            if b.packet == units.SPAWN:
                spawns.append((b.time, b.param, body[b.start:b.start + b.length]))
    game |= dict(kinds=kinds, keys=keys, spawns=spawns, players=json.loads(meta["statsJson"]))
    return game


def jumps(path, slot, deaths):
    """Times at which a living champion is suddenly at its own fountain: recalls, mostly."""
    home, out = FOUNTAIN[slot > 4], []
    for a, b in zip(path, path[1:]):
        if moving.apart(b[2][0], home) < 1200 and moving.apart(moving.walk(a, b[0]), home) > 3000:
            if not any(a[0] - 1 < t <= b[0] for t in deaths):
                out.append((a[0], b[0]))
    return out


def moments(game, steps):
    """Known events as {name: [(time, champion slot or None)]}, and the life of every unit."""
    base = game["base"]
    paths = defaultdict(list)
    for time, raw in game["moves"]:
        found = moving.readings(raw, steps)
        for unit, speed, points in found[0][1] if len(found) == 1 else ():
            if points and 0 <= unit - base < 10:
                paths[unit - base].append((time, speed, points))
    dead = [[t for t, s in game["deaths"] if s == slot] for slot in range(10)]
    named = [(t, u, units.name_of(raw)) for t, u, raw in game["spawns"]]
    events = {
        "death": [(t, s) for t, s in game["deaths"]],
        "return home": [(b, s) for s in range(10) for _, b in jumps(paths[s], s, dead[s])],
        "ward placed": [(t, None) for t, _, n in named if n and n != units.REMAINS],
        "ward ended": [(t, None) for t, _, n in named if n == units.REMAINS],
        "unit created": [(t, None) for t, _, _ in named],
    }
    for name, packet in dict(respawn=111, level=204, buy=1288, cast=901).items():
        k = game["kinds"].get(packet)
        events[name] = [(t, p - base) for t, p in zip(k["times"], k["params"]) if 0 <= p - base < 10] if k else []
    return events


def touches(times, moments):
    """How many times have a moment within NEAR, both sorted."""
    hits = 0
    for t in times:
        i = bisect_left(moments, t - NEAR)
        hits += i < len(moments) and moments[i] <= t + NEAR
    return hits


def together(game, steps):
    """For each type and event: blocks at such a moment, blocks by chance, moments with a block."""
    events, base, out = moments(game, steps), game["base"], {}
    for packet, k in game["kinds"].items():
        if k["n"] > MANY:
            continue
        by = defaultdict(list)
        for t, p in zip(k["times"], k["params"]):
            by[p - base if 0 <= p - base < 10 else None].append(t)
        mine = any(s is not None for s in by)
        for name, all_of in events.items():
            row = [0, 0, 0, 0, 0]  # hits, hits by chance (two shifts), blocks, moments with a block, moments
            slots = {s for _, s in all_of}
            for slot, times in by.items():
                times.sort()
                when = sorted(t for t, s in all_of if s == slot or slot is None or s is None)
                row[0] += touches(times, when)
                row[1] += touches(times, [t + 9.7 for t in when]) + touches(times, [t - 13.3 for t in when])
                row[2] += len(times)
            for slot in slots:
                when = [t for t, s in all_of if s == slot]
                pool = sorted(t for s, ts in by.items() if s == slot or s is None or slot is None for t in ts) if mine or None in by else []
                row[3] += touches(when, pool)
                row[4] += len(when)
            out[packet, name] = row
    lives = {name: {p: t for t, p in zip(k["times"], k["params"])} for name, packet in (("unit dies", 1137), ("unit removed", 612))
             if (k := game["kinds"].get(packet))}
    for packet, k in game["kinds"].items():
        if k["n"] <= MANY and k["unit"]:
            born = [(t, game["spans"][p][0]) for t, p in zip(k["times"], k["params"]) if p in game["spans"] and not 0 <= p - base < 10]
            out[packet, "unit appears"] = [sum(abs(t - b) < NEAR for t, b in born), 0, len(born), 0, 0]
            for name, end in lives.items():
                rows = [(t, end[p]) for t, p in zip(k["times"], k["params"]) if p in end]
                out[packet, name] = [sum(abs(t - e) < NEAR for t, e in rows), 0, k["unit"], len({p for p in k["params"] if p in end}), len(end)]
    return out


def same_counts(games):
    """Types whose blocks per champion equal a scoreboard field, or the sum of two, for all players."""
    people = [p for g in games for p in g["players"]]
    fields = {f: [int(p[f]) for p in people] for f in people[0] if all(str(p.get(f, "")).isdigit() for p in people)}
    fields = {f: v for f, v in fields.items() if sum(v) >= 20 and len(set(v)) > 2}
    sums = defaultdict(list)
    for f, v in fields.items():
        sums[tuple(v)].append(f)
    for (f, v), (h, u) in combinations(fields.items(), 2):
        sums[tuple(a + b for a, b in zip(v, u))].append(f"{f} + {h}")
    out = {}
    for packet in {p for g in games for p in g["kinds"]}:
        got = tuple(n for g in games for n in (g["kinds"][packet]["slots"] if packet in g["kinds"] else [0] * 10))
        if got in sums:
            out[packet] = sums[got]
    return out, len(fields)


def catalog():
    """Shapes on 16.9: id, class, share of blocks, payload range and whether the sender is ever set."""
    out, text = [], CATALOG.read_text(encoding="utf-8")
    for part in text.split("\n## ")[1:]:
        head = re.match(r"(.+?) — netid (\d+)\n\n([\d,]+) blocks.*?Payload (\d+)–(\d+) bytes", part, re.S)
        if head:
            name, netid, n, low, high = head.groups()
            line = re.search(r"\| `\+0x00c` .*", part)
            out.append((int(netid), name.strip("*()` "), int(n.replace(",", "")), int(low), int(high), bool(line and "always 0" in line[0])))
    return out


def like(shape, old, total, old_total):
    """Distance between two shapes. Smaller is closer."""
    n, low, high, still = shape
    _, _, m, a, b, zero = old
    return abs(log((n / total) / (m / old_total))) + 2 * abs(log((low + 1) / (a + 1))) + abs(log((high + 1) / (b + 1))) + 2 * (still != zero)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--table", type=Path, help="write the table as Markdown")
    parser.add_argument("--save", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        if len(games) != args.expect:
            sys.exit(f"16.24 replays: {len(games)} of {args.expect}")
        low, _ = moving.solve([moving.lives(g) for g in games])
        found = list(pool.map(partial(together, steps=bytes(low[b] for b in range(256))), games))
    if args.save:
        import pickle
        for g in games:
            g.pop("moves"), g.pop("spawns")
        args.save.write_bytes(pickle.dumps((games, found)))


if __name__ == "__main__":
    main()
