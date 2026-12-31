"""Prove the 16.24 running score and respawns from replay files alone, then compare rofl.exe.

The order of the score updates at a death gives victim, assists and killer. That
labels every payload, which gives the bit packing and the byte tables. The payloads
alone are then replayed and compared with the scoreboard, which the learning never
sees. Respawns are found by their order and tested with the time spent dead, the
death timer and the first move afterwards. Prints totals only, never names. Needs
Python 3.14+, no packages. Findings: docs/research/16.24-score.md

    python -I scripts/research/score_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import permutations
import json
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl

DEATH, SCORE = 197, 958
KILLS, DEATHS, ASSISTS = range(3)
# Seconds from the announced end of a death to the respawn. The server ticks every 33 ms.
EARLY, LATE = -0.002, 0.037


def load(path):
    game = moving.load(path)
    if not game:
        return None
    data = path.read_bytes()
    start, end, _, meta = rofl.envelope(data)
    game["players"], game["blocks"] = json.loads(meta["statsJson"]), defaultdict(list)
    for rec in rofl.records(data, start, end):
        if rec.tag == 1:
            body = rofl.inflate(rec)
            for b in rofl.blocks(body):
                if 0 <= b.param - game["base"] < 10 and b.packet != moving.MOVE:
                    game["blocks"][b.packet].append((b.time, b.param - game["base"], body[b.start:b.start + min(b.length, 16)]))
    # Only packets rare enough to belong to deaths are of use here.
    game["blocks"] = {p: rows for p, rows in game["blocks"].items() if len(rows) <= 6 * len(game["deaths"])}
    return game


def column(game, name):
    return [int(p[name]) for p in game["players"]]


def of(game, packet, slot):
    return [t for t, s, _ in game["blocks"].get(packet, ()) if s == slot]


def once_per_death(game):
    """Packets that come once after every death and before the next. Only the last may lack one."""
    out = set()
    for packet in game["blocks"]:
        def paired(slot):
            dead, back = of(game, DEATH, slot), of(game, packet, slot)
            return (len(dead) - len(back) in (0, 1) and all(d < b for d, b in zip(dead, back))
                    and all(b < d for b, d in zip(back, dead[1:])))
        if all(map(paired, range(10))):
            out.add(packet)
    return out


def labelled(game):
    """Every payload with the totals that order gives: the victim is first, the killer last."""
    groups, dead, run, out = defaultdict(list), Counter(t for t, _ in game["deaths"]), [[0] * 3 for _ in range(10)], []
    for time, slot, raw in game["blocks"][SCORE]:
        groups[time].append((slot, raw))
    if max(dead.values(), default=0) > 1:
        return []
    for group in groups.values():
        for i, (slot, raw) in enumerate(group):
            run[slot][DEATHS if i == 0 else KILLS if i == len(group) - 1 else ASSISTS] += 1
            out.append((tuple(run[slot]), raw))
    return out


def codes(raw):
    head = raw[0] | raw[1] << 8
    return head >> 6 & 7, head >> 3 & 7, head & 7


def learn(rows):
    """Codes that stand for 0, 1 and 2, the order of the extra bytes, and their tables."""
    small = []
    for field in range(3):
        seen = [{codes(raw)[field] for totals, raw in rows if totals[field] == n} for n in range(3)]
        rest = {codes(raw)[field] for totals, raw in rows if totals[field] > 2}
        if any(len(s) != 1 for s in seen) or len(set().union(*seen) | rest) != 3 + len(rest):
            sys.exit("A small total has more than one code")
        small.append({s.pop(): n for n, s in enumerate(seen)})
    fits = []
    for order in permutations(range(3)):
        seen = [defaultdict(set) for _ in range(3)]
        for totals, raw in rows:
            for field, byte in zip([f for f in order if totals[f] > 2], raw[2:]):
                seen[field][byte].add(totals[field])
        if all(len(v) == 1 for t in seen for v in t.values()):
            fits.append((order, [{b: next(iter(v)) for b, v in t.items()} for t in seen]))
    if len(fits) != 1 or any(len(set(t.values())) != len(t) for t in fits[0][1]):
        sys.exit("The extra bytes do not fit exactly one order")
    return small, *fits[0]


def read(raw, small, order, tables):
    """Three totals, None where the byte was never seen, and the bytes."""
    extra, out = iter(raw[2:]), [None] * 3
    bytes_ = [None] * 3
    for field in order:
        code = codes(raw)[field]
        if code in small[field]:
            out[field] = small[field][code]
        else:
            bytes_[field] = next(extra)
            out[field] = tables[field].get(bytes_[field])
    if next(extra, None) is not None:
        raise ValueError
    return out, bytes_


def replay(game, model):
    """Payloads alone: each update must fit exactly one counter going up by one."""
    tables = model[2]
    run, out, kills = [[0] * 3 for _ in range(10)], [[] for _ in range(10)], []
    for time, slot, raw in game["blocks"][SCORE]:
        totals, bytes_ = read(raw, *model)
        fits = []
        for field in range(3):
            new = [n + (i == field) for i, n in enumerate(run[slot])]
            if all(n == t if t is not None else n > 2 and n not in tables[i].values() for i, (n, t) in enumerate(zip(new, totals))):
                fits.append((field, new))
        if len(fits) != 1:
            return None
        (field, run[slot]), = fits
        for i, byte in enumerate(bytes_):
            if byte is not None:
                tables[i][byte] = run[slot][i]
        out[slot].append([round(time * 1000), *run[slot]])
        if field == DEATHS:
            kills.append([time, slot, None, []])
        elif not kills or kills[-1][0] != time or kills[-1][2] is not None:
            return None  # Assists come before the killer and nothing after.
        elif field == KILLS:
            kills[-1][2] = slot
        else:
            kills[-1][3].append(slot)
    return run, out, kills


TOPS = [struct.unpack(">f", (n << 8).to_bytes(4))[0] for n in range(0x400000, 0x430000)]


def solve_timer(rows):
    """Hidden byte -> plain byte of a big-endian float, from how long each death lasted."""
    maybe = {h: set(range(256)) for h in range(256)}
    size = None
    while size != (size := sum(map(len, maybe.values()))):
        for lasted, raw in rows:
            hidden, left = raw[1:4], [set(), set(), set()]
            for n in range(max(bisect_left(TOPS, lasted - LATE) - 1, 0), min(bisect_right(TOPS, lasted - EARLY), len(TOPS))):
                plain = (n + 0x400000).to_bytes(3)
                if all(p in maybe[h] for h, p in zip(hidden, plain)) and len(set(zip(hidden, plain))) == len(set(hidden)):
                    for s, p in zip(left, plain):
                        s.add(p)
            for h, s in zip(hidden, left):
                maybe[h] &= s
        done = {min(s) for s in maybe.values() if len(s) == 1}
        for s in maybe.values():
            if len(s) > 1:
                s -= done
    return {min(s): h for h, s in maybe.items() if len(s) == 1}


def linear(fixed):
    """Fill the table as an XOR of one hidden byte per plain bit. Returns it and the entries that agree."""
    basis = {}
    for plain, hidden in fixed.items():
        v = (256 | plain, hidden)
        while v[0] and v[0].bit_length() in basis:
            b = basis[v[0].bit_length()]
            v = v[0] ^ b[0], v[1] ^ b[1]
        if v[0]:
            basis[v[0].bit_length()] = v
    if len(basis) != 9:
        return None, 0
    table = []
    for plain in range(256):
        v = (256 | plain, 0)
        while v[0]:
            b = basis[v[0].bit_length()]
            v = v[0] ^ b[0], v[1] ^ b[1]
        table.append(v[1])
    return table, sum(table[p] == h for p, h in fixed.items())


def seconds(raw, table):
    return struct.unpack(">f", bytes(table.index(b) for b in raw[1:5]))[0]


def lasted(game, timer, back):
    """Each finished death with its last timer, and the unfinished ones."""
    done, still = [], []
    for slot in range(10):
        ends = of(game, back, slot)
        timers = [(t, raw) for t, s, raw in game["blocks"][timer] if s == slot]
        for i, start in enumerate(of(game, DEATH, slot)):
            end = ends[i] if i < len(ends) else float("inf")
            raw = [raw for t, raw in timers if start <= t < end][-1]
            (done if i < len(ends) else still).append((end - start if i < len(ends) else start, raw))
    return done, still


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

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        low, _ = moving.solve([moving.lives(g) for g in games])
        check("movement table entries", len(low), 256)
        if bad:
            sys.exit(1)
        paths = [r[5] for r in pool.map(partial(moving.follow, bytes(low[b] for b in range(256))), games)]

    people = 10 * len(games)
    instants = [{t for t, _ in g["deaths"]} for g in games]
    updates = [(g, t) for g, when in zip(games, instants) for t, *_ in g["blocks"][SCORE] if t in when]
    check("score updates at the instant of a death", len(updates), sum(len(g["blocks"][SCORE]) for g in games))

    rows = [labelled(g) for g in games]
    model = learn(sum(rows, []))
    print(f"replays without two deaths at one instant: {sum(map(bool, rows))}, payloads labelled by order: {sum(map(len, rows)):,}")
    print("codes of 0, 1 and 2 for kills, deaths, assists:", " ".join("".join(str(c) for c, _ in sorted(s.items(), key=lambda e: e[1])) for s in model[0]),
          "extra bytes in order", "".join("KDA"[f] for f in model[1]))
    held = Counter()
    for i, own in enumerate(rows):
        if own:
            other = learn(sum(rows[:i] + rows[i + 1:], []))
            for totals, raw in own:
                got = read(raw, *other)[0]
                held["unseen" if None in got else "right" if tuple(got) == totals else "wrong"] += 1
    print(f"payloads of a replay left out of the learning: {held['right']:,} right, {held['unseen']} with a total never seen elsewhere")
    check("wrong ones", held["wrong"], 0)

    feeds = [replay(g, model) for g in games]
    check("replays where every payload fits one counter", sum(f is not None for f in feeds), len(games))
    if bad:
        sys.exit(1)
    for field, name in enumerate(("CHAMPIONS_KILLED", "NUM_DEATHS", "ASSISTS")):
        check(f"final {name} per player", sum(f[0][s][field] == n for g, f in zip(games, feeds) for s, n in enumerate(column(g, name))), people)
        table = {n: b for b, n in model[2][field].items()}
        print("  bytes from 3 up:", " ".join(f"{table[n]:02x}" if n in table else "??" for n in range(3, max(table) + 1)))
    kills = [(g, *k) for g, f in zip(games, feeds) for k in f[2]]
    check("deaths equal to packet 197", sum([(t, v) for t, v, *_ in f[2]] == g["deaths"] for g, f in zip(games, feeds)), len(games))
    named = [k for k in kills if k[3] is not None]
    print(f"deaths: {len(kills)}, with a killer: {len(named)}, assists: {sum(len(k[4]) for k in kills):,}")
    side = lambda g, s: g["players"][s]["TEAM"]
    check("killer and assists all on the other team, each once",
          sum(all(side(g, s) != side(g, v) for s in [k, *a]) and len({k, *a}) == len(a) + 1 for g, _, v, k, a in named), len(named))

    back = set.intersection(*map(once_per_death, games))
    print("packets once between two deaths:", sorted(back))
    timer = [p for p in set.intersection(*(set(g["blocks"]) for g in games)) if p not in (DEATH, SCORE)
             and all({(t, s) for t, s in g["deaths"]} <= {(t, s) for t, s, _ in g["blocks"][p]}
                     and all(len(raw) == 5 for *_, raw in g["blocks"][p]) for g in games)]
    print("packets of five bytes at every death:", timer)
    if len(back) != 1 or len(timer) != 1:
        sys.exit("The respawn or timer packet is not unique")
    (back,), (timer,) = back, timer

    away = life = 0
    for g in games:
        for s, (gone, longest) in enumerate(zip(column(g, "TOTAL_TIME_SPENT_DEAD"), column(g, "LONGEST_TIME_SPENT_LIVING"))):
            dead, alive = of(g, DEATH, s), of(g, back, s)
            away += 0 <= sum(b - a for a, b in zip(dead, alive)) - gone < 1
            life += 0 <= max((b - a for a, b in zip([0, *alive], dead)), default=0) - longest < 1
    check("time spent dead, rounded down, without an unfinished death", away, people)
    check("longest life, rounded down, without the last one", life, people)
    first = []
    for g, path in zip(games, paths):
        for t, s, _ in g["blocks"][back]:
            i = bisect_right([p[0] for p in path[s]], t - 0.05)
            if i < len(path[s]):
                first.append(moving.apart(path[s][i][2][0], path[s][0][2][0]))
    print(f"respawns: {sum(len(g['blocks'][back]) for g in games)}, followed by a move: {len(first)}")
    check("first position after a respawn within 1,500 units of the own first position", sum(d < 1500 for d in first), len(first))

    spans = [lasted(g, timer, back) for g in games]
    done = [r for d, _ in spans for r in d]
    fixed = solve_timer(done)
    table, agree = linear(fixed)
    check("timer bytes that follow one XOR rule", agree, len(fixed))
    if table is None:
        sys.exit("The timer table is not solved")
    print(f"timer byte of 00: {table[0]:02x}, flipped by plain bits 0 to 7:", " ".join(f"{table[1 << i] ^ table[0]:02x}" for i in range(8)))
    right = tested = 0
    for i, (own, _) in enumerate(spans):
        other, _ = linear(solve_timer([r for j, (d, _) in enumerate(spans) if j != i for r in d]))
        tested += len(own)
        right += other is not None and sum(EARLY <= t - seconds(raw, other) <= LATE for t, raw in own)
    check("respawns when the timer says, in a replay left out of the learning", right, tested)
    due = [start + seconds(raw, table) > g["end"] / 1000 for g, (_, still) in zip(games, spans) for start, raw in still]
    check("unfinished deaths that were due after the end", sum(due), len(due))
    extra = sum(len(g["blocks"][timer]) - len(g["deaths"]) for g in games)
    print(f"timers sent again during a death: {extra}")

    if args.exe:
        same = 0
        for g, (totals, steps, feed) in zip(games, feeds):
            out = json.loads(subprocess.run([args.exe.resolve(), "score", g["path"]], capture_output=True, timeout=60, check=True).stdout)
            ends = [iter(of(g, back, s)) for s in range(10)]
            want = []
            for t, v, k, a in feed:
                end = next(ends[v], None)
                want.append(dict(timeMs=round(t * 1000), victim=v, killer=k, assists=a, respawnMs=end and round(end * 1000)))
            same += (out["timeline"] == "ok" and out["kills"] == want and [p["score"] for p in out["players"]] == steps
                     and [[p["kills"], p["deaths"], p["assists"]] for p in out["players"]] == totals)
        check("rofl.exe score equal to this one", same, len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
