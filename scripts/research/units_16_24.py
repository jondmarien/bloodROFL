"""Prove the 16.24 unit timeline from replay files alone, then compare rofl.exe.

Lane minions come from packet 1225, jungle monsters from packet 627 and the other
units from packet 1248. A unit dies in packet 1137 and is removed in packet 612.
Names are written through letter tables, which are grown here from the ward names
and from the patterns of repeated letters. Deaths, owners and teams are then held
against the scoreboard and the rules of the game. Prints totals, unit names and
replay ordinals only, never player names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-units.md

    python -I scripts/research/units_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from math import floor, sqrt
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import positions_16_24 as moving
import rofl_16_24 as rofl
import wards_16_24 as ward

SPAWN, MONSTER, MINION, DIED, GONE, MOVE = 1248, 627, 1225, 1137, 612, 666
ROSTER = 0x40000151
ORDERS = (str, lambda s: s[::-1], ward.ends_in_turn)
# The low five bits of the first byte of packet 1248 tell how the name is written.
WAYS = {0x0e: 0, 0x16: 1, 0x06: 2}
END = bytes.fromhex("efa228")
MONSTER_SEED = "SRU_RazorbeakMini"

# category: names. "" is left to the ward command or is no unit a viewer would see.
CATEGORIES = {
    "pet": "ShenSpirit MilioMinion NaafiriPackmate KledMount MaokaiSproutling YorickGhoulMelee YorickBigGhoul "
           "YorickWGhoul ZyraThornPlant ZyraGraspingPlant SRU_Horde_Mini SRU_RiftHerald_Mercenary ViegoSoul "
           "KindredWolf QuinnValor",
    "trap": "CaitlynTrap JhinTrap TeemoMushroom ShacoBox ZyraSeed NunuSnowball LockeTotem",
    "object": "GangplankBarrel TaliyahWallChunk YorickWInvisible Sru_CrabWard",
    "monster": "SRU_KrugMiniMini",
    "plant": "SRU_Plant_Satchel SRU_Plant_Vision SRU_Plant_Health",
    "": "TestCubeRender TestCubeRender10Vision TestCubeRenderNoFOW TestCubeRenderwCollision PerksPerxie "
        "SRU_CampRespawnMarker SRU_Jungle_Companions TurretOvergrowth SR_InfernalRift_CrystalMeep HA_AP_Poro "
        "HA_AP_PoroSpawner HA_Hexgate HA_Hexgate_Exit YellowTrinket SightWard BlueTrinket JammerDevice S5Test_WardCorpse",
}
CATEGORY = {name: kind for kind, names in CATEGORIES.items() for name in names.split()}
# Pets, traps and objects that only one champion makes, to test the owner byte.
MAKER = dict(ShenSpirit="Shen", MilioMinion="Milio", NaafiriPackmate="Naafiri", KledMount="Kled",
             MaokaiSproutling="Maokai", YorickGhoulMelee="Yorick", YorickBigGhoul="Yorick", YorickWGhoul="Yorick",
             YorickWInvisible="Yorick", ZyraThornPlant="Zyra", ZyraGraspingPlant="Zyra", ZyraSeed="Zyra",
             ViegoSoul="Viego", CaitlynTrap="Caitlyn", JhinTrap="Jhin", TeemoMushroom="Teemo", ShacoBox="Shaco",
             GangplankBarrel="Gangplank", TaliyahWallChunk="Taliyah")
MONSTERS = """SRU_RazorbeakMini SRU_MurkwolfMini SRU_Razorbeak SRU_Murkwolf SRU_KrugMini SRU_Krug SRU_Gromp
SRU_Blue SRU_Red Sru_Crab SRU_Baron SRU_RiftHerald SRU_Horde HA_AP_HealthRelic sru_dragon_fire sru_dragon_earth
sru_dragon_chemtech sru_dragon_hextech sru_dragon_water sru_dragon_air sru_dragon_elder sru_dragon_ruined""".split()

# Barrack byte of packet 1225: team and lane. Type byte: kind of minion.
BARRACKS = {0x23: (100, "bot"), 0xf3: (100, "mid"), 0xd9: (100, "top"),
            0xbb: (200, "bot"), 0xd7: (200, "mid"), 0x5a: (200, "top")}
MINIONS = {0x40: "melee", 0x07: "caster", 0x5d: "siege", 0x47: "super"}
SIDES = {0xaf: 100, 0x82: 200}
OWNED = (0xaf, 0x82, 0x71)
# Epic monsters that leave by themselves, and the champion killer bytes of 1137.
LEAVERS = {"SRU_Horde": "HORDE_KILLS", "SRU_RiftHerald": "RIFT_HERALD_KILLS"}
CHAMPION_KILLERS = bytes((0xb3, 0xb0, 0xb2, 0xb9, 0xbb, 0xb8, 0xba, 0xb5, 0xb7, 0xb4))


def load(path):
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in moving.BUILDS:
        return None
    wanted = {SPAWN: "spawns", MONSTER: "monsters", MINION: "minions", DIED: "died", GONE: "gone", MOVE: "moves"}
    game = dict(path=path, players=json.loads(meta["statsJson"]), **{name: [] for name in wanted.values()})
    champions = defaultdict(set)
    for rec in rofl.records(data, start, end):
        if rec.tag != 1:
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if b.packet in wanted:
                game[wanted[b.packet]].append((b.time, b.param, body[b.start:b.start + b.length]))
            if b.packet == 197 and b.param >> 24 == 0x40:
                champions[b.param].add(b.packet)
    game["roster"] = min(champions, default=0) >= ROSTER
    return game


def monster_tail(raw):
    at = raw.rfind(END)
    return raw[:at] if at >= 0 and at >= len(raw) - 5 else raw


def hidden_names(game):
    """(way, name bytes and what follows) of every unit packet 1248 creates."""
    return [(WAYS[raw[0] & 31], raw[8:8 + 40]) for _, _, raw in game["spawns"] if len(raw) > 8 and raw[0] & 31 in WAYS]


def fits(table, inverse, word, hidden):
    pairs = {}
    return (len(hidden) == len(word) and all(table.get(b, c) == c and inverse.get(c, b) == b and pairs.setdefault(b, c) == c
                                             for c, b in zip(word, hidden)) and len(set(pairs.values())) == len(pairs))


def unit_tables(games):
    """Hidden byte -> letter for the three ways, from the ward names outwards."""
    tables = [{}, {}, {}]
    for name, forms in ward.NAMES.items():
        for way, text in enumerate(forms):
            tables[way].update(zip(bytes.fromhex(text), ORDERS[way](name), strict=True))
    seen = [set(), set(), set()]
    for game in games:
        for way, rest in hidden_names(game):
            seen[way].add(rest)
    for way, table in enumerate(tables):
        while True:
            before, inverse = len(table), {c: b for b, c in table.items()}
            for name in CATEGORY:
                word = ORDERS[way](name)
                n = len(word)
                # A name must be mostly known, or its length alone could fit it.
                hits = {r[:n] for r in seen[way] if sum(b in table for b in r[:n]) >= 0.6 * n and fits(table, inverse, word, r[:n])}
                if len(hits) == 1:
                    table.update(zip(hits.pop(), word))
                    inverse = {c: b for b, c in table.items()}
            if len(table) == before:
                break
    return tables


def pattern(text):
    first = {}
    return tuple(first.setdefault(c, len(first)) for c in text)


def monster_tables(games):
    """(way, table) pairs for packet 627, seeded by the repeats of one long name."""
    tails = [monster_tail(raw) for g in games for _, _, raw in g["monsters"]]
    found = []
    for way, order in enumerate(ORDERS):
        seed = order(MONSTER_SEED)
        hits = Counter(t[-len(seed):] for t in tails if pattern(t[-len(seed):]) == pattern(seed))
        for hidden, n in hits.most_common(4):
            if n <= 100:
                continue
            table = dict(zip(hidden, seed))
            # No name with what may follow it is longer than this.
            ends_of = {t[-32:] for t in tails}
            while True:
                before = len(table)
                for name in MONSTERS:
                    word = order(name)
                    size, inverse = len(word), {c: b for b, c in table.items()}
                    hits = set()
                    for t in ends_of:
                        for k in range(6):
                            part = t[len(t) - size - k:len(t) - k]
                            if sum(b in table for b in part) >= max(5, 0.55 * size) and fits(table, inverse, word, part):
                                hits.add(part)
                    if len(hits) == 1:
                        table.update(zip(hits.pop(), word))
                if len(table) == before:
                    break
            found.append((way, table))
    return found


def injective(table):
    return len(set(table.values())) == len(table)


def unit_name(tables, raw):
    if len(raw) <= 8 or raw[0] & 31 not in WAYS:
        return None
    way = WAYS[raw[0] & 31]
    for name in sorted(CATEGORY, key=len, reverse=True):
        word = ORDERS[way](name)
        if len(raw) >= 8 + len(word) and all(tables[way].get(b) == c for b, c in zip(raw[8:], word)):
            return name
    return None


def monster_name(tables, raw):
    tail, best = monster_tail(raw), None
    for way, table in tables:
        for name in MONSTERS:
            word = ORDERS[way](name)
            for k in range(6):
                part = tail[len(tail) - len(word) - k:len(tail) - k]
                if len(part) == len(word) and all(table.get(b) == c for b, c in zip(part, word)):
                    if best is None or len(name) > len(best):
                        best = name
    return best


def minion_kind(raw):
    return MINIONS.get(raw[-5]) or MINIONS.get(raw[-6])


def waves_of(game):
    waves, last = [], -99.0
    for time, unit, raw in game["minions"]:
        if time - last > 10:
            waves.append((time, []))
        waves[-1][1].append((time, unit, raw))
        last = time
    return waves


def ends(game, name):
    """When each unit first died or was removed."""
    first = {}
    for time, unit, raw in game[name]:
        # Six bytes of packet 1137 tick on some units again and again: no death.
        if name == "gone" or len(raw) > 6:
            first.setdefault(unit, time)
    return first


def leavers(game, monster_t, died):
    """How grubs and the herald ended, where more of a kind died than the scoreboard credits."""
    slain = set()
    seen = set()
    for _, unit, raw in game["died"]:
        if len(raw) > 6 and unit not in seen:
            seen.add(unit)
            if raw[-1] == 0x10 and raw[-2] in CHAMPION_KILLERS:
                slain.add(unit)
    fates = {}
    for name, field in LEAVERS.items():
        dead = [unit for _, unit, raw in game["monsters"] if unit in died and monster_name(monster_t, raw) == name]
        killed = sum(int(p[field]) for p in game["players"])
        if len(dead) == killed:
            continue
        named = len(slain.intersection(dead))
        for unit in dead:
            fates[unit] = None if named > killed else "killed" if unit in slain else "removed" if named == killed else None
    return fates


def ms(time):
    return floor(time * 1000 + 0.5)


def report(game, units_t, monster_t, place, owners):
    """What rofl.exe units must print for one replay."""
    died, gone = ends(game, "died"), ends(game, "gone")
    fates = leavers(game, monster_t, died)

    def end_of(unit, category, name, jungle):
        """endedMs and end. Nothing shows when a plant was used; 1137 is a kill for lane and jungle units only."""
        if category == "plant":
            return dict(endedMs=None, end=None)
        if unit in died:
            end = fates.get(unit, "killed") if jungle else None
            return dict(endedMs=ms(died[unit]), end=end)
        return dict(endedMs=ms(gone[unit]), end="removed") if unit in gone else dict(endedMs=None, end=None)

    units, unnamed = [], 0
    for time, unit, raw in game["spawns"]:
        name = unit_name(units_t, raw)
        if name is None:
            unnamed += 1
            continue
        category = CATEGORY[name]
        if not category:
            continue
        x, z = ward.place(place, raw)
        wild = category in ("plant", "monster")
        owned = not wild and raw[-20] in OWNED
        units.append(dict(kind=name, category=category, team=None if wild else SIDES.get(raw[-20]),
                          owner=owners.get(raw[-19]) if owned else None, spawnedMs=ms(time), **end_of(unit, category, name, False),
                          x=floor(x + 1000.5) - 1000, z=floor(z + 1000.5) - 1000))
    for time, unit, raw in game["monsters"]:
        name = monster_name(monster_t, raw)
        units.append(dict(kind=name, category="monster", team=None, owner=None, spawnedMs=ms(time), **end_of(unit, "monster", name, True),
                          x=None, z=None))
    units.sort(key=lambda u: u["spawnedMs"])
    waves = []
    for _, records in waves_of(game):
        lanes = {}
        for time, unit, raw in records:
            team, lane = BARRACKS[raw[4]]
            wave = lanes.setdefault(raw[4], dict(spawnedMs=ms(time), team=team, lane=lane, melee=[], caster=[], siege=[], super=[]))
            wave[minion_kind(raw)].append(ms(died[unit]) if unit in died else None)
        waves += lanes.values()
    return dict(unnamed=unnamed, units=units, waves=waves)


def check_waves(game):
    """Waves against the public rules of the season: times, counts and the cannon rhythm."""
    bad = Counter()
    waves = waves_of(game)
    # The end of the game cuts the last wave short.
    for i, (time, records) in enumerate(waves[:-1]):
        want = 30 if i == 0 else waves[i - 1][0] + (30 if waves[i - 1][0] < 840 else 25 if waves[i - 1][0] < 1800 else 20)
        # The step changes on the first wave after 14 and 30 minutes, give or take one wave.
        bad["time"] += abs(time - want) > 5.5
        cannon = (i % 3 == 2) if time < 840 else (i % 2 == 0) if time < 1500 else True
        counts = defaultdict(Counter)
        for _, _, raw in records:
            counts[raw[4]][minion_kind(raw)] += 1
        for count in counts.values():
            # A super minion takes the cannon's place.
            bad["cannon"] += not count["super"] and bool(count["siege"]) != cannon
            bad["melee"] += count["melee"] != (2 if cannon and time >= 840 else 3)
            bad["caster"] += count["caster"] != (2 if time >= 1800 else 3)
        bad["six barracks"] += len(counts) != 6
    return len(waves), bad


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
        units_t, monster_t = unit_tables(games), monster_tables(games)
        low, _ = moving.solve([moving.lives(g) for g in (moving.load(x["path"]) for x in games)])
        steps = bytes(low[b] for b in range(256))
        wards = list(pool.map(ward.load, [g["path"] for g in games]))
        found = list(pool.map(ward.labels, [steps] * len(wards), wards))

    print("letters per way, unit names:", *map(len, units_t), "| monster names:", *(len(t) for _, t in monster_t))
    check("letter tables that give no byte two letters", sum(map(injective, units_t)) + sum(injective(t) for _, t in monster_t),
          len(units_t) + len(monster_t))
    spawns = [(g, raw) for g in games for _, _, raw in g["spawns"]]
    named = sum(unit_name(units_t, raw) is not None for _, raw in spawns)
    print(f"units of packet 1248 named: {named:,} of {len(spawns):,}")
    check("1248 units named, at least 99.5%", named >= 0.995 * len(spawns), 1)
    monsters = [monster_name(monster_t, raw) for g in games for _, _, raw in g["monsters"]]
    check("monsters named", sum(m is not None for m in monsters), len(monsters))
    held, total = 0, 0
    for g in [g for g in games if g["roster"]]:
        others = [o for o in games if o is not g]
        tables = monster_tables(others)
        held += sum(monster_name(tables, raw) is not None for _, _, raw in g["monsters"])
        total += len(g["monsters"])
    print(f"monsters named by tables grown without their replay: {held:,} of {total:,}")
    check("held-out monsters, at least 99%", held >= 0.99 * total, 1)

    main_games = [g for g in games if g["roster"]]
    print("replays on the usual roster (the others have another mode):", len(main_games))
    waves = [check_waves(g) for g in main_games]
    wrong = sum((b for _, b in waves), Counter())
    print("lane waves:", sum(n for n, _ in waves))
    for rule in ("time", "cannon", "melee", "caster", "six barracks"):
        check(f"waves or lanes breaking the {rule} rule", wrong[rule], 0)
    minions = [(g, unit, raw) for g in main_games for _, unit, raw in g["minions"]]
    print("lane minions:", len(minions), dict(Counter(minion_kind(raw) for _, _, raw in minions)))

    # Where a barrack's minions first walk from.
    starts = defaultdict(Counter)
    for g in main_games:
        first = {}
        for _, _, raw in g["moves"]:
            reading = moving.readings(raw, steps)
            for unit, _, points in reading[0][1] if len(reading) == 1 else ():
                if points:
                    first.setdefault(unit, points[0])
        for _, unit, raw in g["minions"]:
            if unit in first:
                starts[raw[4]][first[unit]] += 1
    for barrack, (team, lane) in BARRACKS.items():
        (point, n), = starts[barrack].most_common(1)
        near = sum(c for p, c in starts[barrack].items() if ward.apart(p, point) < 600)
        print(f"{team} {lane}: first walk from {point}, {near:,} of {sum(starts[barrack].values()):,} within 600")
        check(f"{team} {lane} minions starting on their own side, at least 95%",
              near >= 0.95 * sum(starts[barrack].values()) and (point[0] + point[1] < 14800) == (team == 100), 1)

    twice = 0
    for g in games:
        born = {unit for name in ("spawns", "monsters", "minions") for _, unit, _ in g[name]}
        deaths = Counter(unit for _, unit, raw in g["died"] if unit in born and len(raw) > 6)
        twice += sum(n > 1 for n in deaths.values())
    check("units that die twice", twice, 0)

    base = {"BARON_KILLS": "SRU_Baron", "DRAGON_KILLS": "sru_dragon"}
    for field, name in base.items():
        exact = 0
        for g in main_games:
            dead = {unit for _, unit, raw in g["died"] if len(raw) > 6}
            n = sum(unit in dead for _, unit, raw in g["monsters"] if (monster_name(monster_t, raw) or "").startswith(name))
            exact += n == sum(int(p[field]) for p in g["players"])
        check(f"replays whose dead {name} equal {field}", exact, len(main_games))
    for name, field in LEAVERS.items():
        enough = 0
        for g in main_games:
            died = ends(g, "died")
            n = sum(unit in died and monster_name(monster_t, raw) == name for _, unit, raw in g["monsters"])
            enough += n >= sum(int(p[field]) for p in g["players"])
        check(f"replays with no fewer dead {name} than {field}", enough, len(main_games))
    check("replays with no more minion kills than dead minions", sum(
        sum(unit in {u for _, u, raw in g["died"] if len(raw) > 6} for _, unit, _ in g["minions"]) >= sum(int(p["MINIONS_KILLED"]) for p in g["players"])
        for g in main_games), len(main_games))
    spawn_at = defaultdict(list)
    for g in main_games:
        first = {}
        for time, _, raw in g["monsters"]:
            first.setdefault(monster_name(monster_t, raw), round(time))
        for name, time in first.items():
            spawn_at[name].append(time)
    print("first appearance, seconds:", ", ".join(f"{n} {min(t)}-{max(t)}" for n, t in sorted(spawn_at.items(), key=lambda i: min(i[1]))))

    warded = [w for w in wards if w["spawns"]]
    for w in wards:
        w["wards"] = [(n, raw) for _, _, raw in w["spawns"] if (n := ward.name_of(raw)) not in (None, ward.REMAINS)]
        w["owners"] = Counter(raw[-19] for _, raw in w["wards"])
        w["placed"] = [int(p["WARD_PLACED"]) for p in w["players"]]
    owners = ward.learn_owners([w for w in wards if w["wards"]])
    check("owner bytes, learned from WARD_PLACED", len(owners), 10)
    exact = Counter()
    sides = Counter()
    for g in main_games:
        for _, _, raw in g["spawns"]:
            name = unit_name(units_t, raw)
            slot = owners.get(raw[-19])
            if name in MAKER and slot is not None:
                exact[g["players"][slot]["SKIN"] == MAKER[name]] += 1
            elif name in MAKER:
                exact[False] += 1
            if name in CATEGORY and CATEGORY[name] in ("pet", "trap", "object") and slot is not None and raw[-20] in SIDES:
                sides[int(g["players"][slot]["TEAM"]) == SIDES[raw[-20]]] += 1
    print(f"one-champion units owned by that champion: {exact[True]:,} of {exact.total():,} (not used to learn the owner byte)")
    check("owner is the maker, at least 99%", exact[True] >= 0.99 * exact.total(), 1)
    print(f"team byte equal to the owner's team: {sides[True]:,} of {sides.total():,}")
    check("team byte agrees, at least 99%", sides[True] >= 0.99 * sides.total(), 1)

    known = [k for part, _ in found for k in part]
    table = ward.learn_places(known)
    check("coordinate bytes", len(table), 256)
    place = bytes(table.get(b, 0) for b in range(256))
    for kind in ("pet", "trap", "plant"):
        miss = sorted(ward.apart(ward.place(place, raw), (x, z)) for raw, x, z in known
                      if CATEGORY.get(unit_name(units_t, raw)) == kind)
        if miss:
            print(f"{kind}: spawn place to first movement, median {miss[len(miss) // 2]:.0f}, {len(miss):,} units")

    reports = [report(g, units_t, monster_t, place, owners) if g["roster"] else None for g in games]
    kinds = Counter(u["category"] for r in reports if r for u in r["units"])
    print("listed units:", dict(kinds), "| unnamed 1248 units:", sum(r["unnamed"] for r in reports if r))
    print("listed units by end:", dict(Counter(str(u["end"]) for r in reports if r for u in r["units"])))

    # Why a plant has no end: nobody is near when it gets one.
    near, early, regrown, plants = 0, 0, 0, 0
    for g, (_, paths) in zip(games, found):
        if not g["roster"]:
            continue
        died, spots = ends(g, "died"), defaultdict(list)
        for time, unit, raw in g["spawns"]:
            if CATEGORY.get(unit_name(units_t, raw)) == "plant":
                spots[tuple(round(v) for v in ward.place(place, raw))].append((time, unit))
        for spot, grown in spots.items():
            for i, (time, unit) in enumerate(grown):
                if unit not in died:
                    continue
                plants += 1
                regrown += i + 1 < len(grown) and abs(grown[i + 1][0] - died[unit]) < 1
                for at, count in ((died[unit], "near"), (died[unit] - 60, "early")):
                    close = False
                    for path in paths:
                        j = bisect_right([t for t, *_ in path], at) - 1
                        close = close or (j >= 0 and ward.apart(spot, moving.walk(path[j], at)) < 900)
                    near += close and count == "near"
                    early += close and count == "early"
    print(f"plant deaths with a champion within 900: {near:,} of {plants:,}, one minute earlier {early:,};"
          f" as the next one grows on the spot: {regrown:,}")
    check("plant deaths are no sign of use (a champion near under a quarter of them)", near < 0.25 * plants, 1)

    # The pets no one champion could be tested on.
    for name, maker in (("KindredWolf", "Kindred"), ("QuinnValor", "Quinn")):
        rows = [(g, raw) for g in main_games for _, _, raw in g["spawns"] if unit_name(units_t, raw) == name]
        right = sum((slot := owners.get(raw[-19])) is not None and g["players"][slot]["SKIN"] == maker for g, raw in rows)
        given = sum(raw[-20] in OWNED and raw[-19] in owners for _, raw in rows)
        print(f"{name}, left out of the owner test: {len(rows):,} units, owner byte names {maker} on {right:,}, owner reported for {given:,}")

    only_removed = sum(len({u for _, u, _ in g["minions"]} & (ends(g, "gone").keys() - ends(g, "died").keys())) for g in main_games)
    check("lane minions removed without a death", only_removed, 0)
    left = [floor(ends(g, "died")[unit]) for g in main_games if not sum(int(p["RIFT_HERALD_KILLS"]) for p in g["players"])
            for _, unit, raw in g["monsters"] if monster_name(monster_t, raw) == "SRU_RiftHerald" and unit in ends(g, "died")]
    print("heralds that died with no credit, at second:", *left)
    check("of those, the ones that did not leave at 19:45", sum(not 1184 <= t <= 1196 for t in left), 0)

    if args.exe:
        def run(g):
            return json.loads(subprocess.run([args.exe.resolve(), "units", g["path"]], capture_output=True, timeout=60, check=True).stdout)
        with ThreadPoolExecutor(3) as pool:
            got = list(pool.map(run, games))
        same = 0
        for out, want in zip(got, reports):
            if want is None:
                same += out["timeline"] == "unverified" and out["units"] is None and out["waves"] is None
            else:
                same += out["timeline"] == "ok" and all(out[k] == want[k] for k in want)
        check("rofl.exe units equal to these", same, len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
