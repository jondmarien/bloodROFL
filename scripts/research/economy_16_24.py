"""Prove levels, gold, experience, CS and items on 16.24 from replay files alone, then compare rofl.exe.

Keyframes hold each champion's whole scoreboard once a minute. Its byte table follows
from one fact, that counters never fall, and the death feed and the scoreboard test it.
Levels, purchases, removals, swaps, used up items and undos come from live packets. They
must rebuild the final inventory and agree with the inventories in the keyframes.
Prints totals and replay ordinals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-economy.md

    python -I scripts/research/economy_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe] [--items item.json]

--items is the public Data Dragon item list of the patch. It adds a price check.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from math import floor
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

DEATH, LEVEL, BUY, REMOVE, SWAP, USE, STOCK, STATS = 197, 204, 1288, 225, 252, 937, 417, 539
LIVE = (DEATH, LEVEL, BUY, REMOVE, SWAP, USE, STOCK)
FIELDS = dict(EXP=1219, GOLD_EARNED=1203, GOLD_SPENT=1207, MINIONS_KILLED=1199, NEUTRAL_MINIONS_KILLED=1195)
DEATHS_AT, BOUGHT_AT = 1179, 1003
# Experience needed for level 2 to 18, a public rule of the game.
NEEDED = (280, 660, 1140, 1720, 2400, 3180, 4060, 5040, 6120, 7300, 8580, 9960, 11440, 13020, 14700, 16480, 18360)


def rotl(v, n):
    return (v << n | v >> 8 - n) & 255


SCORE = bytes(rotl(h ^ 0x26, 2) - 53 & 255 for h in range(256))
GOLD = bytes(rotl(h ^ 0x85, 2) + 0xe4 & 255 for h in range(256))
PRICE = bytes((rotl(h ^ 0xbf, 1) + 0xda & 255) ^ 4 for h in range(256))

# Id bytes that no final inventory shows. --items learns them again from public prices.
PRICED = {0x52: 0xec, 0x7a: 0xa1, 0x9b: 0xde, 0xa7: 0xc9, 0xca: 0xee}

# Settled by public rules of the game, each checked in rules().
RULED = {0x86: 0xb2, 0xc6: 0x9a, 0x00: 0x9b, 0xdc: 0xe8}
# The public list has two items called Top Lane Quest.
LANE = {"TOP": (1200, 1222), "MIDDLE": (1201,), "BOTTOM": (1202,), "UTILITY": (1203,), "JUNGLE": (1204,)}
SUPPORT, UPGRADES = (3865, 3866, 3867), (3869, 3870, 3871, 3876, 3877)
TONIC, ELIXIRS = "8313", {2151: 3, 2152: 6, 2150: 9}

# Slots. Three common ones have a code of their own, others follow as a byte.
CODE, CODE2 = {7: 0, 1: 1, 3: 2}, {5: 0, 7: 1, 6: 2}
BYTE = {0x40: 3, 0xcb: 4, 0xb0: 5, 0x32: 6, 0x77: 7, 0x34: 8, 0x69: 9}
BYTE2 = {0x63: 3, 0x8b: 4, 0xb5: 5, 0x19: 6, 0xdb: 7}
TRINKET, QUEST = 6, 7

# Top five bits of packet 1288. main() tests the meaning on two counters of the scoreboard.
KIND = {28: "bought", 26: "granted", 30: "granted"}
FILLED = ("bought", "granted")
EMPTY = b""  # Stands for the item of an empty slot.


def board(person):
    """Final items by slot, as the scoreboard has them. Slot 7 belongs to the role quest."""
    return [int(person["stats"].get(name, 0)) for name in (*(f"ITEM{s}" for s in range(7)), "ROLE_BOUND_ITEM")]


def load(path):
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    live, frames, kinds = defaultdict(list), defaultdict(list), defaultdict(set)
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if not 0x40000000 <= b.param < 0x40000200:
                continue
            if rec.tag == 1:
                kinds[b.param].add(b.packet)
                if b.packet in LIVE:
                    live[b.param].append((b.time, b.packet, body[b.start:b.start + b.length]))
            elif b.packet in (STATS, STOCK):
                frames[b.param].append((b.time, b.packet, body[b.start:b.start + b.length]))
    dead = {p for p, rows in live.items() if any(n == DEATH for _, n, _ in rows)}
    base = max(range(max(dead) - 9, min(dead) + 1), key=lambda p: sum(len(kinds[p + i]) for i in range(10)))
    people = []
    for slot, stats in enumerate(json.loads(meta["statsJson"])):
        mine = frames[base + slot]
        people.append(dict(stats=stats, live=live[base + slot], score=[(t, raw) for t, n, raw in mine if n == STATS],
                           stock=[(t, raw) for t, n, raw in mine if n == STOCK]))
    return dict(path=path, base=base, end=meta["gameLength"], people=people)


# --- keyframe scoreboard -------------------------------------------------------


def f32(raw, at):
    return struct.unpack_from(">f", raw.translate(SCORE), at)[0]


def u32(raw, at):
    return int.from_bytes(raw[at:at + 4].translate(SCORE), "big")


def climbs(people):
    """Pairs of hidden bytes (lower, higher): the first byte that differs when a counter moved."""
    pairs = Counter()
    for p in people:
        for (_, a), (_, b) in zip(p["score"], p["score"][1:]):
            for at in range(3, 1263, 4):
                x, y = a[at:at + 4], b[at:at + 4]
                if x != y:
                    pairs[next((i, j) for i, j in zip(x, y) if i != j)] += 1
    return pairs


def tables(pairs):
    """Every table `rotl(hidden ^ a, r) + c` under which no counter ever falls."""
    pairs, found = [p for p, _ in pairs.most_common()], set()
    for r in range(8):
        for a in range(256):
            turned = [rotl(h ^ a, r) for h in range(256)]
            steps = [(turned[x], turned[y]) for x, y in pairs]
            found |= {bytes(v + c & 255 for v in turned) for c in range(256) if all((x + c & 255) < (y + c & 255) for x, y in steps)}
    return found


def nearest(people, name):
    """The field whose last keyframe comes closest to a scoreboard total, as f32."""
    want = [int(p["stats"][name]) for p in people]
    def miss(at):
        got = [f32(p["score"][-1][1], at) for p in people]
        return sum(abs(g - w) if abs(g) < 1e9 else 1e9 for g, w in zip(got, want))
    return min(range(3, 1263, 4), key=miss)


# --- items ---------------------------------------------------------------------


class Item:
    """One item record: flags, count, id, slot and price. The id stays hidden here."""
    def __init__(self, raw):
        a, b, c = raw[:3]
        self.price, end = 0.0, len(raw)
        if a in (0x50, 0x54, 0x55, 0x57):
            end -= 4
            self.price = struct.unpack("<f", raw[end:].translate(PRICE))[0]
        elif a != 0x51:
            raise ValueError("price flag")
        code = b >> 1 & 7
        if code in CODE:
            self.slot = CODE[code]
        else:
            end -= 1
            self.slot = BYTE[raw[end]]
        # A count of three and more takes a byte ahead of the id.
        self.id = raw[3 + (b >> 4 & 7 == 0):end]
        self.extra = c >> 4 & 7 in (3, 5, 6, 7)


def purchase(raw):
    if raw[0] & 7 in (0, 1, 2, 4):
        return struct.unpack("<f", raw[1:5].translate(GOLD))[0], Item(raw[5:])
    if raw[0] & 7 != 6:
        raise ValueError("gold flag")
    return 0.0, Item(raw[1:])


def removed(raw):
    code = (raw[1] & 3) << 1 | raw[0] >> 7
    return CODE[code] if code in CODE else BYTE[raw[-1]]


def swapped(raw):
    first, second, at = raw[0] & 7, raw[0] >> 3 & 7, 1
    if first in CODE:
        a = CODE[first]
    else:
        a, at = BYTE[raw[1]], 2
    return a, CODE2[second] if second in CODE2 else BYTE2[raw[at]]


def used_up(raw):
    """Slot of an item whose last charge went, or None."""
    code = raw[0] >> 3 & 7
    return None if raw[0] & 7 != 7 else CODE2[code] if code in CODE2 else BYTE2.get(raw[2])


def key_of(item, wide):
    """Hidden id bytes. A field that is not understood may stand before them."""
    if item.extra:
        return None if wide else item.id[-2:]
    return item.id


def play(person, wide):
    """States of the inventory over time (hidden ids by slot) and the shop events."""
    at, inv, undo = defaultdict(list), {}, []
    for time, packet, raw in person["live"]:
        at[time].append((packet, raw))
    states, events = [(-1.0, {})], []
    for time, rows in at.items():
        shop = [(n, raw) for n, raw in rows if n in (BUY, REMOVE)]
        for packet, _ in rows:
            # Alone it undoes the last visit. With a purchase it only moves an item.
            if packet == STOCK and undo and not shop:
                inv = undo.pop()
                events.append((time, "undone", None, None, None, None, None))
        if shop:
            undo.append(dict(inv))
        # A recipe lists its parts after the purchase, often from the slot the new item
        # takes. So items from before go first, and the rest follows in order.
        before, rest = set(inv), []
        for packet, raw in shop:
            slot = removed(raw) if packet == REMOVE else None
            if slot in before:
                before.discard(slot)
                events.append((time, "removed", slot, None, inv.pop(slot), None, None))
            else:
                rest.append((slot, raw))
        for slot, raw in rest:
            if slot is not None:
                events.append((time, "removed", slot, None, inv.pop(slot, EMPTY), None, None))
                continue
            gold, item = purchase(raw)
            inv[item.slot] = key_of(item, wide)
            events.append((time, KIND[raw[0] >> 3], item.slot, None, inv[item.slot], item.price, gold))
        for packet, raw in rows:
            if packet == SWAP:
                a, b = swapped(raw)
                old = dict(inv)
                inv = {k: v for k, v in old.items() if k not in (a, b)}
                inv |= {y: old[x] for x, y in ((a, b), (b, a)) if x in old}
                events.append((time, "swapped", a, b, None, None, None))
            elif packet == USE and used_up(raw) not in (None, TRINKET):
                slot = used_up(raw)
                events.append((time, "usedUp", slot, None, inv.pop(slot, EMPTY), None, None))
        states.append((time, dict(inv)))
    return states, events


def learn_ids(people):
    """Hidden byte -> plain byte of the id varints, by votes of the final inventories."""
    votes = defaultdict(Counter)
    for p in people:
        for slot, key in p["states"][-1][1].items():
            if slot < 8 and key and (item := board(p)[slot]):
                plain = []
                while item > 127:
                    plain.append(item & 127 | 128)
                    item >>= 7
                plain.append(item)
                if len(plain) == len(key):
                    for h, b in zip(key, plain):
                        votes[h][b] += 1
    table = {}
    # Strongest claims first, and no plain byte twice.
    for n, h, b in sorted(((n, h, b) for h, v in votes.items() for b, n in v.items()), key=lambda v: (-v[0], v[1:])):
        if h not in table and b not in table.values():
            table[h] = b
    return table, votes


def learn_prices(table, bought, cost):
    """Settle more bytes: the only unused plain byte that gives every purchase its public price."""
    table = dict(table)
    while True:
        seen = defaultdict(set)
        for key, price in bought:
            unknown = {h for h in key or () if h not in table}
            if len(unknown) == 1 and price:
                seen[unknown.pop()].add((key, price))
        new = {}
        for h, rows in seen.items():
            fits = [b for b in range(256) if b not in table.values()
                    and all(cost.get(item_id(key, table | {h: b})) == price for key, price in rows)]
            if len(fits) == 1:
                new[h] = fits[0]
        if not new or len(set(new.values())) < len(new):
            return table
        table |= new


def item_id(key, table):
    if not key or any(h not in table for h in key):
        return None
    plain = [table[h] for h in key]
    if plain[-1] > 127 or min(plain[:-1], default=0) < 128:
        return None
    return sum((b & 127) << 7 * i for i, b in enumerate(plain))


# Keyframes list ten slots in this order. Each has a header of four bytes in which five
# fields are either usual or add four bytes that are not understood.
ORDER = (0, 9, 1, 7, 2, 8, 3, 6, 4, 5)
USUAL = (3, 2, 2, 4, 3)
ADDS = ((2, 5, 6, 7), (1, 3, 4, 7), (0, 1, 3, 7), (3, 5, 6, 7), (2, 4, 5, 6))


def snapshots(raw, table, at=3, n=0):
    """Every way to read a keyframe inventory to its last byte, as {slot: hidden id}."""
    if n == 10:
        return [{}] if at == len(raw) else []
    head = raw[at:at + 4]
    if at + 4 > len(raw) or head[3] != 0xf6:
        return []
    fields = (head[0] & 7, head[0] >> 3 & 7, head[1] >> 1 & 7, head[1] >> 5, head[2] >> 3 & 7)
    after = sum(4 * (f in adds) for f, adds in zip(fields, ADDS))
    if head[1] & 0x10:
        return snapshots(raw, table, at + 4 + after, n + 1)
    if at + 7 > len(raw) or raw[at + 4] not in (0x50, 0x51, 0x54, 0x55, 0x57):
        return []
    a, b, c = raw[at + 4:at + 7]
    code, filled, out = b >> 1 & 7, b & 0x10, []
    for skip in (1, 2, 3) if c >> 4 & 7 in (3, 5, 6, 7) else (0,):
        for size in (2, 3) if filled else (0,):
            start = at + 7 + skip
            key, end = raw[start:start + size], start + size
            if any(h in table and (table[h] > 127) != (i < size - 1) for i, h in enumerate(key)):
                continue
            if code in CODE:
                if CODE[code] != ORDER[n]:
                    continue
            elif end >= len(raw) or BYTE.get(raw[end]) != ORDER[n]:
                continue
            else:
                end += 1
            for rest in snapshots(raw, table, end + 4 * (a != 0x51) + after, n + 1):
                out.append({ORDER[n]: key} | rest if filled else rest)
    return out


def rules(lane, table, check):
    """Each lane has its quest, the support item grows in steps, and one rune gives elixirs by level."""
    right = steps = chains = given = due = seen = 0
    for p in lane:
        bought = [(e[0], e[2], item_id(e[4], table)) for e in p["events"] if e[1] in FILLED]
        start = [i for t, slot, i in bought if slot == QUEST and t < 2]
        right += len(start) == 1 and start[0] in LANE[p["stats"]["TEAM_POSITION"]]
        chain = [i for *_, i in bought if i in SUPPORT + UPGRADES]
        if chain:
            chains += 1
            steps += tuple(chain[:3]) == SUPPORT and len(chain) == 4 and chain[3] in UPGRADES
        for t, _, i in bought:
            if i in ELIXIRS:
                due += 1
                seen += TONIC in [p["stats"][f"PERK{n}"] for n in range(6)]
                given += 1 + bisect_right([x for x, _ in p["levels"]], t + 0.05) == ELIXIRS[i]
    check("players who start with the quest of their lane", right, len(lane))
    check("support items that grow 3865, 3866, 3867 and then into an upgrade", steps, chains)
    check("free elixirs of players with the rune Triple Tonic", seen, due)
    print(f"of these at the level the rune names: {given} of {due}")


def levels(person, table):
    out, last = [], 1
    for time, packet, raw in person["live"]:
        if packet == LEVEL:
            now = 2 if len(raw) == 1 else table.get(raw[1], 0)
            # One champion repeats level 9 when its ability evolves.
            if now != last:
                out.append((time, now))
            last = now
    return out


def learn_levels(people):
    """Level code by its place in the order of level-ups, most votes first."""
    votes = defaultdict(Counter)
    for p in people:
        for i, raw in enumerate(raw for _, n, raw in p["live"] if n == LEVEL):
            if len(raw) > 1:
                votes[raw[1]][i + 2] += 1
    return {h: v.most_common(1)[0][0] for h, v in votes.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--items", type=Path)
    args = parser.parse_args()
    bad = []

    def check(name, got, want):
        print(f"{name}: {got:,} of {want:,}")
        if got != want:
            bad.append(name)

    with ProcessPoolExecutor(2) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
    check("16.24 replays", len(games), args.expect)
    people = [p | dict(game=i, slot=s, wide=g["base"] == 0x4000003d) for i, g in enumerate(games) for s, p in enumerate(g["people"])]
    lane = [p for p in people if not p["wide"]]

    print("\nKeyframe scoreboard")
    pairs = climbs(people)
    found = tables(pairs)
    print(f"steps of a counter: {sum(pairs.values()):,}, different byte pairs: {len(pairs):,}")
    check("simple tables under which no counter falls", len(found), 1)
    check("it is the table used here", int(found == {SCORE}), 1)
    rows = [(p, t, raw) for p in people for t, raw in p["score"]]
    died = {id(p): [t for t, n, _ in p["live"] if n == DEATH] for p in people}
    check("deaths in a keyframe equal the death feed", sum(u32(raw, DEATHS_AT) == bisect_right(died[id(p)], t) for p, t, raw in rows), len(rows))
    for name, at in FIELDS.items():
        held = sum(nearest([p for p in people if p["game"] != i], name) == at for i in range(len(games)))
        check(f"{name} is the nearest field without each replay in turn", held, len(games))
        last = [(f32(p["score"][-1][1], at), int(p["stats"][name])) for p in people]
        check(f"{name} never passes the scoreboard", sum(floor(a) <= b for a, b in last), len(last))
        print(f"{name} already final in the last keyframe: {sum(floor(a) == b for a, b in last)}, median distance {sorted(b - a for a, b in last)[len(last) // 2]:.0f}")

    print("\nLevels")
    table = learn_levels(people)
    print("level codes:", " ".join(f"{h:02x}={n}" for h, n in sorted(table.items(), key=lambda v: v[1])))
    right = steps = 0
    for i in range(len(games)):
        held = learn_levels([p for p in people if p["game"] != i])
        right += sum(levels(p, held)[-1][1] == int(p["stats"]["LEVEL"]) for p in people if p["game"] == i)
    check("final level in replays left out of the learning", right, len(people))
    for p in people:
        p["levels"] = levels(p, table)
        steps += all(b == a + 1 for a, b in zip([1] + [n for _, n in p["levels"]], [n for _, n in p["levels"]]))
    check("players who rise one level at a time", steps, len(people))
    fit = seen = 0
    for p in lane:
        for t, raw in p["score"]:
            now = 1 + bisect_right([x for x, _ in p["levels"]], t)
            if now < 18:
                seen += 1
                exp = f32(raw, FIELDS["EXP"])
                fit += (NEEDED[now - 2] if now > 1 else 0) <= exp < NEEDED[now - 1]
    print(f"experience in a keyframe lies between the public limits of the level: {fit:,} of {seen:,}")
    if fit < seen - 2:
        bad.append("experience limits")

    print("\nItems")
    for p in people:
        p["states"], p["events"] = play(p, p["wide"])
    print("events:", dict(Counter(e[1] for p in people for e in p["events"])))
    ids, votes = learn_ids(people)
    print(f"id bytes from final inventories: {len(ids)}, votes against: {sum(sum(v.values()) - v[ids.get(h)] for h, v in votes.items())} of {sum(sum(v.values()) for v in votes.values()):,}")
    def final(p, table):
        last = p["states"][-1][1]
        return [item_id(last[s], table) if s in last else 0 for s in range(8)]
    exact = cells = 0
    known = wrong = 0
    for i in range(len(games)):
        held = learn_ids([p for p in people if p["game"] != i])[0]
        for p in people:
            if p["game"] == i:
                for a, b in zip(final(p, held), board(p)):
                    known += a is not None
                    wrong += a is not None and a != b
    print(f"final slots in replays left out of the learning: {known - wrong} right, {wrong} wrong, {len(people) * 8 - known} with an unknown byte")
    for p in people:
        p["exact"] = final(p, ids) == board(p)
        exact += p["exact"]
        cells += sum(a == b for a, b in zip(final(p, ids), board(p)))
    print(f"final inventory rebuilt, slot by slot: {exact} of {len(people)} players, {cells} of {len(people) * 8} slots")
    if exact < len(people) * 0.95:
        bad.append("final inventory")
    bought = [e for p in people for e in p["events"] if e[1] in FILLED]
    print(f"purchases and grants: {len(bought):,}, with an item: {sum(item_id(e[4], ids) is not None for e in bought):,}")
    check("prices are whole and below 5,000", sum(e[5] == int(e[5]) and 0 <= e[5] < 5000 for e in bought), len(bought))

    rules(lane, ids | RULED, check)
    both = ids | PRICED | RULED
    check("table bytes that share a meaning", len(both) - len(set(both.values())), 0)
    print(f"purchases and grants with an item in the reader: {sum(item_id(e[4], both) is not None for e in bought):,} of {len(bought):,}")

    # The flag was found on minutes with a single event, by GOLD_SPENT. ITEMS_PURCHASED was not used for that.
    counted = every = minutes = free = alone = 0
    for p in people:
        for (t0, a), (t1, b) in zip(p["score"], p["score"][1:]):
            shop = [e for e in p["events"] if t0 < e[0] <= t1 and e[1] in FILLED]
            if shop:
                rise, n = u32(b, BOUGHT_AT) - u32(a, BOUGHT_AT), sum(e[1] == "bought" for e in shop)
                minutes, counted, every = minutes + 1, counted + (rise == n), every + (rise == len(shop))
                if not n and any(e[5] for e in shop):
                    alone += 1
                    free += f32(b, FIELDS["GOLD_SPENT"]) == f32(a, FIELDS["GOLD_SPENT"])
    print(f"bought: {sum(e[1] == 'bought' for e in bought):,}, granted: {sum(e[1] == 'granted' for e in bought):,}, of these with a price: {sum(e[1] == 'granted' and e[5] > 0 for e in bought):,}")
    print(f"items bought in a minute rise by the purchases in it: {counted:,} of {minutes:,}, by purchases and grants: {every:,}")
    print(f"grants with a price and no purchase in the minute leave gold spent as it was: {free:,} of {alone:,}")
    if counted < minutes * 0.95 or free < alone * 0.95:
        bad.append("purchases and grants")

    # A minute with one purchase, nothing removed and nothing undone must cost its price, one with a grant nothing.
    paid = same = 0
    odd = Counter()
    left = room = 0
    for p in people:
        for (t0, a), (t1, b) in zip(p["score"], p["score"][1:]):
            shop = [e for e in p["events"] if t0 < e[0] <= t1 and e[1] in (*FILLED, "removed", "undone")]
            if len(shop) == 1 and shop[0][1] in FILLED:
                paid += 1
                cost = shop[0][5] if shop[0][1] == "bought" else 0
                spent = f32(b, FIELDS["GOLD_SPENT"]) - f32(a, FIELDS["GOLD_SPENT"])
                same += abs(spent - cost) < 0.5
                if abs(spent - cost) >= 0.5:
                    odd[item_id(shop[0][4], both), int(cost), round(spent)] += 1
        # Until something is sold, gold is what was earned less what was spent.
        for (t0, a), (t1, b) in zip(p["score"], p["score"][1:]):
            shop = [e for e in p["events"] if t0 < e[0] <= t1 and e[1] in FILLED]
            if any(n == REMOVE and t <= t1 and raw[0] >> 6 & 1 for t, n, raw in p["live"]) or not shop:
                continue
            spent = f32(b, FIELDS["GOLD_SPENT"])
            left += 1
            room += f32(a, FIELDS["GOLD_EARNED"]) - spent - 1 <= shop[-1][6] <= f32(b, FIELDS["GOLD_EARNED"]) - spent + 1
    print(f"a single purchase in a minute raises gold spent by its price, a single grant by nothing: {same:,} of {paid:,}")
    print("the others as item, price, gold spent:", ", ".join(f"{n} x {i} {c} {s}" for (i, c, s), n in odd.most_common()))
    print(f"gold left fits gold earned less gold spent: {room:,} of {left:,}")

    # Keyframe inventories show the state one minute earlier.
    read = total = whole = slots = agree = ever = 0
    for p in lane:
        times = [t for t, _ in p["states"]]
        for t, raw in p["stock"]:
            if t < 100:
                continue
            total += 1
            ways = snapshots(raw, ids)
            if len(ways) != 1:
                continue
            read += 1
            was = {s: k for s, k in ways[0].items() if s < QUEST}
            def state(i):
                return {s: k for s, k in p["states"][i][1].items() if s < QUEST}
            now = state(bisect_right(times, t - 60) - 1)
            slots += 7
            agree += sum(was.get(s) == now.get(s) for s in range(7))
            whole += was == now
            ever += any(state(i) == was for i in range(bisect_right(times, t)))
    print(f"keyframe inventories with one reading, to the last byte: {read:,} of {total:,}")
    print(f"they equal the timeline 60 s earlier: {whole:,} of {read:,} whole, {agree:,} of {slots:,} slots")
    print(f"they equal the timeline at some moment before: {ever:,} of {read:,}")
    if whole < read * 0.9 or agree < slots * 0.95:
        bad.append("keyframe inventories")

    if args.items:
        listed = json.loads(args.items.read_text(encoding="utf-8"))["data"]
        cost = {int(k): v["gold"]["total"] for k, v in listed.items()}
        def fair(table, skip=()):
            rows = [(i, e[5]) for e in bought if e[5] and not set(e[4] or b"") & set(skip) and (i := item_id(e[4], table)) is not None]
            return sum(cost.get(i) == price for i, price in rows), len(rows)
        print("price in the packet equals the public price, items from final inventories: {:,} of {:,}".format(*fair(ids)))
        more = learn_prices(ids, [(e[4], e[5]) for e in bought], {i: c for i, c in cost.items() if listed[str(i)]["maps"].get("11")})
        print("bytes settled by price alone:", " ".join(f"{h:02x}={b:02x}" for h, b in sorted(more.items()) if h not in ids))
        check("they are the ones in the reader", int(more == ids | PRICED), 1)

    if args.exe:
        def run(g):
            return json.loads(subprocess.run([args.exe.resolve(), "economy", g["path"]], capture_output=True, timeout=60, check=True).stdout)
        with ThreadPoolExecutor(2) as pool:
            reports = list(pool.map(run, games))
        reader = ids | PRICED | RULED
        ms = lambda t: floor(t * 1000 + 0.5)
        good = Counter()
        for i, r in enumerate(reports):
            mine = [p for p in people if p["game"] == i]
            good["levels"] += r["timeline"] == "ok" and all(q["levels"] == [dict(timeMs=ms(t), level=n) for t, n in p["levels"]] for p, q in zip(mine, r["players"]))
            good["minutes"] += r["timeline"] == "ok" and all(
                [list(m.values()) for m in q["minutes"]] == [[ms(t), *(floor(f32(raw, at)) for at in FIELDS.values()), u32(raw, BOUGHT_AT)] for t, raw in p["score"]]
                for p, q in zip(mine, r["players"]))
            def shop(p):
                out = []
                for t, n, s, to, k, c, g in p["events"]:
                    row = dict(slot=s, to=to, price=None if c is None else floor(c), goldLeft=None if g is None else floor(g))
                    # What does not apply is left out. An unknown item is null and an empty slot 0.
                    item = {} if n in ("swapped", "undone") else dict(item=0 if k == EMPTY else item_id(k, reader))
                    out.append(dict(timeMs=ms(t), event=n) | {a: b for a, b in row.items() if b is not None} | item)
                return out
            solved = [final(p, reader) == board(p) for p in mine]
            missing = len(solved) - sum(solved)
            good["items"] += r["timeline"] == "ok" and r["itemsStatus"] == ("ok" if not missing else "partial" if missing < 4 else "conflict") and all(
                (q["itemsStatus"], q["items"]) == (("ok", shop(p)) if ok else ("unresolved", None)) for p, q, ok in zip(mine, r["players"], solved, strict=True))
            # The last keyframe is up to a minute before the end.
            good["duration"] += r["durationMs"] == games[i]["end"] and all(0 <= r["durationMs"] - ms(p["score"][-1][0]) < 61000 for p in mine)
        for part, n in good.items():
            check(f"rofl.exe {part} equal to these", n, len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
