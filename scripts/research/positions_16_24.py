"""Recover champion positions on 16.24 from replay files alone, then compare rofl.exe.

The movement packet hides its bytes behind one substitution table. Each entry
names its unit, and the same unit ids stand in plain text on other blocks, so a
hidden byte must stand for a unit that was alive whenever it moved. That solves
all 256 entries. Motion, spawn points and kills then test the result, none of
which the solving uses. Prints totals and replay ordinals only, never names.
Needs Python 3.14+, no packages. Findings: docs/research/16.24-positions.md

    python -I scripts/research/positions_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
import json
from math import exp, floor, isfinite, log, sqrt
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

DEATH, MOVE = 197, 666
# In the shortest packets the top half of the unit id, always 0x4000, never changes.
UNIT_TOP = b"\x87\x47"
FLAG_HIGH = b"\x87\x8e"
FLOOR = 1e-4


def load(path):
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    moves, deaths, spans, kinds = [], [], {}, defaultdict(set)
    for rec in rofl.records(data, start, end):
        if rec.tag != 1:
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if b.packet == MOVE:
                moves.append((b.time, body[b.start:b.start + b.length]))
            elif b.param >> 24 == 0x40:
                first, _, count = spans.get(b.param, (b.time, 0, 0))
                spans[b.param] = first, b.time, count + 1
                kinds[b.param].add(b.packet)
                if b.packet == DEATH:
                    deaths.append((b.time, b.param))
    dead = {p for _, p in deaths}
    base = max(range(max(dead) - 9, min(dead) + 1), key=lambda p: sum(len(kinds[p + i]) for i in range(10)))
    return dict(path=path, base=base, end=meta["gameLength"], moves=moves, spans=spans,
                deaths=[(t, p - base) for t, p in deaths])


def lives(game):
    """First and last move of each short-lived unit, by its two hidden low bytes."""
    units = defaultdict(list)
    for time, raw in game["moves"]:
        at = [k for k in range(4, 8) if raw[k + 4:k + 6] == UNIT_TOP and raw[k + 1] in FLAG_HIGH]
        if len(at) == 1:
            units[raw[at[0] + 2], raw[at[0] + 3]].append(time)
    # Champions and other units that live all game say nothing and are left out.
    units = {k: (t[0], t[-1]) for k, t in units.items() if len(t) > 1 and t[-1] - t[0] < 240 and t[0] > 20}
    return units, {p & 0xffff: (a, b) for p, (a, b, n) in game["spans"].items() if n > 3 and p >> 16 == 0x4000}


def fits(move, span):
    """A unit starts to move soon after it appears and stops before it is gone."""
    if span is None or move[0] < span[0] - 0.2 or move[1] > span[1] + 1.5:
        return 0
    return exp((span[0] - move[0]) / 8) / 8


def best(scores):
    (_, _), (value, top) = sorted(scores.items(), key=lambda s: s[1])[-2:]
    return value, top - sorted(scores.values())[-2]


def solve(worlds):
    """Return hidden byte -> plain byte, from the low byte of the unit ids."""
    high = defaultdict(Counter)
    for units, spans in worlds:
        groups = defaultdict(list)
        for unit, span in spans.items():
            groups[unit >> 8].append(span)
        for (_, hidden), move in units.items():
            for value in range(128):
                group = groups.get(value, ())
                high[hidden][value] += log(FLOOR + sum(fits(move, s) for s in group) / max(len(group), 1))
    known = {b: v for b, (v, lead) in ((b, best(s)) for b, s in high.items()) if lead > 4}
    for _ in range(12):
        low = narrow(worlds, 0, known, 256)
        new = narrow(worlds, 1, low, 128)
        if new == known:
            break
        known = new
    return low, known


def narrow(worlds, place, known, size):
    """Solve one id byte (0 low, 1 high) where the other one is known."""
    scores = defaultdict(Counter)
    for units, spans in worlds:
        for unit, move in units.items():
            other = known.get(unit[1 - place])
            if other is not None:
                for value in range(size):
                    plain = other << 8 | value if place == 0 else value << 8 | other
                    scores[unit[place]][value] += log(FLOOR + fits(move, spans.get(plain)))
    return {b: v for b, (v, lead) in ((b, best(s)) for b, s in scores.items()) if lead > 4}


def varint(data, at):
    value = shift = 0
    while True:
        byte = data[at]
        value |= (byte & 127) << shift
        at, shift = at + 1, shift + 7
        if byte < 128:
            return value, at


def entries(data):
    """Read entries to the exact end: flags, unit, speed and waypoints."""
    at, out = 0, []
    while at < len(data):
        flags, unit, speed = struct.unpack_from("<HIf", data, at)
        if flags >> 8 not in (0, 2) or not (isfinite(speed) and speed >= 0):
            raise ValueError
        at += 10 + (flags & 1)
        count = (flags & 255) >> 1
        size = (count - 2) // 4 + 1 if count > 1 else 0
        bits = int.from_bytes(data[at:at + size], "little")
        at += size
        point, points = [0, 0], []
        for i in range(count):
            for axis in (0, 1):
                if i and bits >> 2 * (i - 1) + axis & 1:
                    point[axis] += struct.unpack_from("<b", data, at)[0]
                    at += 1
                else:
                    point[axis] = struct.unpack_from("<h", data, at)[0]
                    at += 2
            points.append((point[0] * 2 + 7358, point[1] * 2 + 7412))
        out.append((unit, speed, points))
    if at != len(data):
        raise ValueError
    return out


def readings(raw, table):
    """Every way to read a packet. The first byte tells one, two or a stored count of entries."""
    data, kind, found = raw.translate(table), raw[0] >> 4 & 7, []
    stored = kind not in (0, 5)
    for at in range(3 + stored, 6 + stored):
        try:
            size, body = varint(data, at)
            if size == len(data) - body > 0:
                out = entries(data[body:])
                if kind == (0 if len(out) == 1 else 5 if len(out) == 2 else kind) and stored == (len(out) > 2):
                    found.append((at, out))
        except (ValueError, IndexError, struct.error):
            pass
    return found


def walk(update, time):
    start, speed, points = update
    left = speed * (time - start)
    for (ax, az), (bx, bz) in zip(points, points[1:]):
        length = sqrt((bx - ax) * (bx - ax) + (bz - az) * (bz - az))
        if length > left:
            return ax + (bx - ax) * (left / length), az + (bz - az) * (left / length)
        left -= length
    return points[-1]


def apart(a, b):
    return sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


def follow(table, game):
    """Read one replay with the solved table and measure everything about it."""
    base, paths, counts, stored = game["base"], [[] for _ in range(10)], Counter(), defaultdict(set)
    for time, raw in game["moves"]:
        found = readings(raw, table)
        counts["packets"] += 1
        counts["one reading"] += len(found) == 1
        if len(found) != 1:
            continue
        (at, units), = found
        if raw[0] >> 4 & 7 not in (0, 5):
            stored[raw[at - 1]].add(len(units))
        for unit, speed, points in units:
            span = game["spans"].get(unit)
            counts["units"] += 1
            counts["units alive"] += span is not None and span[0] - 1 <= time <= span[1] + 2
            counts["points"] += len(points)
            counts["points on the map"] += sum(-120 <= x <= 15120 and -120 <= z <= 15120 for x, z in points)
            if 0 <= unit - base < 10 and points:
                paths[unit - base].append((time, speed, points))
    dead = [[t for t, s in game["deaths"] if s == slot] for slot in range(10)]
    miss, start, tracks = [], [], []
    for slot, path in enumerate(paths):
        start.append(apart(path[0][2][0], (400, 420) if slot < 5 else (14340, 14390)) if path[0][0] < 5 else None)
        times = [t for t, *_ in path]
        for a, b in zip(path, path[1:]):
            if not any(a[0] < t <= b[0] for t in dead[slot]):
                miss.append(apart(walk(a, b[0]), b[2][0]))
        track = []
        for second in range(game["end"] // 1000 + 1):
            i = bisect_right(times, second) - 1
            j = bisect_right(dead[slot], second) - 1
            gone = i < 0 or j >= 0 and dead[slot][j] >= times[i]
            track.append(None if gone else [floor(v + 1000.5) - 1000 for v in walk(path[i], second)])
        tracks.append(track)
    return counts, stored, miss, start, tracks, paths


def report(exe, path):
    return json.loads(subprocess.run([exe.resolve(), "positions", path], capture_output=True, timeout=60, check=True).stdout)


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

    with ProcessPoolExecutor(6) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        low, high = solve([lives(g) for g in games])
        check("table entries solved", len(low), 256)
        check("different plain bytes", len(set(low.values())), 256)
        if bad:
            sys.exit(1)
        print("high bytes that agree with the low ones:", sum(low[b] == v for b, v in high.items()), "of", len(high))
        table = bytes(low[b] for b in range(256))
        print("table, hidden 00 to ff:", table.hex())
        results = list(pool.map(partial(follow, table), games))

    counts = sum((r[0] for r in results), Counter())
    check("packets with exactly one reading, to the last byte", counts["one reading"], counts["packets"])
    for part in ("units alive", "points on the map"):
        whole = counts[part.split()[0]]
        print(f"{part}: {counts[part]:,} of {whole:,}")
    stored = defaultdict(set)
    for r in results:
        for byte, sizes in r[1].items():
            stored[byte] |= sizes
    check("stored entry counts that always mean one number", sum(len(s) == 1 for s in stored.values()), len(stored))
    miss = sorted(m for r in results for m in r[2])
    print(f"next position missed by, over {len(miss):,} updates:",
          ", ".join(f"{q:.0%} {miss[int(len(miss) * q)]:.1f}" for q in (0.5, 0.9, 0.95, 0.99)))
    print("share within 100 units, per replay:", " ".join(f"{sum(m <= 100 for m in r[2]) / len(r[2]):.3f}" for r in results))
    starts = [s for r in results for s in r[3] if s is not None]
    check("first position within 700 units of the own spawn point", sum(s < 700 for s in starts), len(starts))
    kills = []
    for g, r in zip(games, results):
        for time, slot in g["deaths"]:
            def spot(who):
                i = bisect_right([t for t, *_ in r[5][who]], time - 0.03) - 1
                return walk(r[5][who][i], time - 0.03) if i >= 0 else None
            here = spot(slot)
            near = [apart(here, p) for o in (range(5, 10) if slot < 5 else range(5)) if (p := spot(o))]
            kills.append(min(near))
    kills.sort()
    print(f"nearest enemy champion at {len(kills)} deaths:", ", ".join(f"{q:.0%} {kills[int(len(kills) * q)]:.0f}" for q in (0.5, 0.9, 0.95)))
    print("most champion updates in a replay:", max(sum(map(len, r[5])) for r in results))

    if args.exe:
        with ThreadPoolExecutor(4) as pool:
            reports = list(pool.map(partial(report, args.exe), [g["path"] for g in games]))
        check("rofl.exe tracks equal to these", sum(
            got["timeline"] == "ok" and [p["positions"] for p in got["players"]] == r[4]
            for got, r in zip(reports, results)), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
