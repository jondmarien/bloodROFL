"""Prove the 16.24 pings from replay files alone, then compare rofl.exe.

One packet carries every ping. Its sender is learned from blocks that repeat the
sender in clear, and its kind from the scoreboard, in games other than the tested
ones. Places are learned from pings that stick to a champion or to a unit whose
place is known, and tested on games left out. The scoreboard that keyframes store
once a minute then tests who, what and when together. Prints totals and replay
ordinals only, never player names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-pings.md

    python -I scripts/research/pings_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from itertools import permutations
import json
from math import exp, floor, isfinite, log
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl
import wards_16_24 as units

PING, STATS, BASE = 1004, 539, 0x40000151
COUNTERS = dict(NEED_VISION=539, ENEMY_VISION=543, ALL_IN=555, PUSH=559, ENEMY_MISSING=563, ASSIST_ME=567, ON_MY_WAY=571, RETREAT=575, GET_BACK=579, COMMAND=587)
KINDS = "COMMAND ON_MY_WAY ENEMY_VISION ENEMY_MISSING RETREAT ASSIST_ME GET_BACK ALL_IN NEED_VISION PUSH".split()
TOPS = (0x44, 0x45, 0x46)
RING = 8.0  # see doubtful(), a log likelihood


class Ping:
    """Bit 3 of the first byte marks announcements that no scoreboard counts."""
    def __init__(self, time, param, raw):
        self.time, self.param, self.raw = time, param, raw
        self.counted = not raw[0] & 8
        self.kind = raw[-1] if raw[1] >> 1 & 7 else None
        self.ids = raw[10:len(raw) - (self.kind is not None)]
        self.aimed = raw[1] >> 4 & 7 != 2


def load(path):
    game = moving.load(path)
    if not game:
        return None
    data = path.read_bytes()
    start, end, _, meta = rofl.envelope(data)
    game |= dict(players=json.loads(meta["statsJson"]), spawns=[], pings=[], stats=[])
    for rec in rofl.records(data, start, end):
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if rec.tag == 1 and b.packet == units.SPAWN:
                game["spawns"].append((b.time, b.param, body[b.start:b.start + b.length]))
            elif rec.tag == 1 and b.packet == PING:
                game["pings"].append(Ping(b.time, b.param, body[b.start:b.start + b.length]))
            elif rec.tag != 1 and b.packet == STATS and 0 <= b.param - game["base"] < 10:
                game["stats"].append((b.time, b.param - game["base"], body[b.start:b.start + b.length]))
    return game

def spell(value):
    out = []
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return [*out, value]


def learn_senders(games):
    """Hidden to plain byte, from blocks without a target. Their param is the sender in clear."""
    seen = defaultdict(set)
    blocks = 0
    for g in games:
        for p in g["pings"]:
            if p.param and not p.aimed:
                plain = spell(p.param & 0x3fffffff)
                blocks += 1
                if len(plain) != len(p.ids):
                    seen[None] |= {0, 1}
                for h, b in zip(p.ids, plain):
                    seen[h].add(b)
    return seen, blocks


def learn_kinds(games, slot_of):
    """The kind byte whose count per player equals each scoreboard field."""
    got = defaultdict(Counter)
    for i, g in enumerate(games):
        for p in g["pings"]:
            if p.counted:
                got[p.kind][i, slot_of(p)] += 1
    table = {}
    for name in KINDS:
        want = {(i, s): n for i, g in enumerate(games) for s, p in enumerate(g["players"]) if (n := int(p[name + "_PINGS"]))}
        fit = [k for k, c in got.items() if dict(c) == want]
        if len(fit) == 1:
            table[fit[0]] = name
    return table


def spot(path, time):
    i = bisect_right(path, time, key=lambda u: u[0]) - 1
    return moving.walk(path[i], time) if i >= 0 else None


def tracks(table, game):
    """Path of every unit, and spawns whose unit reports an exact place within 0.4 s."""
    paths = defaultdict(list)
    for time, raw in game["moves"]:
        found = moving.readings(raw, table)
        for unit, speed, points in found[0][1] if len(found) == 1 else ():
            if points:
                paths[unit].append((time, speed, points))
    known = [(raw, *paths[unit][0][2][0]) for time, unit, raw in game["spawns"]
             if unit in paths and -0.05 <= paths[unit][0][0] - time <= 0.4]
    return known, dict(paths)


def stage(game, paths, floats):
    """Keep the champion paths, and for each ping on another unit where every unit alive stood then."""
    born = {}
    for time, unit, raw in game["spawns"]:
        at = units.place(floats, raw)
        if all(-200 < v < 15300 for v in at):
            born.setdefault(unit, (time, at))
    game["paths"] = [paths.get(game["base"] + s, []) for s in range(10)]
    for p in game["pings"]:
        p.near = []
        if p.aimed and len(p.ids) == 5:
            for unit in born.keys() | paths.keys():
                if game["spans"].get(unit, (0, 0))[1] >= p.time - 1 and (at := spot(paths.get(unit, []), p.time) or
                                                                       (born[unit][1] if unit in born and born[unit][0] <= p.time else None)):
                    p.near.append((unit, *at))
    del game["moves"], game["spawns"]
    return game


def sharp(d):
    """Log likelihood of a miss, for pings that stick to a unit: exact, moving, or something else."""
    return log(.35 * exp(-d / .02) / .04 + .5 * exp(-d / 6) / 12 + .1 * exp(-d / 60) / 120 + 1e-5)


def blunt(d):
    """The same for a click near a champion."""
    return log(.05 * exp(-d / 6) / 12 + .85 * exp(-d / 90) / 180 + 1e-5)


def learn_targets(games):
    """The ten champions among the targets and the top byte of the floats, from rough places."""
    two = Counter(p.ids[2:] for g in games for p in g["pings"] if p.aimed and len(p.ids) == 4)
    second = Counter(t[1] for t in two.elements()).most_common(1)[0][0]
    names = [t for t, _ in two.most_common(40) if t[1] == second][:10]
    tops = [h for h, _ in Counter(h for g in games for p in g["pings"] for h in (p.raw[5], p.raw[9])).most_common(3)]
    here = [(p.ids[2:], p.raw, [spot(path, p.time) for path in g["paths"]])
            for g in games for p in g["pings"] if p.aimed and p.ids[2:] in names]
    top_of = lambda v: struct.pack("<f", max(v, 1))[3]
    best = None
    for plain in permutations(TOPS):
        top, right, total = dict(zip(tops, plain)), Counter(), 0
        for name, raw, places in here:
            for s, at in enumerate(places):
                if at:
                    right[name, s] += (top.get(raw[5]) == top_of(at[0])) + (top.get(raw[9]) == top_of(at[1]))
        slots = {n: max(range(10), key=lambda s: right[n, s]) for n in names}
        total = sum(right[n, s] for n, s in slots.items())
        if best is None or total > best[0]:
            best = total, top, slots
    return best[1], best[2]


def value(table, h):
    return struct.unpack("<f", bytes((table[h[0]], table[h[1]], table[h[2]], table[h[3]])))[0]


def settle(scores, fixed):
    """Strongest claims first, no plain byte twice."""
    claims = []
    for h, row in scores.items():
        if h not in fixed:
            order = sorted(row, reverse=True)
            claims.append((order[0] - order[1], h, row))
    table, left = dict(fixed), set(range(256)) - set(fixed.values())
    for _, h, row in sorted(claims, key=lambda c: c[:2], reverse=True):
        table[h] = max(left, key=row.__getitem__)
        left.discard(table[h])
    for h in range(256):
        if h not in table:
            table[h] = left.pop()
    return table


def tally(rows, table, top):
    """For each hidden byte, how well every plain byte fits while all others stay as they are."""
    scores = {}
    for h, want, like in rows:
        plain = [table[b] for b in h] if table else [0, 128, 0, top[h[3]]]
        for at in (0, 1, 2) if table else (2,):
            known, line = list(plain), []
            for b in range(256):
                known[at] = b
                d = abs(struct.unpack("<f", bytes(known))[0] - want)
                line.append(like(d) if table else max(-d / 40, -6.0))
            most = max(line)
            row = scores.setdefault(h[at], [0.0] * 256)
            for b in range(256):
                row[b] += line[b] - most
    return scores


def refine(rows, table, top, rounds):
    for _ in range(rounds):
        new = settle(tally(rows, table, top), top)
        if new == table:
            break
        table = new
    return table

def improve(rows, table, top):
    """Exchange two plain bytes as long as that brings places closer. Returns what each exchange would cost."""
    uses = defaultdict(set)
    for i, (h, *_) in enumerate(rows):
        for b in h:
            uses[b].add(i)
    fit = lambda i: rows[i][2](abs(value(table, rows[i][0]) - rows[i][1]))
    now = [fit(i) for i in range(len(rows))]

    def cost(a, b):
        table[a], table[b] = table[b], table[a]
        out = sum(now[i] - fit(i) for i in uses[a] | uses[b])
        table[a], table[b] = table[b], table[a]
        return out
    free = [h for h in range(256) if h not in top]
    dirty, costs = set(free), {}
    while dirty:
        for a in dirty:
            for b in free:
                if a != b:
                    costs[min(a, b), max(a, b)] = cost(a, b)
        dirty = set()
        for (a, b), c in sorted(costs.items(), key=lambda x: x[1]):
            if c >= -1e-6:
                break
            if not {a, b} & dirty and cost(a, b) < -1e-6:
                table[a], table[b] = table[b], table[a]
                for i in uses[a] | uses[b]:
                    now[i] = fit(i)
                dirty |= {a, b}
        dirty = {b for d in dirty for i in uses[d] for b in rows[i][0] if b in free} | dirty if dirty else dirty
    return costs


def doubtful(scores, table, top):
    """Hidden bytes that could pass their plain bytes round a ring, each at a cost of at most RING."""
    reach = {}
    for h in set(range(256)) - set(top):
        row = scores.get(h, [0.0] * 256)
        reach[h] = {o for o in range(256) if o not in top and abs(table[o] - table[h]) > 1 and row[table[o]] > row[table[h]] - RING}
    for via in reach:
        for h in reach:
            if via in reach[h]:
                reach[h] |= reach[via]
    return {h for h in reach if h in reach[h]}

def stuck(games, top, slots):
    """Pings on a champion, as (hidden float, place, likelihood), and those that stick to another unit."""
    rows, others = [], []
    for g in games:
        seen = set()
        for p in g["pings"]:
            # Players repeat a ping many times. The same float for the same target is one piece of evidence.
            if not p.aimed or p.raw[5] not in top or p.raw[9] not in top or (p.ids[2:], p.raw[2:10]) in seen:
                continue
            seen.add((p.ids[2:], p.raw[2:10]))
            name = p.ids[-2:]
            if len(p.ids) in (4, 5) and name in slots and (at := spot(g["paths"][slots[name]], p.time)):
                like = blunt if p.counted else sharp
                rows += [(p.raw[2:6], at[0], like), (p.raw[6:10], at[1], like)]
            elif len(p.ids) == 5:
                others.append(p)
    return rows, others


def by_place(others, table, reach):
    """The one unit that stands where the ping is, if no other one is near. Ids are not looked at."""
    out = []
    for p in others:
        if p.counted:
            continue
        x, z = value(table, p.raw[2:6]), value(table, p.raw[6:10])
        near = sorted((max(abs(u[1] - x), abs(u[2] - z)), u) for u in p.near)[:2]
        if near and near[0][0] < reach and (near[0][0] < 1 or len(near) == 1 or near[1][0] > 2 * near[0][0] + 40):
            out.append((p, near[0][1], near[0][0]))
    return out

def learn_ids(found):
    """Hidden to plain byte of the target, from units found by place alone."""
    seen = defaultdict(Counter)
    for p, u, miss in found:
        if miss < 1:
            for h, b in zip(p.ids[2:], spell(u[0] & 0x3fffffff)):
                seen[h][b] += 1
    return seen


def by_id(others, ids):
    """Units named by the target bytes, with the likelihood that suits the ping."""
    plain, out = {h: c.most_common(1)[0][0] for h, c in ids.items()}, []
    for p in others:
        if all(h in plain for h in p.ids[2:]):
            unit = 0x40000000 | sum((plain[h] & 127) << 7 * i for i, h in enumerate(p.ids[2:]))
            like = blunt if p.counted else sharp
            out += [r for u in p.near if u[0] == unit for r in ((p.raw[2:6], u[1], like), (p.raw[6:10], u[2], like))]
    return out


def learn(games):
    """Everything about places: targets, float table, and the hidden bytes that are proved."""
    top, slots = learn_targets(games)
    rows, others = stuck(games, top, slots)
    table = refine(rows, None, top, 1)
    # From rough to exact: a wrong step of the second byte is 64 units, so look for units far away first.
    for reach in (200, 150, 100, 70, 40, 40):
        more = [r for p, u, _ in by_place(others, table, reach) for r in ((p.raw[2:6], u[1], sharp), (p.raw[6:10], u[2], sharp))]
        table = refine(rows + more, table, top, 3)
    improve(rows + more, table, top)
    more = by_id(others, learn_ids(by_place(others, table, 40)))
    table = refine(rows + more, table, top, 4)
    improve(rows + more, table, top)
    ids = learn_ids(by_place(others, table, 40))
    more = by_id(others, ids)
    improve(rows + more, table, top)
    weak = doubtful(tally(rows + more, table, top), table, top)
    return dict(top=top, slots=slots, table=table, proved=set(range(256)) - weak, others=others, ids=ids, rows=len(rows) + len(more))

def misses(games, known):
    """How far pings that stick to a champion are from it, where the second byte is proved."""
    rows, others = stuck(games, known["top"], known["slots"])
    return sorted(abs(value(known["table"], h) - v) for h, v, like in rows if like is sharp and h[2] in known["proved"]), others


def counters(games, slot_of, names):
    """Compare the ping counters of each keyframe with the pings up to that moment.

    The bytes of that packet are `rotl(hidden ^ a, r) + c`. The first game picks a, r and c.
    """
    def frames(g):
        for time, slot, raw in g["stats"]:
            count = Counter(names[p.kind] for p in g["pings"] if p.counted and p.time <= time and slot_of(p) == slot)
            yield [(raw[at:at + 4], count[name]) for name, at in COUNTERS.items()]
    first = [pair for frame in frames(games[0]) for pair in frame]
    zero = Counter(raw[0] for raw, n in first).most_common(1)[0][0]
    best = None
    for r in range(8):
        for a in range(256):
            turn = [((h ^ a) << r | (h ^ a) >> 8 - r) & 255 for h in range(256)]
            table = bytes(v - turn[zero] & 255 for v in turn)
            right = sum(table[raw[3]] == n & 255 for raw, n in first)
            if best is None or right > best[0]:
                best = right, table
    pairs = [pair for g in games[1:] for frame in frames(g) for pair in frame]
    return sum(int.from_bytes(raw.translate(best[1]), "big") == n for raw, n in pairs), len(pairs), sum(n > 0 for _, n in pairs)


def report(game, names, sender, known):
    """The pings as rofl.exe prints them."""
    out = []
    for p in game["pings"]:
        if p.counted:
            slot = known["slots"].get(p.ids[2:])
            place = [None, None]
            if p.raw[4] in known["proved"] and p.raw[8] in known["proved"]:
                place = [floor(value(known["table"], p.raw[at:at + 4]) + 1000.5) - 1000 for at in (2, 6)]
            out.append(dict(atMs=floor(p.time * 1000 + 0.5), slot=sender[p.ids[0]] - 0xd1, kind=names[p.kind],
                            on="ground" if not p.aimed else "unit" if slot is None else "champion", target=slot, x=place[0], z=place[1]))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--tables", action="store_true", help="print the learned tables")
    args = parser.parse_args()
    bad = []

    def check(name, got, want):
        print(f"{name}: {got:,} of {want:,}", flush=True)
        if got != want:
            bad.append(name)

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        other = [g["path"] for g in games if g["base"] != BASE]
        games = [g for g in games if g["base"] == BASE]
        print("replays with other champion ids, left out:", len(other))

        print("\nWho, what and when")
        seen, blocks = learn_senders(games)
        check(f"sender bytes with one meaning in {blocks} blocks that repeat the sender in clear", sum(len(v) == 1 for v in seen.values()), len(seen))
        sender = {h: min(v) for h, v in seen.items()}
        slot_of = lambda p: sender.get(p.ids[0], 0) - 0xd1
        counted = [(g, p) for g in games for p in g["pings"] if p.counted]
        check("counted pings sent by one of the ten champions", sum(0 <= slot_of(p) < 10 and sender.get(p.ids[1]) == 2 for _, p in counted), len(counted))
        names = learn_kinds(games, slot_of)
        check("kinds that equal one scoreboard field for every player", len(names), len(KINDS))
        if bad:
            sys.exit(1)
        right = 0
        for g in games:
            held = learn_kinds([o for o in games if o is not g], slot_of)
            got = Counter((slot_of(p), held.get(p.kind)) for p in g["pings"] if p.counted)
            right += sum(got[s, k] == int(p[k + "_PINGS"]) for s, p in enumerate(g["players"]) for k in KINDS)
        check("player totals per kind in replays left out of the learning", right, len(games) * 10 * len(KINDS))
        right, total, busy = counters(games, slot_of, names)
        print(f"counters in keyframes that equal the pings so far: {right:,} of {total:,}, {busy:,} of them not zero")
        if right < total - 3:
            bad.append("counters")

        print("\nWhere")
        low, _ = moving.solve([moving.lives(g) for g in games])
        found = list(pool.map(partial(tracks, bytes(low[b] for b in range(256))), games))
        floats = units.learn_places([k for known, _ in found for k in known])
        floats = bytes(floats[b] for b in range(256))
        games = [stage(g, paths, floats) for g, (_, paths) in zip(games, found)]
        parts = [games] + [[g for i, g in enumerate(games) if i % 3 != k] for k in range(3)]
        known, *folds = pool.map(learn, parts)

    ids = known["ids"]
    check("target bytes with one meaning, from units found by place alone", sum(len(c) == 1 for c in ids.values()), len(ids))
    check("different meanings", len({c.most_common(1)[0][0] for c in ids.values()}), len(ids))
    # A byte that two thirds of the replays solve otherwise is not proved.
    both = [(f, h) for f in folds for h in f["proved"] & known["proved"]]
    apart = {h for f, h in both if abs(f["table"][h] - known["table"][h]) > 1}
    print(f"bytes solved again from two thirds of the replays: {len(both):,}, otherwise: {len(apart)}")
    if len(apart) > len(both) // 100:
        bad.append("folds")
    known["proved"] -= apart
    print("bytes of a coordinate that are proved:", len(known["proved"]), "of 256")
    for k, fold in enumerate(folds):
        miss, others = misses([g for i, g in enumerate(games) if i % 3 == k], fold)
        hits = by_place(others, fold["table"], 40)
        print(f"replays left out, part {k + 1}: {len(miss)} coordinates on champions miss by", ", ".join(f"{q:.0%} {miss[int(len(miss) * q)]:.0f}" for q in (0.5, 0.8)),
              f"units, {sum(m < 64 for m in miss) / len(miss):.0%} below 64. {sum(m < .02 for *_, m in hits)} pings on other units are exact")
    reports = [report(g, names, sender, known) for g in games]
    placed = [p for r in reports for p in r if p["x"] is not None]
    print(f"counted pings: {len(counted):,}, with a place: {len(placed):,}")
    check("places inside the map", sum(-120 <= p[a] <= 15120 for p in placed for a in "xz"), 2 * len(placed))
    print("aimed at:", dict(Counter(p["on"] for r in reports for p in r)))

    if args.tables:
        print("\nsender", {f"{h:02x}": f"{b:02x}" for h, b in sorted(sender.items())})
        print("kinds", {"none" if k is None else f"{k:02x}": n for k, n in names.items()})
        print("targets", [h.hex() for h, _ in sorted(known["slots"].items(), key=lambda s: s[1])])
        print("place", bytes(known["table"][h] for h in range(256)).hex())
        print("unproved", bytes(sorted(set(range(256)) - known["proved"])).hex())
    if args.exe:
        def run(path):
            return json.loads(subprocess.run([args.exe.resolve(), "pings", path], capture_output=True, timeout=60, check=True).stdout)
        with ThreadPoolExecutor(3) as pool:
            got, rest = list(pool.map(run, [g["path"] for g in games])), list(pool.map(run, other))
        check("rofl.exe pings equal to these", sum(r["timeline"] == "ok" and r["pings"] == want for r, want in zip(got, reports)), len(games))
        check("replays with other champion ids refused", sum(r["timeline"] == "unverified" and r["pings"] is None for r in rest), len(other))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()