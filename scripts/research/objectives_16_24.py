"""Prove the 16.24 objectives timeline from replay files alone, then compare rofl.exe.

Epic monsters come from the packet that announces them (1190) and the one in which
the monster dies (1137), turrets from 1015, inhibitors and the nexus from 969. The
killer is written as in the champion deaths, so that table is reused, not learned.
Scoreboard, keyframes, champion positions, name lengths and the timers of the game
then test the result. Prints totals only, never player names or payloads. Needs
Python 3.14+, no packages. Findings: docs/research/16.24-objectives.md

    python -I scripts/research/objectives_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from itertools import permutations
import json
from math import floor, hypot
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl

BASE = 0x40000151
EPIC, DIES, DRAGON, CREATED, TURRET, FELL, BUILDING, MINION, HIT = 1190, 1137, 759, 627, 1015, 55, 969, 1225, 1268
NAMED, STATE = 52, 388  # keyframes: a turret with its name, a value of each unit
SLOTS = bytes.fromhex("b3b0b2b9bbb8bab5b7b4")  # from the death study, followed by 10

# Hidden type of each epic monster: class byte and the hash of its name.
MONSTERS = {
    "e09c4d22ff": "SRU_Dragon_Fire", "e0a602488d": "SRU_Dragon_Water", "e0b4f5b951": "SRU_Dragon_Earth",
    "e032590f9a": "SRU_Dragon_Hextech", "e0022d320c": "SRU_Dragon_Chemtech", "e049df36d0": "SRU_Dragon_Elder",
    "d3c7d562fa": "SRU_Baron", "f072e480f1": "SRU_RiftHerald", "f0e0e0e0e0": "SRU_Horde",
}
# The names as the creation packet hides them: reversed in two tables, and from both
# ends in turn in a third. Only the spellings that occur in the replays.
SPELLINGS = {
    "sru_dragon_fire": ("a23915d959480ecd953966594a398c", "4ed6a6e652b22d182ed622520bd68f", "9117e1e1580c93ff8f93e189777f61"),
    "sru_dragon_water": ("39a2f2956b59480ecd953966594a398c", "", "91e1e117582793778faae1937789617f"),
    "sru_dragon_earth": ("7ff23995a259480ecd953966594a398c", "fa76d62e4e52b22d182ed622520bd68f", "91cee12758e193778f17e1937789617f"),
    "sru_dragon_hextech": ("7feaa2f2f3a27f59480ecd953966594a398c", "fa2b4e763b4efa52b22d182ed622520bd68f", "91cee1ef581793278f11e11777ce61937f89"),
    "sru_dragon_chemtech": ("7feaa2f230a27fea59480ecd953966594a398c", "fa2b4e76df4efa2b52b22d182ed622520bd68f", "91cee1ef581793278f2fe11777ce61ef7f9389"),
    "sru_dragon_elder": ("39a26657a259480ecd953966594a398c", "", ""),
    "SRU_Baron": ("480e39951a59e54174", "b22dd62ef452261643", "2389cb7ffde19377b5"),
    "SRU_RiftHerald": ("66579539a218f2d9154159e54174", "22eb2ed64e5076e6a61652261643", "238fcbc5fd7793e1cb170ca7ff27"),
    "SRU_Horde": ("a266390e1859e54174", "4e22d62d5052261643", "2317cb8ffde1937fa7"),
}

STATS = {"DRAGON_KILLS": "SRU_Dragon", "BARON_KILLS": "SRU_Baron", "RIFT_HERALD_KILLS": "SRU_RiftHerald", "HORDE_KILLS": "SRU_Horde"}

# Building id, low 9 bits: owner, lane, tier and the public place on the map.
PLACES = {
    0x12f: (100, "top", "outer", 981, 10441), 0x14e: (100, "top", "inner", 1512, 6699), 0x145: (100, "top", "inhibitor", 1169, 4287),
    0x146: (100, "mid", "outer", 5846, 6396), 0x130: (100, "mid", "inner", 5048, 4812), 0x131: (100, "mid", "inhibitor", 3651, 3696),
    0x149: (100, "bot", "outer", 10504, 1029), 0x12b: (100, "bot", "inner", 6919, 1483), 0x12e: (100, "bot", "inhibitor", 4281, 1253),
    0x137: (100, "mid", "nexus", 1960, 2040), 0x13d: (100, "mid", "nexus", 1960, 2040),
    0x144: (200, "top", "outer", 4318, 13875), 0x13a: (200, "top", "inner", 7943, 13411), 0x139: (200, "top", "inhibitor", 10481, 13650),
    0x143: (200, "mid", "outer", 8955, 8510), 0x136: (200, "mid", "inner", 9767, 10113), 0x148: (200, "mid", "inhibitor", 11134, 11207),
    0x147: (200, "bot", "outer", 13866, 4505), 0x13e: (200, "bot", "inner", 13327, 8226), 0x13b: (200, "bot", "inhibitor", 13624, 10572),
    0x135: (200, "mid", "nexus", 12830, 12850), 0x14a: (200, "mid", "nexus", 12830, 12850),
}
INHIBITORS = {
    0x12d: (100, "top", 1171, 3571), 0x134: (100, "mid", 3203, 3208), 0x140: (100, "bot", 3452, 1236),
    0x141: (200, "top", 11261, 13676), 0x132: (200, "mid", 11598, 11667), 0x142: (200, "bot", 13604, 11316),
}
NEXUS = {0x14f: 100, 0x14b: 200}
# Plain byte of the source id in 1268, from the combat study.
SOURCE = bytes((lambda v: ((v & 0x55) << 1 | v >> 1 & 0x55) ^ 0x27)((h ^ 0x0c) - 9 & 255) for h in range(256))


def sdbm(name):
    value = 0
    for c in name.lower().encode():
        value = (value * 65599 + c) & 0xFFFFFFFF
    return value.to_bytes(4, "big")


def ends_in_turn(text):
    half = (len(text) + 1) // 2
    out = [""] * len(text)
    out[::2], out[1::2] = text[:half], text[half:][::-1]
    return "".join(out)


def letters_agree():
    """Each way of writing must give a letter one byte in all names, and no byte two letters."""
    orders = (lambda s: s[::-1], lambda s: s[::-1], ends_in_turn)
    return all(one_to_one({(c, b) for name, forms in SPELLINGS.items() if forms[way] for c, b in zip(order(name), bytes.fromhex(forms[way]), strict=True)})
               for way, order in enumerate(orders))


def one_to_one(pairs):
    return len({h for h, _ in pairs}) == len(pairs) == len({p for _, p in pairs})


def load(path):
    game = moving.load(path)
    if not game:
        return None
    data = path.read_bytes()
    start, end, _, meta = rofl.envelope(data)
    game["players"], game["live"], game["key"] = json.loads(meta["statsJson"]), defaultdict(list), defaultdict(list)
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        wanted, out = ((EPIC, DIES, DRAGON, CREATED, TURRET, FELL, BUILDING, MINION, HIT), game["live"]) if rec.tag == 1 else ((NAMED, STATE), game["key"])
        for b in rofl.blocks(body):
            if b.packet in wanted and (b.packet != HIT or any(b.param - 0x40000000 in w for w in (PLACES, INHIBITORS, NEXUS))):
                out[b.packet].append((b.time, b.param, body[b.start:b.start + b.length]))
    return game


def ms(time):
    return floor(time * 1000 + 0.5)


def killer(raw):
    return SLOTS.index(raw[-2]) if raw[-1] == 0x10 and raw[-2] in SLOTS else None


def last_hit(game, time, unit):
    """Who hit a building last, if in the millisecond it fell: champion, minion, other or None, and the slot."""
    hits = [raw for t, u, raw in game["live"][HIT] if u == unit and ms(t) == ms(time)]
    if not hits:
        return None, None
    source = 0x40000000
    for k, b in enumerate(hits[-1][4:].translate(SOURCE)):
        source += (b & 127) << 7 * k
        if b < 128:
            break
    if 0 <= source - BASE < 10:
        return "champion", source - BASE
    return "minion" if any(u == source for _, u, _ in game["live"][MINION]) else "other", None


def monsters(game):
    """Every epic monster with its own id, found as the neutral unit that dies in the same millisecond."""
    made = {unit: (time, len(raw)) for time, unit, raw in game["live"][CREATED]}
    dying = defaultdict(list)
    for time, unit, raw in game["live"][DIES]:
        if unit in made:
            dying[ms(time)].append((unit, raw))
    out = []
    for time, _, raw in game["live"][EPIC]:
        if len(raw) > 60:
            found = dying[ms(time)]
            unit, last = found[0] if len(found) == 1 else (None, b"\0\0")
            text = next((raw for _, u, raw in game["live"][CREATED] if u == unit), b"")
            out.append(dict(time=time, raw=raw, spelled={n for n, forms in SPELLINGS.items() for f in forms if f and bytes.fromhex(f) in text}, name=MONSTERS.get(raw[20:25].hex()), unit=unit, killer=killer(last),
                            made=made.get(unit), alone=raw[9:13] == raw[117:121]))
    return out


def id_pairs(games):
    """Hidden and plain bytes of 1190: monster ids, champions that killed one, and hashed names."""
    pairs = {(h, p) for hidden, name in MONSTERS.items() if name != "SRU_Horde" for h, p in zip(bytes.fromhex(hidden)[1:], sdbm(name))}
    for g in games:
        for m in g["monsters"]:
            pairs |= set(zip(m["raw"][117:121], m["unit"].to_bytes(4, "big")))
            if m["killer"] is not None and not m["alone"]:
                pairs |= set(zip(m["raw"][9:13], (BASE + m["killer"]).to_bytes(4, "big")))
    return pairs


def same_unit(table, hidden, unit):
    """Whether a hidden id can be this unit. A byte the table lacks must not stand for a value it gives to another."""
    return all(table[h] == p if h in table else p not in table.values() for h, p in zip(hidden, unit.to_bytes(4, "big")))


def learn_building_killers(games):
    """The byte of each slot that no game's scoreboard excludes."""
    credited = lambda g, field: [int(p[field]) for p in g["players"]]
    seen = [({"BARRACKS_KILLED": Counter(), "HQ_KILLED": Counter()}, {f: credited(g, f) for f in ("BARRACKS_KILLED", "HQ_KILLED")}) for g in games]
    for g, (named, _) in zip(games, seen):
        for _, unit, raw in g["live"][BUILDING]:
            if len(raw) > 1 and raw[-1] == 0x25:
                named["HQ_KILLED" if unit & 0x1ff in NEXUS else "BARRACKS_KILLED"][raw[-2]] += 1
    options = {b: {s for s in range(10) if all(n[f][b] <= c[f][s] for n, c in seen for f in n)} for b in {b for n, _ in seen for f in n for b in n[f]}}
    table = {}
    while single := [b for b, s in options.items() if len(s) == 1]:
        for b in single:
            table[b] = options.pop(b).pop()
            options = {o: s - {table[b]} for o, s in options.items()}
    return table


def timeline(game, table):
    out = []
    surrendered = any(p["GAME_ENDED_IN_SURRENDER"] == "1" for p in game["players"])
    side = lambda slot: None if slot is None else 100 + 100 * (slot > 4)
    dragons = {ms(t): 100 if raw[-1] == 0xf7 else 200 for t, _, raw in game["live"][DRAGON]}
    for m in game["monsters"]:
        name = m["name"].removeprefix("SRU_")
        kind = {"Baron": "baron", "RiftHerald": "riftHerald", "Horde": "voidGrub", "Dragon_Elder": "elderDragon"}.get(name, "dragon")
        out.append(dict(timeMs=ms(m["time"]), kind=kind, element=name[7:] if kind == "dragon" else None, lane=None, tier=None, lastHit=None,
                        team=dragons.get(ms(m["time"])) or side(m["killer"]), killer=m["killer"], taken=not (m["alone"] and m["killer"] is None)))
    known = lambda by: by if by in ("champion", "minion") else None
    for time, unit, raw in game["live"][TURRET]:
        if (at := PLACES.get(unit - 0x40000000)):
            by, champion = last_hit(game, time, unit)
            slot = killer(raw)
            out.append(dict(timeMs=ms(time), kind="turret", element=None, lane=at[1], tier=at[2], team=300 - at[0],
                            killer=champion if slot is None else slot, lastHit=known(by), taken=True))
    for time, unit, raw in game["live"][BUILDING]:
        low = unit - 0x40000000
        slot = table.get(raw[-2]) if len(raw) > 1 and raw[-1] == 0x25 else None
        by, champion = last_hit(game, time, unit)
        slot = champion if slot is None else slot
        owner, lane = INHIBITORS[low][:2] if low in INHIBITORS else (NEXUS[low], None)
        out.append(dict(timeMs=ms(time), kind="inhibitor" if lane else "nexus", element=None, lane=lane, tier=None,
                        team=300 - owner, killer=slot, lastHit=known(by), taken=bool(lane) or not surrendered))
    return out


def shape(text):
    first = {}
    return tuple(first.setdefault(c, len(first)) for c in text)


def name_digits(games):
    """Hidden lane and position digit of each turret, read from names written backwards."""
    out = defaultdict(set)
    for g in games:
        for _, unit, raw in g["key"][NAMED]:
            for team, text in ((100, "redrOT_terruT"), (200, "soahCT_terruT")):
                for i in range(6, len(raw) - 12):
                    # ... ?P _ ?L _ redrOT _ terruT
                    if shape(raw[i:i + 13]) == shape(text) and raw[i - 1] == raw[i - 4] == raw[i + 6]:
                        out[unit - 0x40000000].add((team, raw[i + 6:i + 13], raw[i - 3], raw[i - 6]))
    return out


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
        every = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(every), args.expect)
        games = [g for g in every if g["base"] == BASE]
        print("replays with the usual champion ids, used below:", len(games))
        low, _ = moving.solve([moving.lives(g) for g in every])
        steps = bytes(low[b] for b in range(256))
        paths = [f[5] for f in pool.map(partial(moving.follow, steps), games)]
    n = len(games)
    stat = lambda g, field: [int(p[field]) for p in g["players"]]

    print("\nEpic monsters")
    for g in games:
        g["monsters"] = monsters(g)
    every_one = [(g, m) for g in games for m in g["monsters"]]
    check("events of a known type", sum(m["name"] is not None for _, m in every_one), len(every_one))
    check("events with exactly one dying neutral unit", sum(m["unit"] is not None for _, m in every_one), len(every_one))
    if bad:
        sys.exit(1)
    print(dict(Counter(m["name"] for _, m in every_one)))
    ways, ids = defaultdict(set), []
    for _, m in every_one:
        ids += zip(m["raw"][117:121], m["unit"].to_bytes(4, "big"))
        if m["killer"] is not None and not m["alone"]:
            ids += zip(m["raw"][9:13], (BASE + m["killer"]).to_bytes(4, "big"))
    fits = one_to_one
    print("byte pairs from monster and killer ids:", len(ids), "with", len(set(ids)), "different")
    check("ids in 1190 and 1137 follow one table", fits(set(ids)), True)
    hashed = {(h, p) for hidden, name in MONSTERS.items() if name != "SRU_Horde" for h, p in zip(bytes.fromhex(hidden)[1:], sdbm(name))}
    check("name hashes follow the same table", fits(set(ids) | hashed), True)
    kinds = [bytes.fromhex(h)[1:] for h, name in MONSTERS.items() if "Dragon" in name]
    elements = ["Fire", "Water", "Earth", "Air", "Hextech", "Chemtech", "Elder"]
    other = {(h, p) for hidden, name in MONSTERS.items() if name in ("SRU_Baron", "SRU_RiftHerald") for h, p in zip(bytes.fromhex(hidden)[1:], sdbm(name))}
    left = [names for names in permutations(elements, len(kinds))
            if fits(set(ids) | other | {x for k, e in zip(kinds, names) for x in zip(k, sdbm("SRU_Dragon_" + e))})]
    check("ways of 5,040 to name the six dragon types that fit", len(left), 1)
    check("hidden spellings of the names agree letter by letter", letters_agree(), True)
    check("monsters whose creation packet spells the name of their type and no other", sum({s.lower() for s in m["spelled"]} == {m["name"].lower()} for _, m in every_one), len(every_one))

    # Other camps can die in the same tick, so the reader finds the unit by its id.
    table = dict(id_pairs(games))
    print("bytes of ids known:", len(table), "table, hidden 00 to ff, 00 if unknown:", bytes(table.get(h, 0) for h in range(256)).hex())
    own = apart = camps = grubs = told = 0
    for g in games:
        held = dict(id_pairs([o for o in games if o is not g]))
        hordes = {m["unit"] for m in g["monsters"] if m["name"] == "SRU_Horde"}
        made = {u for _, u, _ in g["live"][CREATED]}
        died = [(t, u) for t, u, _ in g["live"][DIES] if u in made]
        for m in g["monsters"]:
            fit = partial(same_unit, held, m["raw"][117:121])
            own += fit(m["unit"])
            others = [u for t, u in died if abs(t - m["time"]) < 120 and u != m["unit"] and u not in hordes]
            camps, apart = camps + len(others), apart + sum(not fit(u) for u in others)
            if m["unit"] in hordes:
                grubs, told = grubs + len(hordes) - 1, told + sum(not fit(u) for u in hordes - {m["unit"]})
    check("monsters whose id fits, by a table learned from other replays", own, len(every_one))
    print(f"other camps within 2 minutes that this table tells apart: {apart:,} of {camps:,}, other grubs {told} of {grubs}")
    back = {p: h for h, p in table.items()}
    champions = {bytes(back[b] for b in (BASE + s).to_bytes(4, "big")): s for s in range(10)}
    named = [m for _, m in every_one if m["name"] != "SRU_Horde"]
    check("monsters other than grubs whose killer in 1190 is the one in 1137", sum(champions.get(m["raw"][9:13]) == m["killer"] for m in named), len(named))
    # The creation packet holds the name three times, and an id below 0x4000 is a byte shorter.
    long = [m["made"][1] == 78 + 3 * len(m["name"]) - (m["unit"] & 0xFFFFFF < 0x4000) for _, m in every_one if "Dragon" in m["name"]]
    check("dragons whose creation packet has the length of their name", sum(long), len(long))

    credit = exact = 0
    missing = Counter()
    for g in games:
        for field, prefix in STATS.items():
            named = Counter(m["killer"] for m in g["monsters"] if m["name"].startswith(prefix))
            want = stat(g, field)
            exact += sum(named[s] == want[s] for s in range(10))
            credit += all(named[s] <= want[s] for s in range(10)) and len([m for m in g["monsters"] if m["name"].startswith(prefix) and not (m["alone"] and m["killer"] is None)]) == sum(want)
            missing["left without a killer"] += sum(m["name"].startswith(prefix) and m["alone"] and m["killer"] is None for m in g["monsters"])
            missing["killer is no champion"] += sum(m["name"].startswith(prefix) and not m["alone"] and m["killer"] is None for m in g["monsters"])
    check("kills per replay and kind equal the scoreboard", credit, 4 * n)
    print(f"player totals exact: {exact} of {40 * n}, and not named: {dict(missing)}")
    if exact < 40 * n - missing["killer is no champion"]:
        bad.append("player totals")
    right = total = split = 0
    for g in games:
        teams = {ms(t): raw[-1] for t, _, raw in g["live"][DRAGON]}
        mine = [m for m in g["monsters"] if "Dragon" in m["name"]]
        total += len(mine)
        right += sum(teams.get(ms(m["time"])) == (0x5e if m["killer"] > 4 else 0xf7) if m["killer"] is not None else ms(m["time"]) in teams for m in mine)
        split += [list(teams.values()).count(b) for b in (0xf7, 0x5e)] == [sum(stat(g, "DRAGON_KILLS")[k:k + 5]) for k in (0, 5)]
    check("dragon packet 759 agrees on time and team", right, total)
    check("replays whose dragons per team in 759 equal the scoreboard", split, n)

    gaps, first = defaultdict(list), defaultdict(list)
    same = []
    for g in games:
        last = {}
        for m in g["monsters"]:
            kind = "Dragon" if "Dragon" in m["name"] else m["name"]
            if kind in last:
                gaps[m["name"] if m["name"] == "SRU_Dragon_Elder" else kind].append(m["made"][0] - last[kind])
            else:
                first[kind].append(m["made"][0])
            if kind != "SRU_Horde":
                last[kind] = m["time"]
        same.append(len({m["name"] for m in [m for m in g["monsters"] if "Dragon_" in m["name"] and "Elder" not in m["name"]][2:]}) <= 1)
    span = lambda v: f"{min(v):.1f} to {max(v):.1f} s ({len(v)})"
    print("first created:", {k: span(v) for k, v in first.items()})
    print("created after the last death:", {k: span(v) for k, v in gaps.items() if k != "SRU_Horde"})
    lead = lambda v, a, b: all(a - b <= x <= a for x in v)
    check("timers of the game hold", sum((lead(first["Dragon"], 300, 7), lead(gaps["Dragon"], 300, 7), lead(gaps["SRU_Dragon_Elder"], 360, 7), lead(first["SRU_Horde"], 480, 7),
          lead(first["SRU_RiftHerald"], 900, 7), lead(first["SRU_Baron"], 1200, 21), lead(gaps["SRU_Baron"], 360, 21))), 7)
    gone = [m["time"] for _, m in every_one if m["alone"] and m["killer"] is None]
    check("heralds nobody took left at 19:45", sum(1185 <= t < 1185.2 for t in gone), len(gone))
    check("replays whose third and later elemental dragons share one type", sum(same), n)

    print("\nTurrets")
    turrets = [[(t, unit - 0x40000000, killer(raw)) for t, unit, raw in g["live"][TURRET] if unit - 0x40000000 in PLACES] for g in games]
    print("turrets:", sum(map(len, turrets)), "ids seen falling:", len({u for f in turrets for _, u, _ in f}))
    check("replays where 55 counts the same turrets at the same time", sum([ms(t) for t, *_ in f] == [ms(t) for t, *_ in g["live"][FELL]] for g, f in zip(games, turrets)), n)
    lost = lambda f, owner, where: sum(where[u][0] == owner for _, u, *_ in f)
    check("players whose team lost this many", sum(lost(f, 100 + 100 * (s > 4), PLACES) == stat(g, "FRIENDLY_TURRET_LOST")[s] for g, f in zip(games, turrets) for s in range(10)), 10 * n)
    check("turret kills exact per player", sum(sum(k == s for *_, k in f) == stat(g, "TURRETS_KILLED")[s] for g, f in zip(games, turrets) for s in range(10)), 10 * n)
    check("killer on the other team", sum((k > 4) == (PLACES[u][0] == 100) for f in turrets for _, u, k in f if k is not None), sum(k is not None for f in turrets for *_, k in f))
    down = [dict(reversed([(u, t) for t, u, _ in f])) for f in turrets]
    tiers = ["outer", "inner", "inhibitor"]
    at = {PLACES[u][:3]: u for u in PLACES}
    behind = [(d, u, t) for d in down for u, t in d.items() if PLACES[u][2] in tiers[1:]]
    check("inner and inhibitor turrets that fell after the one before them", sum(d.get(at[(*PLACES[u][:2], tiers[tiers.index(PLACES[u][2]) - 1])], 1e9) <= t for d, u, t in behind), len(behind))

    digits = name_digits(games)
    check("turrets whose name was read", sum(u in digits for u in PLACES), len(PLACES))
    by_lane, by_tier = defaultdict(set), defaultdict(set)
    for u, (owner, lane, tier, *_) in PLACES.items():
        for team, spelling, a, b in digits[u]:
            check_team = team == owner
            by_lane[spelling, a].add(lane if check_team else "wrong team")
            by_tier[spelling, b].add(tier if check_team else "wrong team")
    # Five positions: the two nexus turrets of a team have a digit each.
    check("hidden lane digits that mean one lane", sum(len(v) == 1 and "wrong team" not in v for v in by_lane.values()), 3 * 3)
    check("hidden position digits that mean one tier", sum(len(v) == 1 and "wrong team" not in v for v in by_tier.values()), 5 * 3)

    def spot(path, time):
        i = bisect_right([t for t, *_ in path], time) - 1
        return moving.walk(path[i], time) if i >= 0 else None

    def best_place(falls, where):
        """Buildings whose own place is nearest to the enemy who took them, of all places."""
        cost = defaultdict(Counter)
        for path, time, unit, slot in falls:
            foes = [slot] if slot is not None else range(5, 10) if where[unit][0] == 100 else range(5)
            here = [p for s in foes if (p := spot(path[s], time))]
            for place in {w[-2:] for w in where.values()}:
                cost[unit][place] += min((min(3000, hypot(p[0] - place[0], p[1] - place[1])) for p in here), default=0)
        return sum(min(c, key=c.get) == where[u][-2:] for u, c in cost.items()), len(cost)

    check("turrets whose killers stood nearest to their place", *best_place([(p, t, u, k) for p, f in zip(paths, turrets) for t, u, k in f if k is not None], PLACES))
    again = [t - d[u] for d, f in zip(down, turrets) for t, u, _ in f if t != d[u]]
    print("fell twice:", len(again))
    check("of these, nexus turrets after 3 minutes or more", sum(x >= 180 for x in again), len(again))

    def states(packet, falls, where, value, back):
        up, off = defaultdict(set), defaultdict(set)
        rows = []
        for i, (g, f) in enumerate(zip(games, falls)):
            for time, unit, raw in g["key"][packet]:
                u = unit - 0x40000000
                if u in where and time > 1:
                    before = [t for t, x, *_ in f if x == u and t < time]
                    if not before or time - before[-1] < back:
                        rows.append((i, bool(before), value(raw)))
                        (off if before else up)[value(raw)].add(i)
        # A value counts as learned only from other replays.
        learned = [(fell, bool(off[v] - {i}), bool(up[v] - {i})) for i, fell, v in rows]
        known = [k for k in learned if k[1] or k[2]]
        print(f"snapshots: {len(rows):,}, of these with a value no other replay has: {len(rows) - len(known)}")
        return sum(gone == fell and there != fell for fell, gone, there in known), len(known)

    lanes = {u: p for u, p in PLACES.items() if p[2] != "nexus"}
    check("keyframes that agree a turret stands or fell, learned from other replays", *states(NAMED, turrets, lanes, len, 1e9))

    print("\nInhibitors and nexus")
    broken = [[(t, unit - 0x40000000, raw) for t, unit, raw in g["live"][BUILDING]] for g in games]
    check("known buildings", sum(u in INHIBITORS or u in NEXUS for f in broken for _, u, _ in f), sum(map(len, broken)))
    barracks = [[x for x in f if x[1] in INHIBITORS] for f in broken]
    halls = [[x for x in f if x[1] in NEXUS] for f in broken]
    print("inhibitors:", sum(map(len, barracks)), "nexus:", sum(map(len, halls)))
    for name, falls, where, field in (("inhibitors", barracks, INHIBITORS, "FRIENDLY_DAMPEN_LOST"), ("nexus", halls, {u: (o,) for u, o in NEXUS.items()}, "FRIENDLY_HQ_LOST")):
        check(f"players whose team lost this many {name}", sum(lost(f, 100 + 100 * (s > 4), where) == stat(g, field)[s] for g, f in zip(games, falls) for s in range(10)), 10 * n)
    check("inhibitors whose turret had fallen", sum(d.get(at[(*INHIBITORS[u][:2], "inhibitor")], 1e9) <= t for d, f in zip(down, barracks) for t, u, _ in f), sum(map(len, barracks)))
    check("keyframes that agree an inhibitor stands or fell, learned from other replays", *states(STATE, barracks, INHIBITORS, bytes, 295))
    # Super minions walk in a lane while the enemy inhibitor there is down. Each first
    # walks from near an inhibitor of its own team, which gives team and lane.
    supers, wrong, top = 0, 0, Counter()
    for g, f in zip(games, barracks):
        born = {u: t for t, u, raw in g["live"][MINION] if 0x47 in (raw[-5:-4] if raw[-5] in (0x40, 0x07, 0x5d, 0x47) else raw[-6:-5])}
        first = {}
        if born:
            for t, raw in g["moves"]:
                if t < min(born.values()) or t > max(born.values()) + 5:
                    continue
                found = moving.readings(raw, steps)
                for unit, _, points in found[0][1] if len(found) == 1 else ():
                    if points and unit in born:
                        first.setdefault(unit, points[0])
        for u, (x, z) in first.items():
            home = min(INHIBITORS, key=lambda i: hypot(x - INHIBITORS[i][2], z - INHIBITORS[i][3]))
            team, lane = INHIBITORS[home][:2]
            down = [o for t, o, _ in f if INHIBITORS[o][:2] == (300 - team, lane) and 0 < born[u] - t < 300]
            supers, wrong = supers + 1, wrong + (not down)
            if any(o == 0x12d and 0 < born[u] - t < 300 for t, o, _ in f) and team == 200:
                top[lane] += 1
        print("  super minions and those with a first walk:", len(born), len(first)) if len(born) != len(first) else None
    check("super minions in a lane whose inhibitor is down", supers - wrong, supers)
    print("red super minions while blue top is down, by lane:", dict(top))
    check("replays where blue top fell and super minions came top", top["top"] > 0, True)
    twice = [b - a for f in barracks for u in INHIBITORS for a, b in zip([t for t, x, _ in f if x == u], [t for t, x, _ in f if x == u][1:])]
    check("inhibitors that fell again, after 5 minutes or more", sum(x >= 300 for x in twice), len(twice))
    check("nexus without a killer only after a surrender", sum((len(f[0][2]) == 1) == (stat(g, "GAME_ENDED_IN_SURRENDER")[0] == 1) for g, f in zip(games, halls)), n)
    table = learn_building_killers(games)
    print("killer byte by slot:", {s: f"{b:02x}" for b, s in sorted(table.items(), key=lambda x: x[1])})
    fair = seen = near = 0
    for g, f, path in zip(games, broken, paths):
        held = learn_building_killers([o for o in games if o is not g])
        for field, falls in (("BARRACKS_KILLED", INHIBITORS), ("HQ_KILLED", NEXUS)):
            named = Counter(held.get(raw[-2]) for _, u, raw in f if u in falls and len(raw) > 1 and raw[-1] == 0x25)
            named.pop(None, None)
            fair += sum(k for s, k in named.items() if k <= stat(g, field)[s])
            seen += sum(named.values())
    check("killers named by a table learned from other replays that the scoreboard allows", fair, seen)
    slots = [(p, t, u, table[raw[-2]]) for p, f in zip(paths, barracks) for t, u, raw in f if raw[-1] == 0x25 and raw[-2] in table]
    check("killers of the other team, within 1,500 units", sum((s > 4) == (INHIBITORS[u][0] == 100) and hypot(*(a - b for a, b in zip(spot(p[s], t), INHIBITORS[u][-2:]))) < 1500 for p, t, u, s in slots), len(slots))
    # The sixth, blue top, fell once and to no champion. The super minions above show its lane.
    check("inhibitors with a named killer, who stood nearest to their place", *best_place(slots, INHIBITORS))
    credited = sum(sum(stat(g, "BARRACKS_KILLED")) + sum(stat(g, "HQ_KILLED")) for g in games)
    print("buildings with a credited kill:", credited, "named:", sum(raw[-1] == 0x25 and len(raw) > 1 and raw[-2] in table for f in broken for *_, raw in f))

    print("\nLast hits")
    # The names above come from 1015 and 969 alone, so 1268 is a second witness.
    fell = [[("turret", *f) for f in ts] + [("inhibitor" if u in INHIBITORS else "nexus", t, u, table.get(raw[-2]) if len(raw) > 1 and raw[-1] == 0x25 else None)
            for t, u, raw in bs] for ts, bs in zip(turrets, broken)]
    last = [(kind, slot, *last_hit(g, t, u + 0x40000000)) for g, falls in zip(games, fell) for kind, t, u, slot in falls]
    for row, k in sorted(Counter((kind, "named" if slot is not None else "unnamed", f"last hit by {by}") for kind, slot, by, _ in last).items()):
        print(f"  {k:3}", *row)
    check("falls that a champion hit last and that name this champion", *(lambda c: (sum(x[1] == x[3] for x in c), len(c)))([x for x in last if x[2] == "champion"]))
    check("falls that were hit but name nobody, with a lane minion last", *(lambda c: (sum(x[2] == "minion" for x in c), len(c)))([x for x in last if x[1] is None and x[2]]))
    check("falls without a hit in that millisecond that are the nexus of a surrender", *(lambda c: (sum(x[0] == "nexus" for x in c), len(c)))([x for x in last if not x[2]]))

    if args.exe:
        def run(g):
            return json.loads(subprocess.run([args.exe.resolve(), "objectives", g["path"]], capture_output=True, timeout=60, check=True).stdout)
        order = lambda o: (o["timeMs"], o["kind"], str(o["lane"]))
        with ThreadPoolExecutor(3) as pool:
            reports = list(pool.map(run, every))
        credited = lambda g: sum(sum(stat(g, f)) for f in (*STATS, "TURRETS_KILLED", "BARRACKS_KILLED", "HQ_KILLED"))
        check("unnamedKills equal to credited less named", sum(r["unnamedKills"] == (credited(g) - sum(o["killer"] is not None for o in timeline(g, table)) if g["base"] == BASE else 0)
              for r, g in zip(reports, every)), len(every))
        same = [r["timeline"] == "ok" and sorted(r["objectives"], key=order) == sorted(timeline(g, table), key=order) if g["base"] == BASE else r["timeline"] == "unverified" for r, g in zip(reports, every)]
        check("rofl.exe objectives equal to these", sum(same), len(every))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
