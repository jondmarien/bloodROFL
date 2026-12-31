"""Prove 16.24 shields of champions from replay files alone.

Packet 693 holds the health of a champion and, in the same group, fields whose meaning is
not known. Damage (packet 1268) holds what health lost. So a field that is a shield makes a
sharp prediction: while it stands, health does not fall. The field is chosen on the first
replay and tested on the others. Prints totals only, never names. Needs Python 3.14+, no
packages. Findings: docs/research/16.24-shields.md

    python -I scripts/research/shields_16_24.py DIR [DIR ...] --expect 10
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).parent))
import health_16_24 as health
import rofl_16_24 as rofl
from combat_16_24 import KILLERS, amount
from deaths_16_24 import BUILDS

GROUP, FIELDS = 5, range(2, 10)  # Field 10 is the first that is no float, so all before it can be read.
TYPES = {19: "physical", 20: "magic", 22: "true"}  # The damage study.
KINDS = tuple(TYPES.values())


def load(path):
    data = rofl.read(path)
    try:
        start, end, version, _ = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    state, keys, hits, dead = [], [], defaultdict(list), []
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            raw = body[b.start:b.start + b.length]
            if b.packet == health.STATE:
                (state if rec.tag == 1 else keys).append((b.time, raw))
            elif rec.tag == 1 and b.packet == health.HIT:
                hits[b.param].append((b.time, amount(health.AMOUNT, raw) or 0.0, TYPES.get(raw[0] >> 3, "?")))
            elif rec.tag == 1 and b.packet == health.DEATH:
                dead.append((b.time, b.param))
    base = next(b for b in KILLERS if all(0 <= p - b < 10 for _, p in dead))
    return dict(base=base, state=state, keys=keys, dead=dead, hits={u: hits[u] for u in range(base, base + 10)})


def own(game, table, blocks):
    """(time, slot, values of the fields 0 to 9) for each champion in each block."""
    for t, raw in blocks:
        for unit, groups in (health.readings(table, raw) or [[]])[0]:
            if 0 <= unit - game["base"] < 10 and GROUP in groups:
                yield t, unit - game["base"], health.first(groups, GROUP, 10)


def test(table, game):
    paths, now = [[] for _ in range(10)], [[None] * 10 for _ in range(10)]
    for t, s, sent in own(game, table, game["state"]):
        now[s] = [old if new is None else new for old, new in zip(now[s], sent)]
        paths[s].append((t, now[s]))
    count = Counter()
    for s, path in enumerate(paths):
        hits = game["hits"][game["base"] + s]
        for (t0, a), (t1, b) in zip(path, path[1:]):
            if t1 - t0 > 1:
                continue
            lost = Counter()
            for _, much, kind in hits[bisect_right(hits, t0 + 1e-4, key=lambda h: h[0]):bisect_right(hits, t1 + 1e-4, key=lambda h: h[0])]:
                lost[kind] += much
            hurt = [k for k in KINDS if lost[k] > 0.5]
            for f in ("all", *FIELDS):
                if f == "all" or (a[f] or 0) > 1 and (b[f] or 0) > 1:
                    count[f, "steps"] += 1
                    count[f, "hurt"] += bool(hurt)
                    count.update((f, k) for k in hurt)
        for f in FIELDS:
            count[f, "values"] += len(path)
            count[f, "negative"] += sum((v[f] or 0) < 0 for _, v in path)
            count[f, "most"] = int(max((v[f] or 0 for _, v in path), default=0))
    for t, unit in game["dead"]:
        path = paths[unit - game["base"]]
        near = [v for x, v in path[bisect_left(path, t - 0.15, key=lambda p: p[0]):] if x <= t + 0.15]
        for f in FIELDS:
            count[f, "deaths"] += 1
            count[f, "gone at death"] += any(v[0] == 0 and not v[f] for v in near)
    for t, s, sent in own(game, table, game["keys"]):
        i = bisect_right(paths[s], t + 1e-4, key=lambda p: p[0])
        if i:
            for f in FIELDS:
                if (sent[f] or 0) > 0:
                    count[f, "keyframes"] += 1
                    count[f, "keyframes same"] += sent[f] in (paths[s][i - 1][1][f], paths[s][min(i, len(paths[s]) - 1)][1][f])
    return count


def rate(count, field, what):
    return count[field, what] / max(1, count[field, "steps"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    args = parser.parse_args()
    bad = []

    def check(name, ok, text):
        print(f"{name}: {text}")
        if not ok:
            bad.append(name)

    with ProcessPoolExecutor(3) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games) == args.expect, len(games))
        if bad:
            sys.exit(1)
        table = health.learn_table(games[0]["state"])[0]
        first, *rest = pool.map(partial(test, table), games)
    held = sum(rest, Counter())
    print("share of steps in which health fell, first replay:", f"any {rate(first, 'all', 'hurt'):.1%},", ", ".join(
        f"field {f} stands {rate(first, f, 'hurt'):.1%} of {first[f, 'steps']:,}" for f in FIELDS if first[f, "steps"]))
    usual = {k: rate(first, "all", k) for k in KINDS}
    # A shield against one type stops that type only. Few steps prove nothing.
    stops = {f: [k for k in KINDS if first[f, "steps"] * usual[k] >= 20 and rate(first, f, k) < usual[k] / 10] for f in FIELDS}
    print("damage each field stops there:", {f: k for f, k in stops.items() if k})
    print("From here on without the replay used for the choice")
    for f in FIELDS:
        n = held[f, "steps"]
        if n:
            print(f"field {f}: stands in {n:,} steps,", ", ".join(f"{k} {held[f, k]:,} (usual {n * rate(held, 'all', k):,.0f})" for k in KINDS),
                  f"| gone at death {held[f, 'gone at death']:,} of {held[f, 'deaths']:,} | keyframes same {held[f, 'keyframes same']:,} of {held[f, 'keyframes']:,}",
                  f"| negative {held[f, 'negative']}")
    chosen = min((f for f in FIELDS if first[f, "steps"] >= 1000), key=lambda f: rate(first, f, "hurt"))
    ratio = rate(held, chosen, "hurt") / rate(held, "all", "hurt")
    worst = max(rate(c, chosen, "hurt") / rate(c, "all", "hurt") for c in rest if c[chosen, "steps"] >= 200)
    check(f"field {chosen} is the shield: health falls that much less often while it stands", ratio < 0.05, f"{ratio:.1%} of usual, worst replay {worst:.1%}")
    if bad:
        print("FAILED:", ", ".join(bad))
        sys.exit(1)


if __name__ == "__main__":
    main()