"""Prove the 16.24 death feed from replay files alone, then compare rofl.exe with it.

Finds the champions and the death packet, learns which byte names which killer
from kill totals, tests that on replays left out of the learning, and rebuilds
sprees and multikills, which the learning never sees. The Blood table is not
read here. Prints totals and replay ordinals only, never names. Needs Python
3.14+, no packages. Findings: docs/research/16.24-deaths.md

    python -I scripts/research/deaths_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl

BUILDS = ("16.24.845.1217", "16.24.846.9498")


def load(path):
    """Champion ids, players and every block of a champion, or None for another build."""
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    ids, seen, kept = defaultdict(set), {}, defaultdict(list)
    for rec in rofl.records(data, start, end):
        if rec.tag != 1:
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            ids[b.param].add(b.packet)
            seen[b.param] = (seen.get(b.param, (b.time,))[0], b.time)
            if 0x40000000 <= b.param < 0x40000200:
                kept[b.param].append((b.time, b.packet, body[b.start:b.start + b.length][-2:]))
    # Ten ids in a row, alive from start to end, with the most kinds of packet.
    last = max(t for _, t in seen.values())
    alive = {p for p, (a, z) in seen.items() if a < 60 and z > last - 90}
    runs = [p for p in alive if all(p + i in alive for i in range(10))]
    base = max(runs, key=lambda p: sum(len(ids[p + i]) for i in range(10)))
    return dict(path=path, base=base, players=json.loads(meta["statsJson"]),
                blocks=[kept[base + i] for i in range(10)])


def column(game, name):
    return [int(p[name]) for p in game["players"]]


def packets(game):
    return [Counter(packet for _, packet, _ in blocks) for blocks in game["blocks"]]


def learn(games):
    """Byte of each slot by kill totals: the only exact match, or the closest by 3 or more."""
    table = {}
    for slot in range(10):
        values = set().union(*(g["bytes"] for g in games))
        rank = sorted((sum(abs(g["bytes"][v] - g["kills"][slot]) for g in games), v) for v in values)
        if rank[0][0] <= len(games) // 2 and rank[1][0] - rank[0][0] >= (3 if rank[0][0] else 1):
            table[slot] = rank[0][1]
    return table if len(set(table.values())) == len(table) else {}


def spree(feed, slot):
    """Longest run of kills. Only a death to a champion ends it."""
    run = best = 0
    for _, victim, killer in feed:
        run = 0 if victim == slot and killer is not None else run + (killer == slot)
        best = max(best, run)
    return best if best > 1 else 0


def multikill(feed, slot):
    """Kills at most 10 s apart, or 30 s for the fifth."""
    run = best = 0
    last = None
    for time, _, killer in feed:
        if killer == slot:
            run = run + 1 if last is not None and time - last <= (10 if run < 4 else 30) else 1
            last, best = time, max(best, run)
    return best


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    paths = [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]
    with ProcessPoolExecutor(6) as pool:
        games = [g for g in pool.map(load, paths) if g]
    bad = []

    def check(name, got, want):
        print(f"{name}: {got} of {want}")
        if got != want:
            bad.append(name)

    check("16.24 replays", len(games), args.expect)
    names = set().union(*(set().union(*packets(g)) for g in games))
    def always(total):
        return [n for n in names if all([c[n] for c in packets(g)] == total(g) for g in games)]
    dies = always(lambda g: column(g, "NUM_DEATHS"))
    score = always(lambda g: [sum(t) for t in zip(*(column(g, c) for c in ("CHAMPIONS_KILLED", "NUM_DEATHS", "ASSISTS")))])
    print("packets equal to deaths:", dies, "and to kills + deaths + assists:", score)
    if len(dies) != 1 or len(score) != 1:
        sys.exit("The death or score packet is not unique")

    for g in games:
        wide = g["base"] + 9 >= 0x40000080
        rows = sorted((t, slot, tail) for slot, blocks in enumerate(g["blocks"]) for t, packet, tail in blocks if packet == dies[0])
        g["rows"] = [(t, slot, tail[-2] if wide else tail[-1]) for t, slot, tail in rows]
        g["bytes"], g["kills"] = Counter(b for *_, b in g["rows"]), column(g, "CHAMPIONS_KILLED")
    groups = defaultdict(list)
    for g in games:
        groups[g["base"]].append(g)
    exact = tested = 0
    for base, group in sorted(groups.items()):
        table = learn(group)
        print(f"first champion {base:#x}, {len(group)} replays:", " ".join(f"{table[i]:02x}" if i in table else "??" for i in range(10)))
        for g in group:
            slots = {b: s for s, b in table.items()}
            g["feed"] = [(t, v, slots.get(b)) for t, v, b in g["rows"]]
            if len(group) > 1:
                held = learn([o for o in group if o is not g])
                exact += sum(s in held and g["bytes"][held[s]] == g["kills"][s] for s in range(10))
                tested += 10
    print(f"kill totals exact in replays left out of the learning: {exact} of {tested}")

    feeds = [(g, *row) for g in games for row in g["feed"]]
    named = [f for f in feeds if f[3] is not None]
    print(f"deaths: {len(feeds)}, naming a champion: {len(named)}")
    check("killer on the other team", sum(g["players"][v]["TEAM"] != g["players"][k]["TEAM"] for g, _, v, k in named), len(named))
    def scored(g, slot, time):
        return any(packet == score[0] and abs(t - time) <= 0.1 for t, packet, _ in g["blocks"][slot])
    check("killer and victim both get a score update within 0.1 s",
          sum(scored(g, k, t) and scored(g, v, t) for g, t, v, k in named), len(named))
    people = [(g, s) for g in games for s in range(10)]
    # The scoreboard may store a best spree of 1, which a reader cannot tell from none.
    check("largest killing spree", sum(spree(g["feed"], s) == n * (n > 1) for g, s in people
                                       for n in [column(g, "LARGEST_KILLING_SPREE")[s]]), len(people))
    check("largest multikill", sum(multikill(g["feed"], s) == column(g, "LARGEST_MULTI_KILL")[s] for g, s in people), len(people))

    if args.exe:
        def run(g):
            return json.loads(subprocess.run([args.exe.resolve(), "deaths", g["path"]], capture_output=True, timeout=30, check=True).stdout)
        same = 0
        for g in games:
            report = run(g)
            feed = [(round(t * 1000), v, k) for t, v, k in g["feed"]]
            # Deaths in the same millisecond have no order between them.
            got = sorted(((d["timeMs"], d["victim"], d["killer"]) for d in report["deaths"]), key=lambda d: d[:2])
            same += report["timeline"] == "ok" and got == feed and [d["timeMs"] for d in report["deaths"]] == [t for t, *_ in feed]
        check("rofl.exe feeds equal to this one", same, len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
