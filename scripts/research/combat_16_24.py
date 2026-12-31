"""Prove 16.24 damage events and spell casts from replay files alone, then compare rofl.exe.

Damage: the target of a hit is the block's own unit, the source is learned from the
killers in the death feed, and the amounts from hits on wards and the damage totals of
one replay. The other replays, the damage types and the scoreboards that keyframes
store once a minute then test it. Casts: the slot is learned from cast totals and
tested on replays left out, on wards and on dead champions. Prints totals and replay
ordinals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-combat.md

    python -I scripts/research/combat_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import accumulate
import json
from math import dist, floor, isfinite
from pathlib import Path
import re
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS
import wards_16_24 as warding

DEATH, RESPAWN, CAST, HIT, STATS = 197, 111, 901, 1268, 539
KILLERS = {0x40000151: "b3b0b2b9bbb8bab5b7b4", 0x4000003d: "afacaed2d1efd0dad9d3"}  # The death study.
OWNERS = bytes.fromhex("84828688949296808c8a")  # The ward study.
R256 = range(256)
# Turret ids, without the top bit, of the map with champion ids from 0x40000151. From the objectives study.
TURRETS = {0x40000000 + int(i, 16) for i in "12b 12e 12f 130 131 135 136 137 139 13a 13b 13d 13e 143 144 145 146 147 148 149 14a 14e".split()}


def rotl(v, n):
    return (v << n | v >> 8 - n) & 255


def swap(v):
    """Exchange each even bit with the odd one above it."""
    return (v & 0x55) << 1 | v >> 1 & 0x55


# Keyframe packet 539: a champion's scoreboard, 3 bytes and 315 big-endian fields. Table and layout: the economy study.
SCORE = bytes(rotl(h ^ 0x26, 2) - 53 & 255 for h in R256)
TAKEN, DEALT, CASTS = (189, 188, 187), (193, 192, 191), (205, 204, 203, 202, 201, 200)
TYPES = ("PHYSICAL", "MAGIC", "TRUE")
COLUMNS = ("SPELL1_CAST", "SPELL2_CAST", "SPELL3_CAST", "SPELL4_CAST", "SUMMON_SPELL1_CAST", "SUMMON_SPELL2_CAST")


def load(path):
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    live, boards, frame = defaultdict(list), defaultdict(dict), 0
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        frame += rec.tag == 2
        for b in rofl.blocks(body):
            if rec.tag == 1 and b.packet in (DEATH, RESPAWN, CAST, HIT, warding.SPAWN):
                live[b.packet].append((b.time, b.param, body[b.start:b.start + b.length]))
            elif rec.tag == 2 and b.packet == STATS:
                boards[frame, b.time][b.param] = body[b.start:b.start + b.length]
    dead = {p for _, p, _ in live[DEATH]}
    base = next(b for b in KILLERS if all(0 <= p - b < 10 for p in dead))
    keys = [(t, [rows[base + s].translate(SCORE) for s in range(10)]) for (_, t), rows in sorted(boards.items()) if all(base + s in rows for s in range(10))]
    return dict(path=path, base=base, players=json.loads(meta["statsJson"]), end=meta["gameLength"] / 1000, keys=keys, **{
        name: live[p] for name, p in dict(deaths=DEATH, back=RESPAWN, casts=CAST, hits=HIT, spawns=warding.SPAWN).items()})


def column(game, name):
    return [int(p[name]) for p in game["players"]]


def varint(value):
    out = []
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + [value])


# --- damage --------------------------------------------------------------------


def learn_target(rows):
    """Tables c - x, x + c and x ^ c that put the block's own id after a second id in nearly every block."""
    good = []
    for name, f in (("c - x", lambda x, c: c - x), ("x + c", lambda x, c: x + c), ("x ^ c", lambda x, c: x ^ c)):
        for c in R256:
            table = bytes(f(x, c) & 255 for x in R256)
            if sum(varint(p & 0xffffff).translate(table) in raw[5:11] for _, p, raw in rows) > 0.99 * len(rows):
                good.append((name, c, table))
    return good


def source_part(table, param, raw):
    """The hidden source id, or None if the target does not follow in exactly one place."""
    mine = varint(param & 0xffffff).translate(table)
    at = [i for i in (5, 6, 7) if raw[i:i + len(mine)] == mine]
    return raw[4:at[0]] if len(at) == 1 else None


def turns():
    """Bit orders made of a rotation and the exchange of neighbouring bits, pairs or both."""
    pairs = lambda v: (v & 0x33) << 2 | v >> 2 & 0x33
    found = {}
    for n in range(8):
        for f in (lambda v: v, swap, pairs, lambda v: pairs(swap(v))):
            found.setdefault(bytes(f(rotl(x, n)) for x in R256))
            found.setdefault(bytes(rotl(f(x), n) for x in R256))
    return list(found)


def learn_source(labels):
    """Every table (turn(x ^ a) + b) ^ c that agrees with all labels, a dict of plain to hidden byte."""
    (x0, h0), (x1, h1), *rest = labels.items()
    found = set()
    for turn in turns():
        for a in R256:
            u0, u1 = turn[x0 ^ a], turn[x1 ^ a]
            for b in R256:
                c = (u0 + b & 255) ^ h0
                if (u1 + b & 255) ^ c == h1 and all((turn[x ^ a] + b & 255) ^ c == h for x, h in rest):
                    found.add(bytes((turn[x ^ a] + b & 255) ^ c for x in R256))
    return found


def learn_amounts(labels):
    """Every table rotl(swap(rotl(x + a, i)) + b, j) ^ c that agrees with all labels."""
    (x0, h0), (x1, h1), *rest = labels
    found = set()
    for i in range(8):
        inner = [swap(rotl(x, i)) for x in R256]
        for j in range(8):
            outer = [rotl(x, j) for x in R256]
            for a in R256:
                u0, u1 = inner[x0 + a & 255], inner[x1 + a & 255]
                for b in R256:
                    c = outer[u0 + b & 255] ^ h0
                    if outer[u1 + b & 255] ^ c == h1 and all(outer[inner[x + a & 255] + b & 255] ^ c == h for x, h in rest):
                        found.add(bytes(outer[inner[x + a & 255] + b & 255] ^ c for x in R256))
    return found


def inverse(table):
    return bytes(table.index(x) for x in R256)


def stored(raw):
    """Whether the amount is in the payload. Four of eight codes say so, picked at random."""
    return (raw[3] & 1, raw[2] >> 6) in ((0, 2), (1, 0), (1, 1), (1, 2))


def amount(table, raw):
    if stored(raw):
        return struct.unpack(">f", raw[-4:].translate(table))[0]
    return {(1, 3): 1.0, (0, 0): 0.0}.get((raw[3] & 1, raw[2] >> 6))


def single(value):
    """Round to the 32-bit float in which the game adds up damage."""
    return struct.unpack("f", struct.pack("f", value))[0]


def sums(game, hits):
    """Damage by type code: taken by each champion, and dealt to enemies or to oneself."""
    taken, dealt = defaultdict(lambda: [0.0] * 10), defaultdict(lambda: [0.0] * 10)
    team = column(game, "TEAM")
    for _, source, target, kind, value in hits:
        if target is not None:
            taken[kind][target] = single(taken[kind][target] + value)
            if source is not None and (source == target or team[source] != team[target]):
                dealt[kind][source] = single(dealt[kind][source] + value)
    return taken, dealt


# --- casts ---------------------------------------------------------------------

# Two bytes that never change, a direction whose height is zero, then the place of
# the caster, the slot unless a code gives it, and the spell.
ANCHOR = re.compile(rb"\xdb\x13.{4,5}?\xaa{4}", re.DOTALL)
STORED = "stored"


def cast_key(raw):
    """What tells the slot: a code in byte 5, or the byte behind the place. None without an anchor."""
    found = ANCHOR.search(raw, 28)
    if not found:
        return None
    code = raw[5] & 14
    return (STORED, raw[found.end() + 16]) if code in (0, 2, 8, 10) else (code, None)


def learn_slots(games):
    """For each cast column the key whose counts per player come closest."""
    keys = set().union(*(g["keyed"] for g in games))
    def miss(key, name):
        return sum(abs(g["keyed"][key][s] - n) if key in g["keyed"] else n for g in games for s, n in enumerate(column(g, name)))
    return [min(sorted(keys, key=str), key=lambda k: miss(k, name)) for name in COLUMNS]


def number(key):
    """The game's own slot number of a stored byte, by the rule the learned ones follow."""
    return (0xd4 - key[1] & 255) / 2


# --- all of it -----------------------------------------------------------------


def running(events, times):
    """32-bit sum of (time, value), in file order, up to and including each time."""
    events = sorted(events, key=lambda e: e[0])
    at, total = [t for t, _ in events], [0, *accumulate((v for _, v in events), lambda a, b: single(a + b), initial=0)][1:]
    return [total[bisect_right(at, t)] for t in times]


def recalls(games, positions, slot):
    """What happens after a recall cast away from home, and after a trinket cast as the control."""
    seen, trinket = Counter(), Counter()
    for g, report in zip(games, positions):
        if g["base"] != 0x40000151:  # The other mode.
            continue
        for s, player in enumerate(report["players"]):
            path = player["positions"]
            home = next(p for p in path if p)
            at = lambda t: path[round(t)] if round(t) < len(path) else None
            for t, who, key in g["cast"]:
                if who != s or key not in ((STORED, 0xd4 - 26), (STORED, 0xd4 - 24)):
                    continue
                start = at(t)
                if not start or dist(start, home) < 2000:
                    seen["cast at home"] += key[1] == 0xd4 - 26
                    continue
                arrived = any((p := at(t + d)) and dist(p, home) < 1500 for d in range(1, 13))
                if key[1] == 0xd4 - 24:
                    trinket["home within 12 s"] += arrived
                    trinket["all"] += 1
                elif arrived:
                    seen["home within 12 s"] += 1
                else:
                    broken = (any((p := at(t + d)) and dist(p, start) > 60 for d in range(1, 9))
                              or any(slot(g, p) == s and t < x <= t + 8.2 for x, p, _ in g["hits"])
                              or any(o == s and t < c <= t + 8.2 for c, o, _ in g["cast"]))
                    seen["moved, hit or cast within 8 s" if broken else "not explained"] += 1
    print("recall casts:", dict(seen), "| trinket casts away from home that are home within 12 s:", f"{trinket['home within 12 s']} of {trinket['all']}")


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
    people = [(g, s) for g in games for s in range(10)]
    slot = lambda g, unit: unit - g["base"] if 0 <= unit - g["base"] < 10 else None
    for g in games:
        wide, codes = g["base"] == 0x40000151, bytes.fromhex(KILLERS[g["base"]])
        g["falls"] = [(t, p - g["base"], codes.find(raw[-2 if wide else -1])) for t, p, raw in g["deaths"]]

    print("\nDamage")
    every = [h for g in games for h in g["hits"]]
    target = learn_target(every[::len(every) // 2000])
    check("tables for the target", len(target), 1)
    print(f"  hidden = {target[0][0]}, c = {target[0][1]:#x}")
    target = target[0][2]
    # The last hit on a dying champion comes from its killer. Learn that from odd replays only.
    votes, last = defaultdict(Counter), []
    for i, g in enumerate(games):
        mine = defaultdict(list)
        for t, p, raw in g["hits"]:
            if slot(g, p) is not None:
                mine[p - g["base"]].append((t, p, raw))
        for t, victim, killer in g["falls"]:
            near = [h for h in mine[victim] if t - 0.1 <= h[0] <= t + 0.02]
            if killer >= 0 and near:
                last.append((i, g["base"] + killer, near[-1]))
                hidden, plain = source_part(target, *near[-1][1:]), varint(g["base"] + killer & 0xffffff)
                if (i % 2 or g["base"] != 0x40000151) and hidden and len(hidden) == len(plain):
                    for x, h in zip(plain, hidden):
                        votes[x][h] += 1
    source = learn_source({x: v.most_common(1)[0][0] for x, v in votes.items()})
    check("tables for the source", len(source), 1)
    source = inverse(source.pop())

    def ids(param, raw):
        """Source unit, or None if the ids do not read to the end of the target."""
        value = shift = 0
        for at in range(4, 8):
            value |= (source[raw[at]] & 127) << shift
            shift += 7
            if source[raw[at]] < 128:
                break
        mine = varint(param & 0xffffff).translate(target)
        return 0x40000000 + value if raw[at + 1:at + 1 + len(mine)] == mine else None

    named = 0
    for g in games:
        g["from"] = [ids(p, raw) for _, p, raw in g["hits"]]
        named += sum(u is not None for u in g["from"])
    check("blocks that name their own unit as the target", named, len(every))
    held = [(ids(p, raw), k) for i, k, (_, p, raw) in last if not i % 2 and games[i]["base"] == 0x40000151]
    print(f"last hit within 0.1 s of a death is by the killer, replays left out of the learning: {sum(a == b for a, b in held)} of {len(held)}")

    # Destroying a ward is one hit of 9,999. Its hidden bytes are the commonest on trinkets.
    tails = Counter()
    for g in games:
        wards = {p for _, p, raw in g["spawns"] if warding.name_of(raw) == "YellowTrinket"}
        tails.update(raw[-4:] for _, p, raw in g["hits"] if p in wards and stored(raw))
    tables = [inverse(t) for t in learn_amounts(list(zip(struct.pack(">f", 9999.0), tails.most_common(1)[0][0])))]
    first = games[0]
    own = [(slot(first, u), slot(first, p), raw) for (_, p, raw), u in zip(first["hits"], first["from"]) if slot(first, p) is not None]
    def miss(table, players):
        got = Counter()
        for _, p, raw in own:
            if p in players:
                value = amount(table, raw) or 0
                got[p] += value if 0 <= value < 1e6 else 1e6
        return sum(abs(got[p] - column(first, "TOTAL_DAMAGE_TAKEN")[p]) for p in players)
    few = sorted(tables, key=lambda t: miss(t, (0,)))[:20]
    rank = sorted((miss(t, range(10)), t) for t in few)
    print(f"tables for the amount: {len(tables)} fit the wards. Damage taken in the first replay misses by {rank[0][0]:.0f}, then {rank[1][0]:,.0f}")
    plain = rank[0][1]

    values = [amount(plain, raw) for *_, raw in every]
    kept = [v for v, (*_, raw) in zip(values, every) if stored(raw)]
    check("stored amounts that are finite and not negative", sum(isfinite(v) and v >= 0 for v in kept), len(kept))
    for g in games:
        g["dmg"] = [(t, slot(g, u), slot(g, p), raw[0] >> 3, amount(plain, raw)) for (t, p, raw), u in zip(g["hits"], g["from"]) if slot(g, p) is not None]
    check("hits on champions with an unknown amount", sum(h[4] is None for g in games for h in g["dmg"]), 0)
    print("hits on champions:", sum(len(g["dmg"]) for g in games))
    taken, _ = sums(first, first["dmg"])
    kinds = [min(taken, key=lambda k: sum(abs(a - b) for a, b in zip(taken[k], column(first, f"{name}_DAMAGE_TAKEN")))) for name in TYPES]
    print("type codes learned from the first replay:", dict(zip(TYPES, kinds)))
    exact = Counter()
    for g in games:
        taken, dealt = sums(g, g["dmg"])
        for name, kind in zip(TYPES, kinds):
            exact["taken"] += sum(floor(a) == b for a, b in zip(taken[kind], column(g, f"{name}_DAMAGE_TAKEN")) if g is not first)
            exact["dealt"] += sum(floor(a) == b for a, b in zip(dealt[kind], column(g, f"{name}_DAMAGE_DEALT_TO_CHAMPIONS")))
    check("damage taken by player and type, exact, replays left out of the learning", exact["taken"], 30 * (len(games) - 1))
    check("damage to champions by player and type, exact, never used in the learning", exact["dealt"], 30 * len(games))
    exact = Counter()
    field = lambda raw, i, form: struct.unpack_from(form, raw, 3 + 4 * i)[0]
    for g in games:
        times, team = [t for t, _ in g["keys"]], column(g, "TEAM")
        for s in range(10):
            for kind, a, b in zip(kinds, TAKEN, DEALT):
                got = running([(t, v) for t, _, p, k, v in g["dmg"] if p == s and k == kind], times)
                exact["taken"] += sum(abs(v - field(rows[s], a, ">f")) <= 1.01 for v, (_, rows) in zip(got, g["keys"]))
                got = running([(t, v) for t, u, p, k, v in g["dmg"] if u == s and k == kind and (p == s or team[p] != team[s])], times)
                exact["dealt"] += sum(abs(v - field(rows[s], b, ">f")) <= 1.01 for v, (_, rows) in zip(got, g["keys"]))
                exact["all"] += len(times)
    print(f"the same, within 1.01, in the scoreboards of the keyframes: taken {exact['taken']:,} and to champions {exact['dealt']:,} of {exact['all']:,}")

    exact = Counter()
    for g in games:
        for s in range(10):
            mine = [(u, value) for (_, p, raw), u in zip(g["hits"], g["from"]) if slot(g, p) == s for value in [amount(plain, raw)]]
            for name, who in (("CHAMPIONS", lambda u: slot(g, u) is not None), ("BUILDINGS", TURRETS.__contains__)):
                if name == "CHAMPIONS" or g["base"] == 0x40000151:
                    total = 0
                    for u, value in mine:
                        total = single(total + value) if who(u) else total
                    exact[name] += floor(total) == floor(float(g["players"][s][f"TOTAL_DAMAGE_TAKEN_FROM_{name}"]))
                    exact[name, "all"] += 1
    for name, by in (("CHAMPIONS", "champions"), ("BUILDINGS", "turrets")):
        check(f"players whose hits by {by} add up to TOTAL_DAMAGE_TAKEN_FROM_{name}", exact[name], exact[name, "all"])

    print("\nCasts")
    found = 0
    for g in games:
        g["keyed"], g["cast"], g["released"] = defaultdict(lambda: [0] * 10), [], 0
        for t, p, raw in g["casts"]:
            if (s := slot(g, p)) is None:
                continue
            found += len(ANCHOR.findall(raw, 28)) != 1
            if raw[0] != 0xe4:
                g["released"] += 1
                continue
            key = cast_key(raw)
            g["keyed"][key][s] += 1
            g["cast"].append((t, s, key))
    check("casts without exactly one anchor", found, 0)
    slots = learn_slots(games)
    print("slot Q W E R D F is told by:", " ".join(f"{k[1]:02x}" if k[0] == STORED else f"code {k[0]:x}" for k in slots),
          "| releases of charged spells, not counted:", sum(g["released"] for g in games))
    check("the same with each replay left out", sum(learn_slots([o for o in games if o is not g]) == slots for g in games), len(games))
    check("stored bytes are 0xd4 - 2 * slot for R, D and F", sum(number(k) == n for n, k in zip((3, 4, 5), slots[3:])), 3)
    over, missing = 0, Counter()
    for g in games:
        lost = [[n - g["keyed"][key][s] for s, n in enumerate(column(g, name))] for name, key in zip(COLUMNS, slots)]
        g["missing"] = [list(row) for row in zip(*lost)]
        over += sum(n < 0 for row in lost for n in row)
        g["share"] = sum(map(sum, lost)) / sum(sum(column(g, name)) for name in COLUMNS)
        for letter, row in zip("QWERDF", lost):
            missing[letter] += sum(row)
            missing[letter, "exact"] += row.count(0)
    check("players and slots with more casts than the scoreboard", over, 0)
    print("players of", len(people), "with exactly as many casts:", {k: missing[k, "exact"] for k in "QWERDF"})
    print("casts only the scoreboard has:", {k: missing[k] for k in "QWERDF"}, "of", sum(sum(column(g, name)) for g in games for name in COLUMNS),
          "| largest share in a replay", f"{max(g['share'] for g in games):.1%}")
    exact = Counter()
    for g in games:
        times = [t for t, _ in g["keys"]]
        for s in range(10):
            for letter, key, i in zip("QWERDF", slots, CASTS):
                got = running([(t, 1) for t, p, k in g["cast"] if p == s and k == key], times)
                want = [field(rows[s], i, ">I") for _, rows in g["keys"]]
                exact[letter] += sum(a - b == c - d for a, b, c, d in zip(got, [0, *got], want, [0, *want]))
                exact[letter, "all"] += len(times)
    print("minutes with exactly as many casts as in the keyframes:", {k: exact[k] for k in "QWERDF"}, "of", exact["Q", "all"])
    dead = spent = total = 0
    for g in games:
        for t, s, _ in g["falls"]:
            up = min((b for b, p, _ in g["back"] if p - g["base"] == s and b > t), default=g["end"])
            spent += up - t
            dead += sum(p == s and t + 0.05 < c < up - 0.05 for c, p, _ in g["cast"])
        total += 10 * g["end"]
    print(f"casts by a dead champion: {dead} of {sum(len(g['cast']) for g in games):,}. Champions are dead {spent / total:.1%} of the time")
    placed = Counter()
    for g in games:
        for t, _, raw in g["spawns"]:
            name, owner = warding.name_of(raw), OWNERS.find(raw[-19])
            if name in ("YellowTrinket", "BlueTrinket", "SightWard"):
                want = (12,) if name != "SightWard" else range(6, 12)
                placed[name] += 1
                placed[name, "cast"] += any(s == owner and k[0] == STORED and number(k) in want and -0.05 <= t - c <= 0.05 for c, s, k in g["cast"])
    check("trinket wards that appear with a cast from slot 12 of their owner", placed["YellowTrinket", "cast"] + placed["BlueTrinket", "cast"],
          placed["YellowTrinket"] + placed["BlueTrinket"])
    check("item wards that appear with a cast from slots 6 to 11 of their owner", placed["SightWard", "cast"], placed["SightWard"])

    if args.exe:
        def run(job):
            # The errors of subprocess show the command, and with it the match id in the file name.
            try:
                p = subprocess.run([args.exe.resolve(), job[0], job[1]["path"]], capture_output=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired) as e:
                sys.exit(f"rofl.exe {job[0]} did not finish on replay {games.index(job[1])}: {type(e).__name__}")
            if p.returncode:
                sys.exit(f"rofl.exe {job[0]} failed on replay {games.index(job[1])}: {p.stderr.decode(errors='replace').strip()}")
            return json.loads(p.stdout)
        with ThreadPoolExecutor(3) as pool:
            damage = list(pool.map(run, [("damage", g) for g in games]))
            casts = list(pool.map(run, [("casts", g) for g in games]))
        ms, kind = lambda t: floor(t * 1000 + 0.5), dict(zip(kinds, ("physical", "magic", "true")))
        want = [[dict(timeMs=ms(t), source=u, target=p, kind=kind[k], amount=floor(v * 100 + 0.5) / 100) for t, u, p, k, v in g["dmg"]] for g in games]
        check("rofl.exe damage equal to this", sum(r["timeline"] == "ok" and r["hits"] == w for r, w in zip(damage, want)), len(games))
        recalls(games, list(ThreadPoolExecutor(2).map(run, [("positions", g) for g in games])), slot)
        label = {**dict(zip(slots, "QWERDF")), (STORED, 0xd4 - 24): "trinket", (STORED, 0xd4 - 26): "recall", **{(STORED, 0xd4 - 2 * n): "item" for n in range(6, 12)}}
        want = [[dict(timeMs=ms(t), slot=s, spell=label.get(k)) for t, s, k in g["cast"]] for g in games]
        named = lambda row: dict(zip("QWERDF", row), total=sum(row))
        check("rofl.exe casts equal to these", sum(r["timeline"] == "ok" and r["casts"] == w and [p["missing"] for p in r["players"]] == [named(m) for m in g["missing"]]
                                                  and r["missing"] == named([sum(c) for c in zip(*g["missing"])]) for r, w, g in zip(casts, want, games)), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
