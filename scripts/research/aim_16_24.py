"""Prove where 16.24 casts are aimed, from replay files alone.

A cast (packet 901) holds two places: where it starts and its target. Both are floats in the
order z, height, x, each place with a byte table of its own. The first table is learned from
champions that stand still, whose place other packets give, and the second from casts whose
target is the caster. Both come from the first replay. Wards, recalls and hits test the target
in the others. Prints totals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-aim.md

    python -I scripts/research/aim_16_24.py DIR [DIR ...] --expect 10 --exe rofl.exe
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from math import acos, degrees, dist, hypot, isfinite
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import combat_16_24 as combat
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

BASE = 0x40000151  # The mode whose movement is known.
TARGET = slice(16, 28)
RECALL, TRINKET = 13, 12
R256 = range(256)


def load(exe, path):
    data = rofl.read(path)
    try:
        start, end, version, _ = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    casts, dead = [], set()
    for rec in rofl.records(data, start, end):
        if rec.tag == 1:
            body = rofl.inflate(rec)
            for b in rofl.blocks(body):
                if b.packet == combat.CAST and 0 <= b.param - BASE < 10:
                    raw = body[b.start:b.start + b.length]
                    if at := combat.ANCHOR.search(raw, 28):
                        casts.append((b.time, b.param - BASE, slot_of(raw), raw[at.end() + 4:at.end() + 16], raw[TARGET]))
                elif b.packet == combat.DEATH:
                    dead.add(b.param)
    if not all(0 <= p - BASE < 10 for p in dead):
        return "another mode"

    def ask(command):
        run = subprocess.run([exe, command, str(path)], capture_output=True)
        if run.returncode:
            raise SystemExit(f"rofl.exe {command} failed")  # Without the path, which holds the match id.
        return json.loads(run.stdout)
    return dict(casts=casts, walks={u["slot"]: u["path"] for u in ask("paths")["units"] if u["kind"] == "champion"},
                wards=ask("wards")["wards"], hits=ask("damage")["hits"])


def slot_of(raw):
    code, stored = combat.cast_key(raw)
    if code == combat.STORED:
        return int(combat.number((code, stored)))
    return {4: 0, 14: 1, 12: 2}.get(code, -1)


def where(path, time):
    i = bisect_right(path, time * 1000 + 1, key=lambda s: s[0])
    if not i:
        return None
    ms, speed, *flat = path[i - 1]
    points = list(zip(flat[::2], flat[1::2]))
    left = speed * (time - ms / 1000)
    for a, b in zip(points, points[1:]):
        n = dist(a, b)
        if n and left <= n:
            return a[0] + (b[0] - a[0]) * left / n, a[1] + (b[1] - a[1]) * left / n
        left -= n
    return points[-1]


def one_to_one(vote):
    """A code and its value name each other, so the count weighs against both sums."""
    column = Counter()
    for count in vote.values():
        column.update(count)
    table, used = {}, set()
    for _, code, value in sorted(((n * n / sum(count.values()) / column[v], k, v) for k, count in vote.items() for v, n in count.items()), reverse=True):
        if code not in table and value not in used:
            table[code] = value
            used.add(value)
    free = [sorted(set(R256) - set(table)), sorted(set(R256) - used)]
    if len(free[0]) == 1:
        table[free[0][0]] = free[1][0]
    return bytes(table[k] for k in R256) if len(table) == 256 else None


def learn(game):
    vote = defaultdict(Counter)
    for t, s, _, start, _ in game["casts"]:
        if spot := where(game["walks"][s], t):
            for at, value in ((0, spot[1]), (8, spot[0])):
                if value == int(value):  # The points of a path are whole numbers.
                    for code, byte in zip(start[at:at + 4], struct.pack("<f", value)):
                        vote[code][byte] += 1
    first = one_to_one(vote)
    vote = defaultdict(Counter)
    for *_, start, target in game["casts"]:
        for code, byte in zip(target, start.translate(first)):
            vote[code][byte] += 1
    return first, one_to_one(vote)


def place(raw, table):
    z, _, x = struct.unpack("<fff", raw.translate(table))
    return x, z


def angle(a, b):
    n = hypot(*a) * hypot(*b)
    return degrees(acos(max(-1, min(1, (a[0] * b[0] + a[1] * b[1]) / n)))) if n else None


def test(tables, game):
    count = Counter()
    by, hits = defaultdict(list), defaultdict(list)
    for h in game["hits"]:
        if h["source"] is not None and h["source"] != h["target"]:
            hits[h["source"]].append((h["timeMs"] / 1000, h["target"]))
    last = {}
    for t, s, slot, start, target in game["casts"]:
        a, b = place(start, tables[0]), place(target, tables[1])
        count["casts"] += 1
        count["finite"] += isfinite(sum(a) + sum(b))
        spot = where(game["walks"][s], t)
        if spot:
            count["placed"] += 1
            count["start near the caster"] += dist(a, spot) < 25
        if slot == RECALL:
            count["recalls"] += 1
            count["recall on oneself"] += a == b
        if slot == TRINKET:
            by[s].append((t, a, b))
        if 0 <= slot < 4 and dist(a, b) > 50:
            aim = b[0] - a[0], b[1] - a[1]
            i = bisect_left(hits[s], (t, -1))
            near = {v for x, v in hits[s][i:i + 6] if x <= t + 0.7}
            if len(near) == 1 and (spot := where(game["walks"][near.pop()], t)) and 60 < dist(spot, a) < 1500:
                way = spot[0] - a[0], spot[1] - a[1]
                count["spells that hit"] += 1
                count["aimed at the one hit"] += angle(aim, way) < 15
                if s in last:
                    count["other spells"] += 1
                    count["aimed there by chance"] += angle(last[s], way) < 15
            last[s] = aim
    for w in game["wards"]:
        t = w["placedMs"] / 1000
        near = [c for c in by[w["owner"]] if -0.05 <= t - c[0] <= 0.6]
        if len(near) == 1:
            count["wards"] += 1
            count["ward within 5 of the target"] += dist(near[0][2], (w["x"], w["z"])) < 5
            count["ward within 70 of the target"] += dist(near[0][2], (w["x"], w["z"])) < 70
            count["ward within 70 of the start"] += dist(near[0][1], (w["x"], w["z"])) < 70
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    bad = []

    def check(name, got, want, least):
        print(f"{name}: {got:,} of {want:,}, {got / max(1, want):.1%}")
        if not want or got < least * want:
            bad.append(name)

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(partial(load, args.exe), [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        print("16.24 replays:", len(games))
        if len(games) != args.expect:
            sys.exit(1)
        games = [g for g in games if g != "another mode"]
        print("of the mode whose movement is known:", len(games))
        tables = learn(games[0])
        if None in tables:
            print("FAILED: the tables of the first replay are not one to one")
            sys.exit(1)
        held = sum(pool.map(partial(test, tables), games[1:]), Counter())
    pooled = dict(casts=[(t, s + 10 * i, *rest) for i, g in enumerate(games[1:]) for t, s, *rest in g["casts"]],
                  walks={s + 10 * i: p for i, g in enumerate(games[1:]) for s, p in g["walks"].items()})
    again = learn(pooled)
    check("bytes of both tables that the other replays together give again", sum(a == b for x, y in zip(tables, again) for a, b in zip(x, y or b"")), 512, 1)
    print("From here on without the replay used for the learning")
    check("both places are finite", held["finite"], held["casts"], 1)
    check("the start is within 25 of the caster", held["start near the caster"], held["placed"], 0.8)
    check("the target of a recall is exactly its start", held["recall on oneself"], held["recalls"], 0.99)
    check("trinket wards within 5 of the target", held["ward within 5 of the target"], held["wards"], 0.8)
    check("trinket wards within 70 of the target", held["ward within 70 of the target"], held["wards"], 0.9)
    print(f"  control, within 70 of the start: {held['ward within 70 of the start']:,}")
    check("Q, W, E and R that hit one champion soon after were aimed within 15 degrees of it", held["aimed at the one hit"], held["spells that hit"], 0.6)
    print(f"  control, the spell before: {held['aimed there by chance']:,} of {held['other spells']:,}, {held['aimed there by chance'] / max(1, held['other spells']):.1%}")
    source = Path(__file__).parents[2] / "blood" / "aim.blood"
    if source.exists():
        written = [bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})\b", part)) for part in re.findall(r"_BYTES: \[u8; 256\] = \[(.*?)\]", source.read_text(), re.S)]
        check("bytes of the tables in blood/aim.blood", sum(a == b for t, w in zip(tables, written) for a, b in zip(t, w)), 512, 1)
    else:
        for t in tables:
            print(t.hex())
    if bad:
        print("FAILED:", ", ".join(bad))
        sys.exit(1)


if __name__ == "__main__":
    main()