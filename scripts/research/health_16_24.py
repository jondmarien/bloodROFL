"""Prove 16.24 health from replay files alone, then compare rofl.exe with it.

Packet 693 sends changed values of units ten times a second. Its byte table and the
field that holds health are learned from the first replay. Every block of every replay
must then read to its last byte. Damage events, deaths, respawns, level-ups and
keyframes, which all come from other packets or records, test the values. Prints totals
and replay ordinals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-health.md

    python -I scripts/research/health_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from itertools import accumulate
import json
from math import floor
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl
from combat_16_24 import KILLERS, R256, amount, inverse, rotl, swap
from deaths_16_24 import BUILDS

DEATH, RESPAWN, LEVEL, HIT, STATE = 197, 111, 204, 1268, 693
AMOUNT = inverse(bytes(rotl(swap(rotl(x + 0xc8 & 255, 3)) + 0x23 & 255, 6) ^ 0xff for x in R256))  # The damage study.


def load(path):
    data = path.read_bytes()
    try:
        start, end, version, _ = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    live, keys = defaultdict(list), []
    for rec in rofl.records(data, start, end):
        if rec.tag in (1, 2):
            body = rofl.inflate(rec)
            for b in rofl.blocks(body):
                if rec.tag == 1 and b.packet in (DEATH, RESPAWN, LEVEL, HIT, STATE):
                    live[b.packet].append((b.time, b.param, body[b.start:b.start + b.length]))
                elif rec.tag == 2 and b.packet == STATE:
                    keys.append((b.time, body[b.start:b.start + b.length]))
    base = next(b for b in KILLERS if all(0 <= p - b < 10 for _, p, _ in live[DEATH]))
    hits = defaultdict(list)
    for t, p, raw in live[HIT]:
        hits[p].append((t, amount(AMOUNT, raw) or 0.0))
    own = lambda packet: [(t, p - base) for t, p, _ in live[packet] if 0 <= p - base < 10]
    return dict(path=path, base=base, version=version, state=[(t, raw) for t, _, raw in live[STATE]], keys=keys, hits=dict(hits),
                deaths=own(DEATH), back=own(RESPAWN), levels=own(LEVEL))


# --- reading -------------------------------------------------------------------


def in_order(raw):
    """The buffer is written from both ends in turn."""
    return raw[::2] + raw[1::2][::-1]


def units(plain):
    """[(unit, {group: (mask, data)})] if the buffer reads to its last byte, else None.

    A unit is a byte whose bits name its groups, its id, and for each group a mask of
    the fields that follow, their length in bytes, and the fields."""
    at, end, out = 0, len(plain), []
    while at < end:
        if at + 5 > end:
            return None
        bits, unit = struct.unpack_from("<BI", plain, at)
        at += 5
        if not bits or unit >> 20 != 0x400:
            return None
        groups = {}
        for group in range(8):
            if bits >> group & 1:
                if at + 5 > end:
                    return None
                mask, size = struct.unpack_from("<IB", plain, at)
                at += 5
                if not mask or at + size > end:
                    return None
                groups[group] = mask, plain[at:at + size]
                at += size
        out.append((unit, groups))
    return out


def readings(table, raw):
    """Every way to read a block. Behind a header of unknown length stand the length of
    the buffer as a varint, the buffer, and from three units up a byte that counts them."""
    found = []
    for start in range(8, 14):
        for tail in (0, 1):
            n = len(raw) - start - tail
            if n < 7:
                continue
            size = bytes([n]) if n < 128 else bytes([n & 127 | 128, n >> 7])
            if raw[start - len(size):start].translate(table) == size:
                read = units(in_order(raw[start:start + n]).translate(table))
                if read and (len(read) > 2) == tail:
                    found.append(read)
    return found


def first(groups, group, bits):
    """The floats of the lowest `bits` fields of a group, None where not sent. A zero is one byte ff."""
    mask, data = groups.get(group, (0, b""))
    out, at = [], 0
    for bit in range(bits):
        value = None
        if mask >> bit & 1:
            if data[at] == 0xff:
                value, at = 0.0, at + 1
            else:
                at += data[at] == 0xfe
                value, at = struct.unpack_from("<f", data, at)[0], at + 4
        out.append(value)
    return out


# --- learning ------------------------------------------------------------------


def learn_table(blocks):
    """In 24 bytes one field of one unit changes: group, id `.. .. 00 40`, mask, size 4 and a float."""
    short = [in_order(raw[10:]) for _, raw in blocks if len(raw) == 24]
    labels = [(plain, Counter(b[at] for b in short).most_common(1)[0][0]) for at, plain in ((3, 0), (4, 0x40), (5, 1), (9, 4))]
    (x0, h0), (x1, h1), *rest = labels
    found = set()
    for i in range(8):
        for j in range(8):
            outer = [swap(rotl(x, j)) for x in R256]
            for a in R256:
                u0, u1 = rotl(x0 ^ a, i), rotl(x1 ^ a, i)
                for b in R256:
                    c = outer[u0 + b & 255] ^ h0
                    if outer[u1 + b & 255] ^ c == h1 and all(outer[rotl(x ^ a, i) + b & 255] ^ c == h for x, h in rest):
                        found.add(bytes(outer[rotl(x ^ a, i) + b & 255] ^ c for x in R256))
    sample = [raw for _, raw in blocks[::len(blocks) // 150]]
    rank = sorted(((sum(len(readings(t, raw)) == 1 for raw in sample), t) for t in map(inverse, found)), reverse=True)
    return rank[0][1], len(found), [n for n, _ in rank[:2]], len(sample)


def path_of(states, group):
    """unit -> [(time, value)] of the first field of a group."""
    out = defaultdict(list)
    for t, read in states:
        for unit, groups in read:
            if groups.get(group, (0,))[0] & 1:
                try:
                    out[unit].append((t, first(groups, group, 1)[0]))
                except (IndexError, struct.error):  # Not a float in every group.
                    pass
    return out


def steps(path, hits):
    """(fall of the value, damage) between neighbouring values of a unit."""
    times, total = [t for t, _ in hits], [0, *accumulate(a for _, a in hits)]
    at = [total[bisect_right(times, t + 1e-4)] for t, _ in path]
    return [(a - b, y - x) for (_, a), (_, b), x, y in zip(path, path[1:], at, at[1:])]


def fits(game, states, group, kind):
    got = [s for unit, path in path_of(states, group).items() if kind(unit - game["base"]) for s in steps(path, game["hits"].get(unit, []))]
    hurt = [(fall, d) for fall, d in got if d > 0]
    return sum(abs(fall - d) < 0.5 for fall, d in hurt), len(hurt)


CHAMPION, LATER = (lambda n: 0 <= n < 10), (lambda n: n > 9)


# --- testing -------------------------------------------------------------------


def test(table, groups, game):
    count = Counter()
    states = []
    for t, raw in game["state"]:
        read = readings(table, raw)
        count["blocks"] += 1
        count["one reading"] += len(read) == 1
        states.append((t, read[0] if read else []))
    count["late fit"], count["late"] = fits(game, states, groups[1], LATER)
    paths, now = [[] for _ in range(10)], [[None, None] for _ in range(10)]
    def own(read):
        for unit, sent in read:
            if 0 <= unit - game["base"] < 10:
                pair = first(sent, groups[0], 2)
                if pair != [None, None]:
                    yield unit - game["base"], pair
    for t, read in states:
        for s, pair in own(read):
            now[s] = [old if new is None else new for old, new in zip(now[s], pair)]
            paths[s].append((t, *now[s]))
    def at(s, t):
        i = bisect_right(paths[s], t, key=lambda p: p[0])
        return paths[s][i - 1] if i else None
    count["values"] = sum(map(len, paths))
    count["in range"] = sum(a is not None and m is not None and 0 <= a <= m for p in paths for _, a, m in p)
    for s in range(10):
        for (fall, d) in steps([(t, a) for t, a, _ in paths[s]], game["hits"].get(game["base"] + s, [])):
            count["hurt" if d > 0 else "unhurt"] += 1
            if d > 0:
                count["equal"] += abs(fall - d) < 0.5
                count["not more"] += fall <= d + 0.5
            else:
                count["falls"] += fall > 0.5
    for t, s in game["deaths"]:
        count["deaths"] += 1
        count["zero"] += any(a == 0 and abs(x - t) <= 0.15 for x, a, _ in paths[s])
        back = min((b for b, q in game["back"] if q == s and b > t), default=None)
        if back is not None:
            count["respawns"] += 1
            count["full"] += at(s, back + 0.15)[1] == at(s, back + 0.15)[2]
    for t, s in game["levels"]:
        if (a := at(s, t - 0.1)) and (b := at(s, t + 0.15)):
            count["level-ups"] += 1
            count["more"] += b[2] > a[2]
    for t, raw in game["keys"]:
        read = readings(table, raw)
        count["keyframes"] += 1
        count["keyframes read"] += len(read) == 1
        for s, pair in own(read[0] if read else []):
            if live := at(s, t + 1e-4):
                later = next((p for p in paths[s] if p[0] > t + 1e-4), live)
                count["seen"] += 1
                count["same maximum"] += pair[1] == live[2]
                count["same health"] += pair[0] in (live[1], later[1])
    return count, paths


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    bad = []

    def check(name, got, want, least=1.0):
        print(f"{name}: {got:,} of {want:,}" + (f", {got / max(1, want):.1%}" if least < 1 else ""))
        if got < least * want or got > want or (least < 1 and not want):
            bad.append(name)

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        if bad:
            sys.exit(1)
        table, fit, rank, sample = learn_table(games[0]["state"])
        print(f"byte tables that fit the shortest blocks: {fit}. Of {sample} blocks the best reads {rank[0]}" + (f", the next {rank[1]}" if len(rank) > 1 else ""))
        states = [(t, read[0]) for t, raw in games[0]["state"] if (read := readings(table, raw))]
        groups = []
        for name, kind in (("champions", CHAMPION), ("units created later", LATER)):
            score = {k: fits(games[0], states, k, kind) for k in range(8)}
            groups.append(max(score, key=lambda k: score[k][0]))
            print(f"first replay, {name}: steps that fall by the damage, by group:", " ".join(f"{k}: {a:,}/{n:,}" for k, (a, n) in score.items() if n))
        print("health is the first field of group", groups[0], "for champions and of group", groups[1], "for units created later")
        results = list(pool.map(partial(test, table, groups), games))
    total, held = Counter(), Counter()
    for i, (count, _) in enumerate(results):
        total.update(count)
        if i:
            held.update(count)
    check("blocks with exactly one reading to the last byte", total["one reading"], total["blocks"])
    check("keyframes with exactly one reading to the last byte", total["keyframes read"], total["keyframes"])
    print("From here on without the replay used for the learning")
    check("minions and other late units: health falls by the damage, within 0.5", held["late fit"], held["late"], 0.85)
    check("champions: values between 0 and the maximum", held["in range"], held["values"])
    check("champions: health falls by no more than the damage", held["not more"], held["hurt"], 0.98)
    print(f"  equal to the damage: {held['equal']:,}. Healing between two values explains less, never more")
    print(f"  falls without any damage: {held['falls']:,} of {held['unhurt']:,}")
    check("deaths with health 0 within 0.15 s", held["zero"], held["deaths"], 0.9)
    check("respawns with full health after 0.15 s", held["full"], held["respawns"], 0.95)
    check("level-ups that raise the maximum", held["more"], held["level-ups"], 0.95)
    check("keyframe maximum equals the live one", held["same maximum"], held["seen"], 0.99)
    check("keyframe health equals the live value before or after it", held["same health"], held["seen"], 0.95)
    print("least share of deaths with health 0 in one replay:", f"{min(c['zero'] / c['deaths'] for c, _ in results):.0%}",
          "| most values in one replay:", max(c["values"] for c, _ in results))

    if args.exe:
        def run(game):
            # The errors of subprocess show the command, and with it the match id in the file name.
            try:
                p = subprocess.run([args.exe.resolve(), "health", game["path"]], capture_output=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired) as e:
                sys.exit(f"rofl.exe health did not finish on replay {games.index(game)}: {type(e).__name__}")
            if p.returncode:
                sys.exit(f"rofl.exe health failed on replay {games.index(game)}: {p.stderr.decode(errors='replace').strip()}")
            return json.loads(p.stdout)
        with ThreadPoolExecutor(3) as pool:
            reports = list(pool.map(run, games))
        cut = lambda v: floor(v * 100 + 0.5) / 100
        want = [[[dict(timeMs=floor(t * 1000 + 0.5), current=cut(a), maximum=cut(m)) for i, (t, a, m) in enumerate(path)
                  if not i or path[i - 1][1:] != (a, m)] for path in paths] for _, paths in results]
        check("rofl.exe health equal to this", sum(r["timeline"] == "ok" and [p["health"] for p in r["players"]] == w for r, w in zip(reports, want)), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
