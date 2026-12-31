"""Prove the 16.24 ward timeline from replay files alone, then compare rofl.exe.

Wards appear in the packet that creates every unit. It writes a unit's name in one
of three ways, picked at random. The ward names below are checked letter by letter,
the owner byte is learned from the scoreboard, and the coordinates from units whose
exact place the movement packet gives. Ranges, durations and remains then test the
result. Prints totals and replay ordinals only, never player names. Needs Python
3.14+, no packages. Findings: docs/research/16.24-wards.md

    python -I scripts/research/wards_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
import json
from math import floor, isfinite, sqrt
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl

SPAWN, NAME_AT = 1248, 8
REMAINS = "S5Test_WardCorpse"
# Hidden bytes of each name: as written, reversed, and taken from both ends in turn.
NAMES = {
    "YellowTrinket": ("a52daeae67e256c65b70062d53", "e5b746fc5a1c1204873939b70e", "e0b4e8e8f53bf53906901ca8bf"),
    "SightWard": ("a25bd0e353cae4c628", "ab1cf202e56ea75a3b", "18f190a8238b8c2bb4"),
    "BlueTrinket": ("d5aee82d56c65b70062d53", "e5b746fc5a1c12b7f539de", "a4b4f5e87f3be839bf90a8"),
    "JammerDevice": ("7be49d9d2dc6ef2de65b3d2d", "b7db5a84b7d21cb73d3df259", "dde88b5bcb90cb43e8e8a863"),
    REMAINS: ("a269562d4e53bfcae4c6283c67c63b4e2d", "b719301c876bab1cf20269e519b7120b3b", "18e85886bfc9e8a88606b45a2cf12ba88b"),
}
HIDDEN = {bytes.fromhex(h): name for name, forms in NAMES.items() for h in forms}


def ends_in_turn(text):
    half = (len(text) + 1) // 2
    out = [""] * len(text)
    out[::2], out[1::2] = text[:half], text[half:][::-1]
    return "".join(out)


def letters_agree():
    """Each way of writing must give a letter one byte in all names, and no byte two letters."""
    for form, order in enumerate((str, lambda s: s[::-1], ends_in_turn)):
        pairs = {(c, b) for name, forms in NAMES.items() for c, b in zip(order(name), bytes.fromhex(forms[form]), strict=True)}
        if len({c for c, _ in pairs}) != len(pairs) or len({b for _, b in pairs}) != len(pairs):
            return False
    return True


def load(path):
    game = moving.load(path)
    if not game:
        return None
    data = path.read_bytes()
    start, end, _, meta = rofl.envelope(data)
    game["players"], game["spawns"] = json.loads(meta["statsJson"]), []
    for rec in rofl.records(data, start, end):
        if rec.tag == 1:
            body = rofl.inflate(rec)
            game["spawns"] += [(b.time, b.param, body[b.start:b.start + b.length]) for b in rofl.blocks(body) if b.packet == SPAWN]
    return game


def name_of(raw):
    return next((HIDDEN[raw[NAME_AT:NAME_AT + n]] for n in (9, 11, 12, 13, 17) if raw[NAME_AT:NAME_AT + n] in HIDDEN), None)


def labels(table, game):
    """Spawns whose unit reports an exact place within 0.4 s, and the champion paths."""
    first = {}
    for time, raw in game["moves"]:
        found = moving.readings(raw, table)
        for unit, _, points in found[0][1] if len(found) == 1 else ():
            if points:
                first.setdefault(unit, (time, points[0]))
    known = [(raw, *first[unit][1]) for time, unit, raw in game["spawns"]
             if unit in first and -0.05 <= first[unit][0] - time <= 0.4]
    return known, moving.follow(table, game)[5]


def learn_places(known):
    """Table for the coordinate floats, from the two top bytes of each."""
    votes = defaultdict(Counter)
    for raw, *place in known:
        for value, at in zip(place, (-9, -5)):
            if value > 0:
                plain = struct.pack("<f", value)
                votes[raw[at]][plain[3]] += 1
                votes[raw[at - 1]][plain[2]] += 1
    # Strongest claims first, and no plain byte twice.
    claims = sorted(((n / sum(v.values()), n, hidden, plain) for hidden, v in votes.items() for plain, n in v.items()), reverse=True)
    table = {}
    for _, _, hidden, plain in claims:
        if hidden not in table and plain not in table.values():
            table[hidden] = plain
    return table


def place(table, raw):
    return struct.unpack("<ff", raw.translate(table)[-12:-4])


def learn_owners(games):
    table = {}
    for slot in range(10):
        fit = [b for b in set().union(*(g["owners"] for g in games)) if all(g["owners"][b] == g["placed"][slot] for g in games)]
        if len(fit) == 1:
            table[fit[0]] = slot
    return table


def apart(a, b):
    return sqrt((a[0] - b[0]) * (a[0] - b[0]) + (a[1] - b[1]) * (a[1] - b[1]))


def timeline(game, owners, table):
    """Wards in order, ended by the remains that appear on the same spot."""
    wards = []
    for time, _, raw in game["spawns"]:
        name, owner = name_of(raw), owners.get(raw[-19])
        if name is None or owner is None:
            continue
        here, now = place(table, raw), floor(time * 1000 + 0.5)
        if name != REMAINS:
            wards.append(dict(kind=name, owner=owner, placedMs=now, endedMs=None, at=here))
            continue
        own = [w for w in wards if w["owner"] == owner]
        # A ward can leave two remains at once.
        if any(w["endedMs"] == now for w in own):
            continue
        near = min((w for w in own if w["endedMs"] is None), key=lambda w: apart(w["at"], here), default=None)
        if near and apart(near["at"], here) < 300:
            near["endedMs"] = now
    return wards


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

    if not letters_agree():
        sys.exit("The hidden names contradict each other")
    with ProcessPoolExecutor(6) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        low, _ = moving.solve([moving.lives(g) for g in games])
        steps = bytes(low[b] for b in range(256))
        found = list(pool.map(partial(labels, steps), games))

    count = lambda g, field: [int(p[field]) for p in g["players"]]
    for g in games:
        g["wards"] = [(n, raw) for _, _, raw in g["spawns"] if (n := name_of(raw)) not in (None, REMAINS)]
        g["owners"], g["placed"] = Counter(raw[-19] for _, raw in g["wards"]), count(g, "WARD_PLACED")
    check("replays whose wards equal WARD_PLACED", sum(len(g["wards"]) == sum(g["placed"]) for g in games), len(games))
    check("replays whose control wards equal WARD_PLACED_DETECTOR",
          sum(sum(n == "JammerDevice" for n, _ in g["wards"]) == sum(count(g, "WARD_PLACED_DETECTOR")) for g in games), len(games))
    print("wards:", sum(len(g["wards"]) for g in games), dict(Counter(n for g in games for n, _ in g["wards"])))

    warded = [g for g in games if g["wards"]]
    check("replays with wards share one first champion id", len({g["base"] for g in warded}), 1)
    owners = learn_owners(warded)
    check("owner bytes", len(owners), 10)
    print("owner of slot 0 to 9:", " ".join(f"{b:02x}" for b, _ in sorted(owners.items(), key=lambda o: o[1])))
    exact = 0
    for g in warded:
        held = {s: b for b, s in learn_owners([o for o in warded if o is not g]).items()}
        exact += sum(s in held and g["owners"][held[s]] == g["placed"][s] for s in range(10))
    check("player totals exact in replays left out of the learning", exact, 10 * len(warded))
    right = sum(Counter(owners[raw[-19]] for n, raw in g["wards"] if n == "JammerDevice")[s] == count(g, "WARD_PLACED_DETECTOR")[s]
                for g in warded for s in range(10))
    check("control wards exact per player, not used in the learning", right, 10 * len(warded))

    known = [k for part, _ in found for k in part]
    table = learn_places(known)
    check("coordinate bytes", len(table), 256)
    if bad:
        sys.exit(1)
    table = bytes(table[b] for b in range(256))
    print("coordinate table, hidden 00 to ff:", table.hex())
    miss = sorted(apart(place(table, raw), (x, z)) for raw, x, z in known if all(map(isfinite, place(table, raw))))
    print(f"spawn to first movement, {len(known):,} units:", ", ".join(f"{q:.0%} {miss[int(len(miss) * q)]:.1f}" for q in (0.5, 0.9)))

    reach, life, open_end, left = defaultdict(list), defaultdict(list), [], 0
    for g, (_, paths) in zip(games, found):
        g["timeline"] = timeline(g, owners, table)
        for w in g["timeline"]:
            path = paths[w["owner"]]
            i = bisect_right([t for t, *_ in path], w["placedMs"] / 1000) - 1
            if i >= 0:
                reach[w["kind"]].append(apart(w["at"], moving.walk(path[i], w["placedMs"] / 1000)))
            left += not all(-120 <= v <= 15120 for v in w["at"])
            if w["endedMs"] is None:
                open_end.append((g["end"] - w["placedMs"]) / 1000)
            else:
                life[w["kind"]].append((w["endedMs"] - w["placedMs"]) / 1000)
    check("wards off the map", left, 0)
    for name in reach:
        r, l = sorted(reach[name]), sorted(life[name])
        print(f"{name}: from its owner 50% {r[len(r) // 2]:.0f}, 95% {r[int(len(r) * .95)]:.0f}, most {r[-1]:.0f}."
              f" Lasted 50% {l[len(l) // 2]:.0f} s, 95% {l[int(len(l) * .95)]:.0f} s, most {l[-1]:.0f} s")
    open_end.sort()
    print(f"wards without an end: {len(open_end)}, placed before the end of the game by", " ".join(f"{t:.0f}" for t in open_end))

    if args.exe:
        def run(g):
            return json.loads(subprocess.run([args.exe.resolve(), "wards", g["path"]], capture_output=True, timeout=60, check=True).stdout)
        with ThreadPoolExecutor(4) as pool:
            reports = list(pool.map(run, games))
        want = [[dict(placedMs=w["placedMs"], endedMs=w["endedMs"], owner=w["owner"], kind=w["kind"],
                      x=floor(w["at"][0] + 1000.5) - 1000, z=floor(w["at"][1] + 1000.5) - 1000) for w in g["timeline"]] for g in games]
        check("rofl.exe wards equal to these", sum(r["timeline"] == "ok" and r["wards"] == w for r, w in zip(reports, want)), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
