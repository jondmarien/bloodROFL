"""Prove where 16.24 missiles start, how fast they fly and where they end, from replay files alone.

A spell missile is created by packet 448: its place, start, end, direction, velocity and speed, how it
gains or loses speed, the unit it follows and the champion that fired it. Packet 531 changes its speed
in the air, 1021 names the units it touches and 503 stops it. Other spells and all basic attacks have no such
packet: the cast (901) or the attack (1131, 1266, 680) names the missile and its target, packet 95
launches it and 503 stops it. Byte tables are learned
from the first replay (speeds and ids in casts from the other half of the replays) and tested on the others: against movement,
against damage, and against keyframes, which store where each missile is at that moment. Then the
flights of champions are put together once more and compared with rofl.exe missiles. Prints
totals only, never names. Needs Python 3.14+, no packages. Findings: docs/research/16.24-missiles.md

    python -I scripts/research/missiles_16_24.py DIR [DIR ...] --expect 10 --exe rofl.exe
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from math import dist, floor, hypot, inf, sqrt
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import aim_16_24 as aim
import combat_16_24 as combat
import positions_16_24 as moving
import rofl_16_24 as rofl
from combat_16_24 import rotl, swap
from deaths_16_24 import BUILDS

MISSILE, LAUNCH, STOP, GONE, TOUCH, SIZE, TURN = 448, 95, 503, 562, 1021, 411, 531
MINION, MONSTER = 1225, 627  # They give units their id. rofl.exe paths gives the same units their way.
ATTACKS = (1131, 1266, 680)  # By champions, the same in short, and by minions.
KEEP = {MISSILE, LAUNCH, STOP, GONE, TOUCH, SIZE, TURN, MINION, MONSTER, combat.CAST, combat.DEATH, *ATTACKS}
FIXED, TAIL, ZERO = bytes.fromhex("b170b1b1"), bytes.fromhex("8e8e9292"), b"\xaa" * 4
R256 = range(256)
# Tables found as short sums. The votes of the first replay have to agree with them.
END = bytes(rotl(rotl(h + 127 & 255, 1) + 159 & 255, 1) ^ 254 for h in R256)
WAY = bytes(rotl(swap(swap(rotl(h ^ 255, 7)) ^ 93), 5) + 198 & 255 for h in R256)
NEWID = bytes(rotl(swap(rotl(h ^ 255, 6)) ^ 56, 4) + 128 & 255 for h in R256)
VICTIM = bytes(rotl(swap(rotl(h, 6)), 7) for h in R256)
GOAL = bytes((rotl(h, 5) + 125 & 255) ^ 173 for h in R256)  # The id of the unit that is followed.
MOST = bytes(rotl(swap(h + 88 & 255), 6) for h in R256)
LEAST = bytes(rotl(swap(rotl(h + 85 & 255, 7) + 83 & 255), 3) for h in R256)
TURNED = bytes(swap((rotl(h, 5) + 35 & 255) ^ 121) + 7 & 255 for h in R256)
TOUCHED = bytes(rotl(rotl(h + 149 & 255, 1) + 26 & 255, 7) for h in R256)
# No sum was found for these two. Single bytes, from spells whose speed a keyframe shows. Other bytes are not known.
GAIN = {0x77: 0x00, 0xed: 0x48, 0x2b: 0x44, 0xf2: 0x80, 0x7d: 0xed, 0x84: 0x40, 0x15: 0x9c, 0xd2: 0xc5, 0x9a: 0xe1,
        0xca: 0xfa, 0xcd: 0xa2, 0xa9: 0x45, 0x43: 0x96, 0xe8: 0x43, 0x66: 0xc4, 0xec: 0x7a, 0x8e: 0xc0, 0x32: 0x0f}
CHANGE = {0x4b: 0x00, 0x67: 0x41, 0x35: 0x20, 0x3c: 0x42, 0x40: 0xc8, 0x6d: 0x43, 0xfb: 0xc4, 0xc9: 0xbb, 0xae: 0x80,
          0x02: 0x44, 0xe3: 0xfa}
ODD = bytes.fromhex("02c9ae4b")  # Of Brand's missiles. It would be +1500, but they arrive too late for that.


def load(exe, path):
    data = rofl.read(path)
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    live, keys = defaultdict(list), []
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        for b in rofl.blocks(body):
            if rec.tag == 1 and b.packet in KEEP:
                live[b.packet].append((b.time, b.param, body[b.start:b.start + b.length]))
            elif rec.tag == 2 and b.packet == MISSILE:
                keys.append((b.time, b.param, body[b.start:b.start + b.length]))
    dead = {p for _, p, _ in live[combat.DEATH]}
    base = next(b for b in combat.KILLERS if all(0 <= p - b < 10 for p in dead))
    casts = []
    for t, p, raw in live[combat.CAST]:
        at = combat.ANCHOR.search(raw, 28)
        if at and 0 <= p - base < 10:
            casts.append((t, p - base, aim.slot_of(raw), raw[at.end() + 4:at.end() + 16], raw[aim.TARGET], raw[at.start() - 6:at.start() - 3], goal(raw)))

    def ask(command):
        run = subprocess.run([exe, command, str(path)], capture_output=True)
        if run.returncode:
            raise SystemExit(f"rofl.exe {command} failed")  # Without the path, which holds the match id.
        return json.loads(run.stdout)
    walks = hits = None
    units = {}
    if base == aim.BASE:
        every = ask("paths")["units"]
        walks = {u["slot"]: u["path"] for u in every if u["kind"] == "champion"}
        units = {base + s: p for s, p in walks.items()}
        born = defaultdict(list)
        for kind, packet in (("minion", MINION), ("monster", MONSTER)):
            for t, p, _ in live[packet]:
                born[kind, round(t * 1000)].append(p)
        for u in every:
            ids = next((i for d in (0, 1, -1) if (i := born.get((u["kind"], u["bornMs"] + d)))), None)
            if ids and (u["kind"] == "minion" or len(ids) == 1):  # Monsters that come together are not told apart.
                units[ids.pop(0)] = u["path"]
        hits = defaultdict(list)
        for h in ask("damage")["hits"]:
            if h["source"] is not None and h["source"] != h["target"]:
                hits[h["source"]].append((h["timeMs"] / 1000, h["target"]))
    return dict(path=path, base=base, champions=[p["SKIN"] for p in json.loads(meta["statsJson"])], live=live, keys=keys, casts=casts, walks=walks, hits=hits, units=units)


# --- tables ----------------------------------------------------------------------


def learn(samples, sure=4):
    """One table from pairs of hidden and plain bytes. Later rounds trust pairs that mostly agree."""
    table = {}
    for _ in range(6):
        vote = defaultdict(Counter)
        for hidden, plain in samples:
            agree = sum(table.get(h) == p for h, p in zip(hidden[:sure], plain))
            weight = 1 if not table else 0 if agree < 2 else 20 if agree > 2 else 2
            if weight:
                for h, p in zip(hidden[:4 if agree > 2 else sure], plain):
                    vote[h][p] += weight
        pairs = [(n * n / sum(c.values()), h, p) for h, c in vote.items() for p, n in c.items()]
        column = Counter()
        for c in vote.values():
            column.update(c)
        table, used = {}, set()
        for _, h, p in sorted(((n / column[p], h, p) for n, h, p in pairs), reverse=True):
            if h not in table and p not in used:
                table[h] = p
                used.add(p)
    return table


def read_id(raw, at, table):
    """A unit id of 7 bits per byte, low group first, and the place behind it."""
    value = 0
    for i, h in enumerate(raw[at:at + 4]):
        p = table.get(h) if isinstance(table, dict) else table[h]
        if p is None:
            return None, at
        value |= (p & 127) << 7 * i
        if p < 128:
            return value | 0x40000000, at + i + 1
    return None, at


def number(raw, table, form):
    return struct.unpack(form, bytes(table.get(h, 0) for h in raw) if isinstance(table, dict) else raw.translate(table))


def goal(raw, end=None):
    """The unit that a missile, a cast or an attack is meant for. Its id ends before four fixed bytes, or where a short attack says."""
    end = raw.find(FIXED, 28) if end is None else end
    at = end - 1
    while at > 0 and raw[at - 1].to_bytes().translate(GOAL)[0] > 127:
        at -= 1
    unit, stop = read_id(raw, at, GOAL)
    return unit if stop == end and (raw[end:end + 4] != FIXED or raw[at - 2] == 0x39) else None


def selector(raw, bit):
    return int.from_bytes(raw[:12], "little") >> bit & 7


def block(raw):
    """Where the cast block starts. A missile along a line has six more floats before it."""
    return 48 if raw[3] & 0x80 else 24


def learn_places(game, aims):
    """The place, the start and the end, from the two places that the cast block repeats."""
    place, first, second = [], [], []
    for _, _, raw in game["live"][MISSILE]:
        tail = raw.find(TAIL)
        zero = raw.find(ZERO, raw.find(FIXED))
        start = raw[zero + 8:zero + 20].translate(aims[0])
        z, h, x = (start[i:i + 4] for i in (0, 4, 8))
        if len(start) == 12 and all(-3000 < v < 18000 for v in struct.unpack("<fff", start)):
            place += (raw[12:16], x), (raw[16:20], z), (raw[20:24], h)
            first += (raw[tail - 36:tail - 32], x), (raw[tail - 32:tail - 28], h), (raw[tail - 28:tail - 24], z)
            second += (raw[tail - 24:tail - 20], x[::-1]), (raw[tail - 20:tail - 16], z[::-1])
    return [learn(s) for s in (place, first, second)]


def on_map(x, z, h):
    return -5000 < x < 20000 and -5000 < z < 20000 and -400 < h < 700 and min(abs(x), abs(z)) > 1


def tried(tables, raw):
    """The older way to read the layout, kept as a test: all numbers of floats before and behind the end that put three places on the map."""
    tail, ways = raw.find(TAIL), []
    for after in range(4):
        e = tail - 12 - 4 * after
        x, h, z = struct.unpack("<fff", raw[e:e + 12].translate(END))
        if on_map(x, z, h):
            for before in range(5):
                s = e - 24 - 4 * before
                ax, ah, az = number(raw[s:s + 12], tables["first"], "<fff")
                bx, bz, bh = number(raw[s + 12:s + 24], tables["second"], ">fff")
                if on_map(ax, az, ah) and on_map(bx, bz, bh):
                    ways.append((before, after))
    return ways


def shape(raw):
    """Floats before the end, floats behind it and bytes of speed, from selectors of three bits."""
    least, gain, most, speed = (selector(raw, bit) != none for bit, none in ((17, 2), (0, 6), (35, 3), (86, 7)))
    bow = int.from_bytes(raw[:12], "little") >> 51 & 15 != 8
    return least + 3 * bow + (selector(raw, 6) != 4), gain + most, 4 * speed


def parse(tables, raw):
    """A missile. The selectors tell which fields are there, so the length is exact."""
    before, after, size = shape(raw)
    tail = len(raw) - size - 4
    e = tail - 12 - 4 * after
    s = e - 24 - 4 * before
    if s < block(raw) + 27 or raw[tail:tail + 4] != TAIL:
        return None
    x, _, z = struct.unpack("<fff", raw[e:e + 12].translate(END))
    ax, _, az = number(raw[s:s + 12], tables["first"], "<fff")
    px, pz, _ = number(raw[12:24], tables["place"], "<fff")
    if not all(abs(v) < 60000 for v in (x, z, ax, az, px, pz)):
        return None
    m = dict(start=(ax, az), end=(x, z), after=after, gain=0.0, least=0.0, most=inf)
    at = e + 12
    if selector(raw, 0) != 6:
        m["gain"] = number(raw[at:at + 4], GAIN, "<f")[0] if all(h in GAIN for h in raw[at:at + 4]) else None
        at += 4
    if selector(raw, 35) != 3:
        m["most"] = struct.unpack("<f", raw[at:at + 4].translate(MOST))[0]
    if selector(raw, 17) != 2:
        m["least"] = struct.unpack(">f", raw[e - 4 * before:e - 4 * before + 4].translate(LEAST))[0]
    m.update(place=(px, pz), line=raw[3] >> 7, code=raw[tail + 4:tail + 8], by=read_id(raw, block(raw) + 13, tables["caster"])[0], goal=goal(raw))
    m["length"] = dist(m["place"], m["end"])
    m["speed"] = m["velocity"] = None
    if len(m["code"]) == 4 and all(h in tables.get("speed", ()) for h in m["code"]):
        m["speed"] = number(m["code"], tables["speed"], "<f")[0]
    if m["line"]:
        m["way"] = number(raw[24:36], WAY, ">fff")
        if "velocity" in tables:
            m["velocity"] = number(raw[36:48], tables["velocity"], ">fff")[::2]
    return m


def missiles(tables, game):
    after = defaultdict(list)
    for packet in (STOP, GONE, TOUCH):
        for t, p, _ in game["live"][packet]:
            after[p].append((t, packet))
    for t, p, raw in game["live"][MISSILE]:
        if m := parse(tables, raw):
            later = [(x, k) for x, k in after[p] if x >= t]
            m.update(raw=raw, time=t, id=p, stop=next((x for x, k in later if k != TOUCH), None), touch=[x for x, k in later if k == TOUCH])
            yield m


def learn_velocity(tables, game):
    """A round speed fits the flights that reach their end, and with the direction it gives the velocity."""
    flights, groups = defaultdict(list), defaultdict(list)
    for m in missiles(tables, game):
        if m["line"] and m["length"] > 250 and not m["after"] and len(m["code"]) == 4:
            groups[m["code"]].append(m)
            if m["stop"] and m["stop"] - m["time"] > 0.2 and not m["touch"]:
                flights[m["code"]].append((m["length"], m["stop"] - m["time"]))
    speeds = {}
    for code, rows in flights.items():
        ranked = []
        for v in range(100, 7001, 50):
            late = [x for n, t in rows if -0.002 < (x := t - n / v) < 0.036]
            if late:
                ranked.append((len(late) * (1 - 3 * abs(sum(late) / len(late) - 0.017)), v, len(late)))
        if ranked and max(ranked)[2] >= max(8, 0.6 * len(rows)):
            speeds[code] = max(ranked)[1]
    samples = []
    for code, v in speeds.items():
        for m in groups[code]:
            x, z = ((e - p) / m["length"] * v for e, p in zip(m["end"], m["place"]))
            samples.append((m["raw"][36:40], struct.pack(">f", x)))
            samples.append((m["raw"][44:48], struct.pack(">f", z)))
    return learn(samples, 3), len(speeds)


def learn_speed(tables, games):
    samples = []
    for game in games:
        for m in missiles(tables, game):
            if m["line"] and len(m["code"]) == 4 and 20 < (v := hypot(*m["velocity"])) < 200000:
                samples.append((m["code"], struct.pack("<f", round(v) if abs(v - round(v)) < 0.05 else v)))
    return learn(samples)


def learn_attack_id(game):
    """The next launch of the same unit names the missile of an attack."""
    launches, samples = defaultdict(list), []
    for t, p, raw in game["live"][LAUNCH]:
        launches[p].append((t, read_id(raw, 1, NEWID)[0]))
    for packet in ATTACKS:
        for t, p, raw in game["live"][packet]:
            i = bisect_left(launches[p], (t - 0.01, 0))
            if i < len(launches[p]) and launches[p][i][0] < t + 0.6 and (u := launches[p][i][1]):
                samples.append((raw[4:7], combat.varint(u & 0xffffff)))
    return learn(samples, 3)


def learn_cast_id(games):
    """The same for spells: the id ends three bytes before the direction."""
    samples = []
    for game in games:
        made, launches = {p for _, p, _ in game["live"][MISSILE]}, defaultdict(list)
        for t, p, raw in game["live"][LAUNCH]:
            if (u := read_id(raw, 1, NEWID)[0]) not in made:
                launches[p - game["base"]].append((t, u))
        for t, s, slot, _, _, name, _ in game["casts"]:
            i = bisect_left(launches[s], (t - 0.01, 0))
            if 0 <= slot < 4 and i < len(launches[s]) and launches[s][i][0] < t + 0.5:
                plain = combat.varint(launches[s][i][1] & 0xffffff)
                samples.append((name[3 - len(plain):], plain))
    return learn(samples, 3)


def round_speed(flights):
    """The speed in steps of 50 that most flights to the end fit, or None."""
    ranked = []
    for v in range(300, 5001, 50):
        late = [x for n, t in flights if t > 0.15 and n > 150 and -0.002 < (x := t - n / v) < 0.036]
        if late:
            ranked.append((len(late) * (1 - 3 * abs(sum(late) / len(late) - 0.017)), v, len(late)))
    return max(ranked)[1] if ranked and max(ranked)[2] >= max(5, 0.25 * len(flights)) else None


# --- tests -----------------------------------------------------------------------


def where(m, t, speed):
    """The drawn place: from the first place towards the end at the stored speed."""
    f = min(1, speed * (t - m["time"]) / m["length"]) if m["length"] else 0
    return tuple(p + (e - p) * f for p, e in zip(m["place"], m["end"]))


def spot_of(game, unit, t):
    path = game["units"].get(unit)
    return aim.where(path, t) if path else None


PACE, LONGEST = 60, 12  # Steps a second, and the longest flight in seconds. What flies longer has an end that was missed.


def pursuit(m, t, follow=None, turns=(), until=None):
    """The places of a missile, 60 a second, until a time. `follow` gives the place of its target at a time.
    With `until` it arrives then, whatever the target does. Else its speed tells. Also gives when it arrived.
    blood/flights.blood has the same."""
    now, here, to, v, met = m["time"], m["place"], m["end"], m["speed"], None
    out, turns = [here], [x for x in turns if m["time"] - 0.01 <= x[0] <= t]
    while m["time"] + (len(out) - 1) / PACE < t and (len(out) - 1) / PACE < LONGEST:
        grid = m["time"] + len(out) / PACE
        while now < grid:
            then = turns[0][0] if turns and now < turns[0][0] < grid else grid
            to = follow and follow(then) or to
            left, step = apart(here, to), then - now
            if until is not None:
                way = left * min(1, step / max(step, until - now))
            else:
                w = min(max(v + m["gain"] * step, min(v, m["least"])), max(v, m["most"]))
                way, v = (v + w) / 2 * step, w
            if left <= way:
                here, met = to, then if met is None else met
            else:
                here = tuple(a + (b - a) * (way / left) for a, b in zip(here, to))
            now = then
            while turns and turns[0][0] <= now:
                _, more, place = turns.pop(0)
                v, here = v + more, place or here
        out.append(here)
    return out, met


def apart(a, b):
    return sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)


def fly(m, t, follow=None, turns=(), until=None):
    """Where a missile is, between the two nearest steps."""
    way, _ = pursuit(m, t, follow, turns, until)
    past = max(0, (t - m["time"]) * PACE)
    i = int(past)
    return tuple(a + (b - a) * (past - i) for a, b in zip(way[i], way[i + 1])) if i + 1 < len(way) else way[-1]


def lasts(m, whole):
    """How long a missile takes to its end if nothing stops it, or None."""
    v, gain = m["speed"], m["gain"]
    if not v or v <= 0:
        return None
    if not gain:
        return whole / v
    last = max(v, m["most"]) if gain > 0 else min(v, m["least"])
    time = (last - v) / gain
    gone = (v + last) / 2 * time
    if gone >= whole:
        return (sqrt(v * v + 2 * gain * whole) - v) / gain
    return time + (whole - gone) / last if last > 0 else None


def turn(raw):
    """Packet 531: how much speed a missile gains at once, and where it is then. None if it is in a longer form or not known."""
    at = len(raw) - 12
    if at not in (7, 11) or raw[7:at] == ODD or not all(h in CHANGE for h in raw[7:at]):
        return None
    x, _, z = struct.unpack(">fff", raw[at:].translate(TURNED))
    return number(raw[7:at], CHANGE, ">f")[0] if at == 11 else 0.0, (x, z) if abs(x) < 60000 else None


def touched(raw):
    """Packet 1021: each unit with its place."""
    at, out = 4, []
    while at + 14 <= len(raw):
        unit, at = read_id(raw, at, NEWID)
        if unit is None or at + 12 > len(raw):
            break
        x, _, z = struct.unpack("<fff", raw[at:at + 12].translate(TOUCHED))
        out.append((unit, (x, z)))
        at += 13
    return out


def steady(m):
    """The time of flight of a missile that needs the same time for any way. Its speed is not a whole number then."""
    time = m["length"] / m["speed"]
    return round(time * 20) / 20 if abs(time * 20 - round(time * 20)) < 0.04 and abs(m["speed"] - round(m["speed"])) > 0.01 else None


def victim(raw, table):
    u, at = read_id(raw, 4, table)
    if u and len(raw) >= at + 12:
        x, _, z = struct.unpack("<fff", raw[at:at + 12].translate(VICTIM))
        return u, (x, z)
    return None, None


def aimed_at(packet, raw):
    """The unit an attack is meant for."""
    at = raw.find(FIXED, 28)
    return goal(raw, at if at > 0 else len(raw) - (0 if packet == ATTACKS[1] else 8))


def test(tables, game):
    n, far, spells = Counter(), defaultdict(list), defaultdict(lambda: [0, 0])
    base, walks, hits = game["base"], game["walks"], game["hits"]
    flying, mine = defaultdict(list), defaultdict(list)
    for t, p, raw in game["live"][MISSILE]:
        n["missiles"] += 1
        n["tail where the selectors say"] += raw[len(raw) - shape(raw)[2] - 4:len(raw) - shape(raw)[2]] == TAIL
        ways = tried(tables, raw)
        n["fit once"] += len(ways) == 1
        n["fit twice"] += len(ways) > 1
        n["selectors say the same"] += len(ways) == 1 and ways[0] == shape(raw)[:2]
    turns = defaultdict(list)
    for t, p, raw in game["live"][TURN]:
        if x := turn(raw):
            turns[p].append((t, *x))
    for m in missiles(tables, game):
        flying[m["id"]].append(m)
        n["read"] += 1
        n["with a gain"] += m["gain"] != 0
        n["with a gain that is not known"] += m["gain"] is None
        s, slow = (m["by"] or 0) - base, m["speed"]
        if m["least"] and m["most"] < inf and slow:
            n["with a least and a most speed"] += 1
            n["starts between them"] += m["least"] <= slow <= m["most"]
        if m["goal"]:
            n["with a target"] += 1
            if spot := spot_of(game, m["goal"], m["time"]):
                far["end to the target"].append(dist(spot, m["end"]))
                if 0 <= (q := m["goal"] - base) < 10 and (other := spot_of(game, base + (q + 1) % 10, m["time"])):
                    far["control, end to the next champion"].append(dist(other, m["end"]))
        follow = partial(spot_of, game, m["goal"]) if m["goal"] and (spot := spot_of(game, m["goal"], m["time"])) and dist(spot, m["end"]) < 100 else None
        m["follow"] = follow
        if m["line"] and slow and m["gain"] and not m["touch"] and not follow and m["length"] > 250 and m["stop"] and m["id"] not in turns:
            _, met = pursuit(m, m["stop"])
            n["flights with a gain"] += 1
            n["flights with a gain that are at the end at the stop"] += met is not None and met <= m["stop"] + 1 / PACE
            n["the same a tenth of a second before"] += met is not None and met <= m["stop"] - 0.1
        if follow and slow and m["gain"] == 0 and not turns[m["id"]] and m["stop"] and m["length"] > 250 and (there := follow(m["stop"])):
            kind = ("with" if m["line"] else "without") + " a velocity"
            far[f"{kind}, missile to its target at the stop, drawn as before"].append(dist(where(m, m["stop"], slow), there))
            far[f"{kind}, missile to its target at the stop"].append(dist(fly(m, m["stop"], follow), there))
            far[f"{kind}, control, 0.1 s before the stop"].append(dist(fly(m, m["stop"] - 0.1, follow), there))
        if m["line"] and slow == 200 and follow:
            for x in turns[m["id"]]:
                if m["time"] <= x[0] <= (m["stop"] or 0) and x[2]:
                    far["place in 531 to the place reckoned without it"].append(dist(x[2], fly(m, x[0], follow, [(a, b, None) for a, b, _ in turns[m["id"]] if a < x[0]])))
                    far["control, place in 531 to the start"].append(dist(x[2], m["place"]))
        if m["line"]:
            n["lines"] += 1
            v = hypot(*m["velocity"])
            n["way of length 1"] += abs(hypot(*m["way"]) - 1) < 0.001
            if m["length"] > 50 and v > 1:
                n["lines that move"] += 1
                n["velocity points to the end"] += max(abs(a / v - (e - p) / m["length"]) for a, e, p in zip(m["velocity"], m["end"], m["place"])) < 0.03
            if len(m["code"]) == 4:
                n["lines with a speed"] += 1
                n["speed read"] += slow is not None
                n["speed is the velocity"] += slow is not None and abs(slow - v) < max(1, 0.001 * v)
        if not 0 <= s < 10 or m["length"] < 50:
            continue
        mine[s].append(m)
        n["fired by champions"] += 1
        n["stopped"] += m["stop"] is not None
        n["not stopped but touched"] += m["stop"] is None and bool(m["touch"])
        n["with a speed"] += slow is not None
        n["neither end nor speed"] += m["stop"] is None and not m["touch"] and slow is None
        if slow and m["stop"] and not m["touch"] and not m["after"] and m["line"]:
            late = m["stop"] - m["time"] - m["length"] / slow
            n["flights"] += 1
            n["flights that reach the end on time"] += -0.01 < late < 0.05
            n["flights cut short"] += late <= -0.01
        if walks and (spot := aim.where(walks[s], m["time"])) and (other := aim.where(walks[(s + 5) % 10], m["time"])):
            far["start to its champion"].append(dist(spot, m["place"]))
            far["control, start to an enemy"].append(dist(other, m["place"]))
        if walks and slow and m["line"] and 300 < slow < 6000 and m["length"] > 300 and (m["stop"] or m["touch"]):
            for t in {*m["touch"], m["stop"] or m["touch"][-1]}:
                i = bisect_left(hits[s], (t - 0.02, -1))
                hurt = {v for x, v in hits[s][i:i + 9] if x < t + 0.02}
                if len(hurt) == 1 and (spot := aim.where(walks[hurt.pop()], t)):
                    here = where(m, t, slow)
                    far["missile to the champion it hits"].append(dist(here, spot))
                    far["control, its start to that champion"].append(dist(m["place"], spot))
                    far["control, flown the other way"].append(dist([2 * p - q for p, q in zip(m["place"], here)], spot))
    for s, rows in mine.items():
        rows.sort(key=lambda m: m["time"])
    touch = defaultdict(list)
    for t, p, raw in game["live"][TOUCH]:
        n["touch packets"] += 1
        for unit, spot in touched(raw):
            touch[p].append((t, unit, spot))
            n["units touched"] += 1
            if there := spot_of(game, unit, t):
                far["place in 1021 to the unit"].append(dist(there, spot))
    for m in (m for rows in mine.values() for m in rows):
        n["by kind", "without a velocity" if not m["line"] else "changed by 531" if turns[m["id"]] else "without a speed" if not m["speed"] else "with a gain" if m["gain"] != 0 else "straight" if not m["follow"]
          else "follows, in a fixed time" if steady(m) else "follows"] += 1
        n["without a velocity, with a stored speed"] += not m["line"] and m["speed"] is not None
        if m["line"] and m["speed"] and m["stop"] and m["length"] > 250 and not m["goal"] and m["gain"] == 0 and not turns[m["id"]]:
            n["lines of champions that stop"] += 1
            if m["stop"] - m["time"] > m["length"] / m["speed"] - 0.02:
                n["at the end"] += 1
            else:
                n["earlier, at a touch"] += any(abs(t - m["stop"]) < 0.01 for t, *_ in touch[m["id"]])
                if not any(abs(t - m["stop"]) < 0.01 for t, *_ in touch[m["id"]]):
                    n["earlier, without a touch"] += 1
                    n["of these, less than 0.05 s early"] += game["champions"][m["by"] - base] != "Graves" and m["stop"] - m["time"] > m["length"] / m["speed"] - 0.05
                    n["of these, by Graves"] += game["champions"][m["by"] - base] == "Graves"
    launched, stops, made, keyed = {}, defaultdict(list), [], defaultdict(list)
    for t, p, raw in game["live"][LAUNCH]:
        launched.setdefault((read_id(raw, 1, NEWID)[0], p - base), []).append(t)
    for t, p, _ in game["live"][STOP]:
        stops[p].append(t)
    for t, p, raw in game["keys"]:
        if k := parse(tables, raw):
            keyed[p].append((t, k))
    for t, s, slot, start, target, name, who in game["casts"]:
        if (there := spot_of(game, who, t)) and dist(aim.place(target, tables["aim"][1]), there) < 1e9:
            far["aimed place of a cast to its target"].append(dist(aim.place(target, tables["aim"][1]), there))
        if 0 <= slot < 4:
            near = [m for m in mine[s] if t - 0.01 <= m["time"] < t + 0.6]
            n["Q, W, E and R"] += 1
            n["followed by a missile"] += bool(near)
            go = None
            for size in (3, 2):
                u, at = read_id(name[3 - size:], 0, tables["cast id"])
                if u and at == size and u not in flying and (go := next((x for x in launched.get((u, s), ()) if t - 0.01 <= x < t + 1.5), None)):
                    break
            n["named and then launched"] += bool(go)
            n["with either"] += bool(go or near)
            spells[game["champions"][s], slot][bool(go or near)] += 1
            if go:
                a, b = aim.place(start, tables["aim"][0]), aim.place(target, tables["aim"][1])
                end = next((x for x in stops[u] if x >= go), None)
                n["named, launched and stopped"] += end is not None
                hurt = {v for x, v in hits[s][bisect_left(hits[s], (end - 0.02, -1)):][:9] if x < end + 0.02} if walks and end else ()
                made.append(dict(spell=(game["champions"][s], slot), start=a, end=b, t0=go, t1=end, windup=go - t,
                                 touch=[(x, spot) for x, _, spot in touch[u] if end and go <= x <= end + 0.01],
                                 hurt=aim.where(walks[hurt.pop()], end) if len(hurt) == 1 else None,
                                 keys=[(x, k["place"], k["end"], k["speed"]) for x, k in keyed[u] if go <= x and end and x <= end]))
            n["control, missile in the 0.6 s before"] += any(t - 0.61 <= m["time"] < t - 0.01 for m in mine[s])
            lines = [m for m in near if m["line"] and m["speed"] and dist(m["place"], aim.place(start, tables["aim"][0])) < 60]
            b = aim.place(target, tables["aim"][1])
            if lines and dist(aim.place(start, tables["aim"][0]), b) > 50:
                m = lines[0]
                t1 = m["stop"] or (m["touch"][-1] if m["touch"] else m["time"] + m["length"] / m["speed"])
                far["aimed place to the far end"].append(dist(b, m["end"]))
                far["aimed place to the real end"].append(dist(b, where(m, t1, m["speed"])))
    launches, aimed = defaultdict(list), defaultdict(list)
    for t, p, raw in game["live"][LAUNCH]:
        u = read_id(raw, 1, NEWID)[0]
        launches[u].append(t)
        n["launches"] += 1
        n["launches by champions of attacks"] += 0 <= p - base < 10 and u not in flying
    for packet in ATTACKS:
        for t, p, raw in game["live"][packet]:
            u, spot = victim(raw, tables["attack id"])
            if u:
                who = aimed_at(packet, raw)
                n["attacks"] += 1
                n["attacks with a target"] += who is not None
                if there := spot_of(game, who, t):
                    far["place in an attack to its target"].append(dist(there, spot))
                aimed[u].append((t, spot, who))
    launcher, shots, speeds = defaultdict(list), defaultdict(list), {}  # The speed of the attacks of each champion, from its own launches.
    for t, p, raw in game["live"][LAUNCH]:
        u = read_id(raw, 1, NEWID)[0]
        launcher[u].append((t, p))
        if 0 <= p - base < 10 and u not in flying and (goals := [x for x in aimed[u] if x[0] <= t + 0.01]) and (t1 := next((x for x in stops[u] if x > t), None)):
            if (a := spot_of(game, p, t)) and (b := spot_of(game, goals[-1][2], t1)):
                shots[p].append((dist(a, b), t1 - t))
    for p, rows in shots.items():
        speeds[p] = round_speed(rows)
    sized = {(t, p) for t, p, _ in game["live"][SIZE]}
    n["launches whose missile has a size packet then"] += sum((t, u) in sized for u, ts in launches.items() for t in ts)
    for t, p, raw in game["keys"]:  # Keyframes hold where each missile is now.
        k = parse(tables, raw)
        if not k:
            continue
        if old := [m for m in flying.get(p, ()) if m["time"] <= t + 0.01]:
            m = old[-1]
            if not m["line"] and 0 <= (m["by"] or 0) - base < 10:
                n["missiles of champions without a velocity in a keyframe"] += 1
                n["that the keyframe puts at their start"] += dist(m["place"], k["place"]) < 1
                if spot := m["follow"] and m["follow"](t):
                    far["keyframe, missile without a velocity, its end to the target then"].append(dist(spot, k["end"]))
                    far["control, its end to the end at the launch"].append(dist(m["end"], k["end"]))
            if m["line"] and 100 < m["length"] < 60000 and m["speed"] and m["gain"] is not None:
                turned = [x for x in turns[p] if m["time"] - 0.01 <= x[0] <= t]
                whole = steady(m) if m["follow"] and not turned else None
                kind = "changed by 531" if turned else "with a gain" if m["gain"] else "follows, in a fixed time" if whole else "follows" if m["follow"] else "straight"
                spot = fly(m, t, m["follow"], turned, whole and m["time"] + whole)
                for name in (kind, "all"):
                    far[f"keyframe, {name}, drawn as before"].append(dist(where(m, t, m["speed"]), k["place"]))
                    far[f"keyframe, {name}"].append(dist(spot, k["place"]))
                far["control, spell missile to its start"].append(dist(m["place"], k["place"]))
        elif p not in flying:
            n["attacks in the air"] += 1
            t0 = [x for x in launches[p] if x <= t + 0.01]
            t1 = [x for x in stops[p] if x >= t - 0.01]
            spot = [s for x, s, _ in aimed[p] if x <= t + 0.01]
            who = [u for x, _, u in aimed[p] if x <= t + 0.01]
            by = next((x for t1_, x in reversed(launcher[p]) if t1_ <= t + 0.01), None)
            n["attacks with launch, target and stop"] += bool(t0 and t1 and spot)
            if t0 and t1 and spot and t1[0] > t0[-1]:
                f = (t - t0[-1]) / (t1[0] - t0[-1])
                far["keyframe, basic attack"].append(dist([a + (e - a) * f for a, e in zip(k["start"], spot[-1])], k["place"]))
                far["control, basic attack to its start"].append(dist(k["start"], k["place"]))
                if spot_of(game, who[-1], t):
                    m = dict(time=t0[-1], place=k["start"], end=spot[-1], gain=0.0, least=0.0, most=inf, speed=0.0)
                    follow = partial(spot_of, game, who[-1])
                    even = dist(fly(m, t, follow, until=t1[0]), k["place"])
                    far["keyframe, basic attack, the same ones as before"].append(far["keyframe, basic attack"][-1])
                    far["keyframe, basic attack that follows"].append(even)
                    if v := speeds.get(by):
                        m["speed"] = v
                        n["attacks of champions with a stored and a fitted speed"] += 1
                        n["fitted speed is the stored one"] += abs(v - (k["speed"] or 0)) < 1
                        far["keyframe, attack of a champion, as before"].append(far["keyframe, basic attack"][-1])
                        far["keyframe, attack of a champion that follows, evenly"].append(even)
                        # The fitted speed is used if it arrives at the stop.
                        fits = dist(fly(m, t1[0], follow), follow(t1[0])) < 1 and dist(fly(m, t1[0] - 0.07, follow), follow(t1[0] - 0.07)) > 1
                        far["keyframe, attack of a champion that follows, with a fitted speed"].append(dist(fly(m, t, follow), k["place"]))
                        far["keyframe, attack of a champion that follows, with a fitted speed if that arrives in time"].append(dist(fly(m, t, follow), k["place"]) if fits else even)
                if walks and 0 <= (s := (k["by"] or 0) - base) < 10 and (here := aim.where(walks[s], t0[-1])):
                    far["attack start to its champion at the launch"].append(dist(here, k["start"]))
    return n, far, dict(spells), made


# --- rofl.exe --------------------------------------------------------------------


SHORTEST = 50  # Map units.


def drawn(tables, steps, game, moves):
    """The missiles of champions in the form of rofl.exe missiles."""
    base, live, turns, out = game["base"], game["live"], defaultdict(list), []
    tick = lambda t: int(t * 10000)
    for packet, what in ((STOP, 0), (GONE, 0), (TOUCH, 1)):
        for t, p, _ in live[packet]:
            turns[p].append((tick(t), what, t, None))
    for t, p, raw in live[LAUNCH]:
        turns[read_id(raw, 1, NEWID)[0]].append((tick(t), 2, t, p))
    made = []
    for t, p, raw in live[MISSILE]:
        if m := parse(tables, raw):
            at = block(raw) + 15
            made.append(dict(m, time=t, id=p, aim=aim.place(raw[at:at + 12], tables["aim"][1])))
            turns[p].append((tick(t), 2, t, None))
    for rows in turns.values():
        rows.sort(key=lambda r: r[:2])
    changes = defaultdict(list)
    for t, p, raw in live[TURN]:
        if x := turn(raw):
            changes[p].append((t, *x))

    def ends(unit, time):
        """The stop, or else the last touch before the id is used again."""
        touched = None
        for _, what, t, _ in turns[unit]:
            if t >= time:
                if what == 0:
                    return t, None
                if what == 2 and t > time + 0.001:
                    break
                if what == 1:
                    touched = t
        return None, touched

    def ending(unit, time):
        stop, touched = ends(unit, time)
        return touched if stop is None else stop

    def launched(unit, by, time):
        return next((t for _, what, t, p in turns.get(unit, ()) if what == 2 and p == by and time - 0.01 <= t < time + 1.5), None)

    def add(slot, kind, start, end, a, b, speed=None, unit=None):
        if start is not None and end is not None and 0 < end - start <= LONGEST and apart(a, b) >= SHORTEST:
            out.append((tick(start), dict(launchedMs=floor(start * 1000 + 0.5), endedMs=floor(end * 1000 + 0.5), slot=slot, kind=kind,
                                          **{"from": [tenth(v) for v in a], "to": [tenth(v) for v in b]}, speed=speed and tenth(speed),
                                          target=unit - base if unit and 0 <= unit - base < 10 else None)))
            return True
    tenth = lambda v: floor(v * 10 + 0.5) / 10
    mine, seen, ids = defaultdict(list), set(), {m["id"] for m in made}
    for m in made:
        if m["by"] is None or not 0 <= (slot := m["by"] - base) < 10:
            continue
        mine[slot].append(m)
        if (same := (slot, m["time"], m["place"], m["end"])) in seen:  # Many spells make two that fly the same way.
            continue
        seen.add(same)
        speed = m["speed"] if m["speed"] and 1 < m["speed"] < 20000 else None
        m = dict(m, speed=speed or 0.0)
        bent, m["gain"] = m["gain"] is None, m["gain"] or 0.0
        stop, touched = ends(m["id"], m["time"])
        end, takes = touched if stop is None else stop, lasts(m, apart(m["place"], m["end"]))
        arrives = None if takes is None else m["time"] + takes
        faster = [x for x in changes[m["id"]] if m["time"] - 0.01 <= x[0] <= (m["time"] + LONGEST if stop is None else stop)]
        if (m["goal"] or bent) and end is not None:  # A target can run away or come closer, so only its end tells.
            pass
        elif faster and stop is None:
            met = pursuit(m, m["time"] + LONGEST, turns=faster)[1]
            end = max(end or m["time"], met or arrives or m["time"])
        elif not faster:
            end = min((x for x in (end, arrives) if x is not None), default=None)
        add(slot, "spell", m["time"], end, m["place"], m["end"], speed, m["goal"])
    paths, dead = defaultdict(list), defaultdict(list)
    for t, raw in moves["moves"]:
        (_, units), = moving.readings(raw, steps)
        for unit, speed, points in units:
            if 0 <= unit - base < 10 and points:
                paths[unit].append((t, speed, points))
    for t, p, _ in live[combat.DEATH]:
        dead[p].append(t)

    def spot(unit, time):
        """Where a champion is. After a death nobody knows until its next step."""
        i = bisect_right(paths[unit], time, key=lambda u: u[0])
        if i and not any(paths[unit][i - 1][0] < t <= time for t in dead[unit]):
            return moving.walk(paths[unit][i - 1], time)
    for t, p, raw, packet in sorted(((*r, k) for k in ATTACKS[:2] for r in live[k]), key=lambda r: r[0]):
        u, target = victim(raw, tables["attack id"])
        if 0 <= p - base < 10 and u and u not in ids and (go := launched(u, p, t)) is not None and (here := spot(p, go)):
            add(p - base, "attack", go, ending(u, go), here, target, unit=aimed_at(packet, raw))
    for t, p, raw in live[combat.CAST]:
        at = combat.ANCHOR.search(raw, 28)
        if not at or raw[0] == 0xec or not 0 <= p - base < 10:  # The release of a charged spell is no cast.
            continue
        a, b = aim.place(raw[at.end() + 4:at.end() + 16], tables["aim"][0]), aim.place(raw[aim.TARGET], tables["aim"][1])
        if any(t - 0.01 <= m["time"] < t + 1.5 and m["aim"] == b for m in mine[p - base]):
            continue
        for size in (3, 2):
            u, n = read_id(raw[at.start() - 3 - size:at.start() - 3], 0, tables["cast id"])
            if u and n == size and u not in ids and (go := launched(u, p, t)) is not None and add(p - base, "cast", go, ending(u, go), a, b):
                break
    return [row for _, row in sorted(out, key=lambda r: r[0])]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--tables", action="store_true", help="print the learned tables")
    args = parser.parse_args()
    bad = []

    def check(name, got, want, least):
        print(f"{name}: {got:,} of {want:,}, {got / max(1, want):.1%}")
        if not want or got < least * want:
            bad.append(name)

    with ProcessPoolExecutor(4) as pool:
        games = [g for g in pool.map(partial(load, args.exe), [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        print("16.24 replays:", len(games))
        if len(games) != args.expect:
            sys.exit(1)
        games.sort(key=lambda g: g["walks"] is None)  # Movement is known in one mode only. It labels the first table.
        first = games[0]
        aims = aim.learn(dict(casts=[c[:5] for c in first["casts"]], walks=first["walks"]))
        tables = dict(aim=aims)
        tables["place"], tables["first"], tables["second"] = learn_places(first, aims)
        vote = [(raw[14:17], combat.varint(p & 0xffffff)) for _, p, raw in first["live"][combat.CAST]]
        tables["caster"] = learn(vote, 3)
        tables["attack id"] = learn_attack_id(first)
        tables["velocity"], count = learn_velocity(tables, first)
        halves = [{**tables, "speed": learn_speed(tables, part), "cast id": learn_cast_id(part)} for part in (games[len(games) // 2:], games[:len(games) // 2])]
        tables = halves[1]
        print("speeds taken from flight times:", count, "| bytes known:", ", ".join(f"{k} {len(v)}" for k, v in tables.items() if k != "aim"))
        results = list(pool.map(test, [halves[i >= len(games) // 2] for i in range(len(games))], games))
        moves = list(pool.map(moving.load, [g["path"] for g in games]))
        steps, _ = moving.solve([moving.lives(g) for g in moves])

        same_ids = [g for g in games if g["base"] == aim.BASE]
        want = list(pool.map(partial(drawn, tables, bytes(steps[b] for b in R256)), same_ids, moves))
    if args.tables:
        for k, t in tables.items():
            if k != "aim":
                print(k, " ".join(f"{t[h]:02x}" if h in t else "--" for h in R256))
    held, far, spells = Counter(), defaultdict(list), defaultdict(lambda: [0, 0])
    for n, f, by, _ in results[1:]:
        held.update(n)
        for k, v in by.items():
            spells[k] = [a + b for a, b in zip(spells[k], v)]
        for k, v in f.items():
            far[k] += v
    groups = defaultdict(list)
    for *_, made in results[1:]:
        for m in made:
            m["length"] = dist(m["start"], m["end"])
            groups[m["spell"]].append(m)
    known = {k: v for k, rows in groups.items() if (v := round_speed([(m["length"], m["t1"] - m["t0"]) for m in rows if m["t1"]]))}
    for k, rows in groups.items():
        for m in rows:
            far["windup of spells without 448, in milliseconds"].append(1000 * m["windup"])
            if k not in known or m["length"] < 50 or m["t1"] is None:
                continue
            held["flights with a measured speed"] += 1
            place = lambda t: [a + (b - a) * min(1, known[k] * (t - m["t0"]) / m["length"]) for a, b in zip(m["start"], m["end"])]
            if m["hurt"] and m["length"] > 300:
                far["spell without 448 to the champion it hits"].append(dist(place(m["t1"]), m["hurt"]))
                far["control, its start to that champion "].append(dist(m["start"], m["hurt"]))
            for t, spot in m["touch"]:
                if m["length"] > 300:
                    far["spell without 448 to the unit it touches"].append(dist(place(t), spot))
                    far["control, its start to that unit"].append(dist(m["start"], spot))
                    far["control, flown the other way "].append(dist([2 * p - q for p, q in zip(m["start"], place(t))], spot))
            for t, spot, end, speed in m["keys"]:
                far["keyframe, spell without 448"].append(dist(place(t), spot))
                far["keyframe, end to the aimed place"].append(dist(end, m["end"]))
                held["speeds that a keyframe shows"] += speed is not None
                held["measured speed within 3% of it"] += speed is not None and abs(speed - known[k]) < 0.03 * speed
    print("From here on without the replay used for the learning")
    check("missiles that read", held["read"], held["missiles"], 0.99)
    check("the fixed bytes stand where the selectors say", held["tail where the selectors say"], held["missiles"], 0.99)
    check("trying all ways finds exactly one", held["fit once"], held["missiles"], 0.98)
    print(f"  more than one: {held['fit twice']:,}")
    check("  and it is the one of the selectors", held["selectors say the same"], held["fit once"], 0.999)
    check("missiles with a least and a most speed that start between them", held["starts between them"], held["with a least and a most speed"], 0.99)
    check("straight flights with a gain that are at the end when they stop", held["flights with a gain that are at the end at the stop"], held["flights with a gain"], 0.5)
    print(f"  control, already there 0.1 s before: {held['the same a tenth of a second before']:,}")
    print(f"missiles with a gain: {held['with a gain']:,}, with a byte that is not known: {held['with a gain that is not known']:,}")
    print(f"missiles with a target: {held['with a target']:,}, attacks with a target: {held['attacks with a target']:,} of {held['attacks']:,}")
    print("missiles of champions:", ", ".join(f"{k[1]} {v:,}" for k, v in held.items() if k[0] == "by kind"), "| without a velocity, with a stored speed", held["without a velocity, with a stored speed"])
    print(f"units in {held['touch packets']:,} packets 1021: {held['units touched']:,}")
    print(f"straight missiles of champions: {held['lines of champions that stop']:,}, stopped at the end {held['at the end']:,}, earlier at a touch {held['earlier, at a touch']:,}, earlier without one {held['earlier, without a touch']:,}, of these by Graves {held['of these, by Graves']:,}, of the others less than 0.05 s early {held['of these, less than 0.05 s early']:,}")
    check("missiles of champions without a velocity that keyframes leave at their start", held["that the keyframe puts at their start"], held["missiles of champions without a velocity in a keyframe"], 0.9)
    check("attacks in keyframes whose speed is the fitted one", held["fitted speed is the stored one"], held["attacks of champions with a stored and a fitted speed"], 0.9)
    check("the direction has length 1", held["way of length 1"], held["lines"], 0.9)
    check("the velocity points from the place to the end", held["velocity points to the end"], held["lines that move"], 0.9)
    check("the stored speed is the length of the velocity", held["speed is the velocity"], held["lines with a speed"], 0.9)
    check("flights without a touch that stop where and when they should", held["flights that reach the end on time"], held["flights"], 0.3)
    print(f"  cut short: {held['flights cut short']:,}")
    for a, b in (("stopped", "stopped by packet 503 or 562"), ("not stopped but touched", "only the last touch is known"), ("with a speed", "with a stored speed"), ("neither end nor speed", "neither end nor speed")):
        print(f"missiles of champions, {b}: {held[a]:,} of {held['fired by champions']:,}")
    check("Q, W, E and R followed by a missile within 0.6 s", held["followed by a missile"], held["Q, W, E and R"], 0.3)
    print(f"  control, in the 0.6 s before: {held['control, missile in the 0.6 s before']:,}")
    check("Q, W, E and R that name a missile which the champion then launches", held["named and then launched"], held["Q, W, E and R"], 0.05)
    print(f"  of these stopped by packet 503: {held['named, launched and stopped']:,}, with a speed measured for the spell: {held['flights with a measured speed']:,}, in {len(known)} of {len(groups)} spells")
    check("  measured speed within 3% of what a keyframe stores", held["measured speed within 3% of it"], held["speeds that a keyframe shows"], 0.6)
    print(f"Q, W, E and R with either kind of missile: {held['with either']:,} of {held['Q, W, E and R']:,}")
    often = [v for v in spells.values() if sum(v) >= 5]
    print(f"  spells cast five times or more: {len(often)}, with a missile after at least half of the casts: {sum(v[1] >= v[0] for v in often)}")
    check("launches whose missile has a size packet at that time", held["launches whose missile has a size packet then"], held["launches"], 0.99)
    print(f"launches of basic attacks by champions: {held['launches by champions of attacks']:,}")
    check("attacks in the air at a keyframe with launch, target and stop", held["attacks with launch, target and stop"], held["attacks in the air"], 0.95)
    print("Distances in map units: count, then 25%, 50%, 75% and 90% of them are at most")
    for k, v in far.items():
        v.sort()
        print(f"  {k}: {len(v):,}:", ", ".join(f"{v[int(len(v) * q)]:,.1f}" for q in (0.25, 0.5, 0.75, 0.9)))
    for k, most in (("keyframe, all", 2), ("keyframe, with a gain", 5), ("keyframe, changed by 531", 2), ("keyframe, follows", 5), ("keyframe, basic attack that follows", 10),
                    ("missile to the champion it hits", 200), ("end to the target", 10), ("place in an attack to its target", 10), ("place in 1021 to the unit", 10), ("spell without 448 to the unit it touches", 150), ("place in 531 to the place reckoned without it", 10)):
        if not far[k] or far[k][len(far[k]) // 2] > most:
            bad.append(k)
    got = [rofl.ask(args.exe, "missiles", g["path"]) for g in games]
    print("missiles of champions to compare:", ", ".join(f"{k} {n:,}" for k, n in Counter(m["kind"] for w in want for m in w).items()))
    # Those launched at the same moment can come in any order.
    order = lambda m: (m["launchedMs"], json.dumps(m))
    check("rofl.exe missiles equal to these", sum(r["timeline"] == "ok" and sorted(r["missiles"], key=order) == sorted(w, key=order) for r, w in zip(got, want)), len(same_ids), 1)
    check("  in the order of their launch", sum(r["missiles"] == sorted(r["missiles"], key=lambda m: m["launchedMs"]) for r in got[:len(same_ids)]), len(same_ids), 1)
    check("replays with other champion ids refused", sum(r["timeline"] == "unverified" and r["missiles"] is None for r in got[len(same_ids):]), len(games) - len(same_ids), 1)
    if bad:
        print("FAILED:", ", ".join(bad))
        sys.exit(1)


if __name__ == "__main__":
    main()
