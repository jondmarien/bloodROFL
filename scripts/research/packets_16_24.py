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
CLOSE, LEAD = 1.0, 0.4  # a shape is named if it is nearer than CLOSE and the next class is LEAD further away
NEAR = 0.05      # seconds between a block and the moment it belongs to
CATALOG = Path(__file__).parents[2] / "docs" / "FIELDS.md"
FOUNTAIN = ((400, 420), (14340, 14390))

# What the other studies of 16.24 settled: meaning and study, all checked against a known answer.
KNOWN = {
    197: ("Champion death, with the killer", "deaths"), 958: ("Kills, deaths and assists of a champion so far", "score"),
    111: ("Respawn", "score"), 1228: ("Death timer", "score"),
    494: ("Becomes visible to the other team", "vision"), 1160: ("Is no longer visible", "vision"),
    666: ("Movement", "positions"), 1248: ("Creates pets, wards, plants, traps and helpers", "wards"),
    1225: ("Creates lane minions", "units"), 627: ("Creates neutral monsters", "units"), 612: ("Unit removed", "units"),
    1137: ("Unit dies, with the killer", "objectives"), 759: ("Dragon taken", "objectives"),
    1015: ("Turret falls", "objectives"), 969: ("Inhibitor or nexus falls", "objectives"),
    204: ("Level-up", "economy"), 1288: ("Item bought or granted", "economy"), 225: ("Item removed", "economy"),
    252: ("Item slots swapped", "economy"), 937: ("Item used. Last byte `d0`: recall started", "economy"), 417: ("Inventory set", "economy"),
    1268: ("Damage", "combat"), 901: ("Spell cast", "combat"),
    693: ("Health and other changing values of units", "health"),
    448: ("Missile of a spell", "missiles"), 95: ("Missile launched", "missiles"), 411: ("Missile launched, its id again", "missiles"),
    503: ("Missile stops", "missiles"), 562: ("Missile ends", "missiles"), 1021: ("Missile touches a unit", "missiles"),
    531: ("Missile gets a new place and speed", "missiles"),
    1131: ("Basic attack", "missiles"), 1266: ("Basic attack", "missiles"), 680: ("Basic attack", "missiles"),
    311: ("Buff added", "buffs"), 1127: ("Buff removed", "buffs"), 587: ("Buff gets a new end", "buffs"),
    601: ("Buff gets a new end", "buffs"), 1259: ("Stacks of a buff", "buffs"),
    1004: ("Ping or other announcement", "pings"), 398: ("Several things. Last byte `6b`: recall finished", "recalls"),
}
EVENTS, KINDS = 1104, {0x72: "ASSISTS", 0x1a: "NUM_DEATHS", 0xa6: "CHAMPIONS_KILLED", 0x89: "DOUBLE_KILLS", 0x63: "TRIPLE_KILLS", 0x2c: "RIFT_HERALD_KILLS"}
MEASURED = {EVENTS: "Event feed. Byte 1 is the type: `72` assist, `1a` death, `a6` kill, `89` double kill, `63` triple kill, `2c` Rift Herald taken"}
# The same classes on 16.9, to grade the comparison of shapes.
SAME = {472: 197, 1068: 494, 920: 1160, 916: 666, 214: 1248, 64: 204, 306: 1288, 1045: 225, 378: 252, 1196: 937, 652: 1268, 985: 901, 296: 111}


def load(path):
    """Everything about one replay that needs no payload, plus what the known events need."""
    game = moving.load(path)
    if not game:
        return None
    data = rofl.read(path)
    start, end, _, meta = rofl.envelope(data)
    base, kinds, keys = game["base"], {}, Counter()
    spawns, feed = [], Counter()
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
            if b.packet == EVENTS and b.length > 1:
                feed[body[b.start + 1], b.param - base] += 1
            if b.packet == units.SPAWN:
                spawns.append((b.time, b.param, body[b.start:b.start + b.length]))
    game |= dict(kinds=kinds, keys=keys, spawns=spawns, feed=feed, players=json.loads(meta["statsJson"]))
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


def rhythm(games, packet):
    """The usual time between two moments of a type, if there is one."""
    gaps = Counter()
    for g in games:
        if k := g["kinds"].get(packet):
            when = sorted({round(t, 2) for t in k["times"]})
            gaps.update(round(b - a, 1) for a, b in zip(when, when[1:]))
    if sum(gaps.values()) >= 100:
        gap, n = gaps.most_common(1)[0]
        if gap >= .1 and n > .6 * sum(gaps.values()):
            return f"every {gap:g} s"


def fires(games, found, packet):
    """When a type comes, in words. Only what is far above chance is said."""
    rows = []
    for name in {n for f in found for p, n in f if p == packet}:
        hits, chance, blocks, met, all_of = map(sum, zip(*(f[packet, name] for f in found if (packet, name) in f)))
        if blocks >= 8 and hits >= .6 * blocks and hits > 3 * chance / 2 and chance / 2 < .3 * blocks:
            rows.append((hits / blocks, met / all_of if all_of else 0, name))
    rows.sort(reverse=True)
    out = [f"{name} {hit:.0%}" + (f", at {met:.0%} of them" if met >= .2 else "") for hit, met, name in rows[:2]]
    ks = [g["kinds"][packet] for g in games if packet in g["kinds"]]
    if len(ks) < len(games):
        out.append(f"in {len(ks)} of {len(games)} replays")
    if all(max(k["times"]) < 20 for k in ks):
        out.append("only in the first 20 s")
    elif beat := rhythm(games, packet):
        out.append(beat)
    return "; ".join(out)


def whom(k):
    """What the param is."""
    champions, unit, zero = sum(k["slots"]), k["unit"], k["zero"]
    n = champions + unit + zero
    names = [(champions, "champion"), (unit, "other unit"), (zero, "none")]
    return " or ".join(f"{name} {min(c / n, .99):.0%}" if c < n else name for c, name in sorted(names, reverse=True) if c >= .01 * n)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--table", type=Path, help="write the table as Markdown")
    args = parser.parse_args()
    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        if len(games) != args.expect:
            sys.exit(f"16.24 replays: {len(games)} of {args.expect}")
        low, _ = moving.solve([moving.lives(g) for g in games])
        found = list(pool.map(partial(together, steps=bytes(low[b] for b in range(256))), games))

    whole = {}
    for g in games:
        for packet, k in g["kinds"].items():
            w = whole.setdefault(packet, dict(n=0, bytes=0, sizes=Counter(), slots=[0] * 10, zero=0, unit=0, key=0))
            for part in ("n", "bytes", "zero", "unit"):
                w[part] += k[part]
            w["sizes"] += k["sizes"]
            w["slots"] = [a + b for a, b in zip(w["slots"], k["slots"])]
        for packet, n in g["keys"].items():
            if packet in whole:
                whole[packet]["key"] += n
    blocks, size = sum(w["n"] for w in whole.values()), sum(w["bytes"] for w in whole.values())
    print(f"packet types: {len(whole)}, blocks: {blocks:,}, payload bytes: {size:,}")

    bad = 0
    for kind, field in KINDS.items():
        right = sum(g["feed"][kind, s] == int(p[field]) for g in games for s, p in enumerate(g["players"]))
        print(f"packet {EVENTS} type {kind:02x} equals {field}: {right} of {10 * len(games)} players, {sum(n for g in games for (k, _), n in g['feed'].items() if k == kind)} blocks")
        bad += right != 10 * len(games)
    counts, fields = same_counts(games)
    print(f"types whose count per champion equals one of {fields} fields or a sum of two:", {p: f[0] for p, f in sorted(counts.items())})

    old = catalog()
    old_blocks = sum(c[2] for c in old)
    shape = {p: (w["n"], min(w["sizes"]), max(w["sizes"]), w["zero"] == w["n"]) for p, w in whole.items()}
    near = {p: sorted((like(s, c, blocks, old_blocks), c[0], c[1]) for c in old) for p, s in shape.items()}
    ranks = [[c[1] for c in near[new]].index(was) + 1 for was, new in SAME.items()]
    print(f"16.9 comparison: the true class comes first for {ranks.count(1)} of {len(ranks)} known types, among three for {sum(r <= 3 for r in ranks)}")
    back = {c[0]: min((like(s, c, blocks, old_blocks), p) for p, s in shape.items())[1] for c in old}
    close = [p for p, r in near.items() if r[0][0] < CLOSE and r[1][0] - r[0][0] >= LEAD and back[r[0][1]] == p]
    right = [near[new][0][1] == was for was, new in SAME.items() if new in close]
    print(f"clear matches: {len(close)} types, right for {sum(right)} of {len(right)} known ones")

    lines, grades = [], Counter()
    for packet, w in sorted(whole.items(), key=lambda x: -x[1]["n"]):
        if packet in KNOWN:
            meaning, grade = f"{KNOWN[packet][0]} ([study](16.24-{KNOWN[packet][1]}.md))", "checked"
        elif packet in MEASURED:
            meaning, grade = MEASURED[packet], "measured"
        elif packet in counts:
            meaning, grade = f"Comes as often as `{counts[packet][0]}` counts", "measured"
        elif packet in close and not near[packet][0][2].startswith("no class"):
            meaning, grade = f"Shaped like `{near[packet][0][2]}`", "hypothesis"
        else:
            meaning, grade = "", ""
        grades[grade or "nothing said"] += 1
        a, b = min(w["sizes"]), max(w["sizes"])
        share = lambda part, of: f"{part / of:.2%}" if part / of >= .0001 else "<0.01%"
        lines.append(f"| {packet} | {share(w['n'], blocks)} | {share(w['bytes'], size)} | {whom(w)} | {a if a == b else f'{a}-{b}'} | {'yes' if w['key'] else ''} | {fires(games, found, packet)} | {meaning} | {grade} |")
    print("graded:", dict(grades))
    head = "| Id | Blocks | Bytes | Param | Length | In keyframes | When | Meaning | Grade |\n|---:|---:|---:|---|---|---|---|---|---|"
    if args.table:
        args.table.write_text("\n".join([head, *lines]) + "\n", encoding="utf-8", newline="\n")
    else:
        print("\n" + "\n".join([head, *lines]))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()