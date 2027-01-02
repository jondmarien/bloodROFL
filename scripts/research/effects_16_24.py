"""Prove what caused each hit on 16.24 from replay files alone: spell, attack, item, rune or summoner spell.

A hit (packet 1268) and a cast (packet 901) hold the hash of a script name, each through a byte
table of its own. The tables are learned from one half of the replays and tested on the other.
Names come from the public Data Dragon, from a public list and from variants of both that fit
the hash. The scoreboard, the casts, levels and purchases then test the labels. Prints totals
only, never names of players. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-effects.md

    python -I scripts/research/effects_16_24.py DIR [DIR ...] --expect 10 --dragon DIR [--names vocab.json] [--exe rofl.exe] [--out labels.json]

--dragon holds championFull.json and runesReforged.json of Data Dragon 16.24.1.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import combat_16_24 as combat
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

R256 = range(256)
rotl, swap, inverse = combat.rotl, combat.swap, combat.inverse
SOURCE = inverse(bytes((swap(x ^ 0x27) + 9 & 255) ^ 0x0c for x in R256))  # The combat study.
TARGET = bytes(0xeb - x & 255 for x in R256)
AMOUNT = inverse(bytes(rotl(swap(rotl(x + 0xc8 & 255, 3)) + 0x23 & 255, 6) ^ 0xff for x in R256))
TYPE = {19: "physical", 20: "magic", 22: "true"}
KEYS = "QWER"
WINDOW = 1.5  # Seconds from a cast to a hit that timing gives to it.
ITEM, RUNE = 0x6a4229fc, 0xf86f3d33  # Two ids of 32 bits. What they are the hash of is not known.

# Script names that no public list here has. They fit the hash and carry the name of their champion.
# The letter is the key. Names with "attack" are attacks that the spell changes.
VARIANTS = {
    "Q": "AkshanQMissile AkshanQMissileReturn BrandQMissile BraumQMissile CaitlynQ2 EkkoQMis EkkoQReturn GangplankQProceed GangplankQProceedCrit GarenQAttack "
         "GnarBigQMissile GnarQMissile GnarQMissileReturn GravesQLineMis GravesQReturn JhinQMisBounce KaisaQLeftMissile1 KaisaQLeftMissile2 KaisaQLeftMissile3 "
         "KaisaQLeftMissile4 KaisaQLeftMissile5 KaisaQLeftMissile6 KaisaQRightMissile1 KaisaQRightMissile2 KaisaQRightMissile3 KaisaQRightMissile4 KaisaQRightMissile5 "
         "KaisaQRightMissile6 KarmaQMissile KarmaQMissileMantra KindredQMissile KledQMissile LeonaShieldOfDaybreakAttack LockeQMissile LuluQMissile LuluQMissileTwo "
         "LuxLightBindingMis MaokaiQMissile MelQMissile1 MelQMissile2 MelQMissile3 MelQMissile4 MelQMissile5 MelQMissile6 MelQMissile7 MelQMissile8 MelQMissile9 "
         "MelQMissile10 NamiQMissile NasusQAttack NilahQAttack NilahQAttack2 NilahQWrapper PantheonQMissile PantheonQTap PoppyQSpell RengarQAttack RengarQEmpAttack "
         "RocketGrabMissile RyzeQ SealFateMissile SeraphineQSecondaryMissile ShenQAttack SionQDamage SorakaQMissile TaliyahQMis TaliyahQMisBig UdyrQ2Activation UdyrQAttack1 "
         "UdyrQAttack2 UrgotQMissile VarusQMissile VayneTumbleAttack VayneTumbleUltAttack VeigarBalefulStrikeMis ViegoQDoubleAttack ViktorQBuff VolibearQAttack "
         "YasuoQ1 YasuoQ2 YasuoQ3Mis YoneQ3Missile YorickQAttack YunaraQAttack YunaraQAttack2 YunaraQBounceMissile YunaraQBounceCritMissile YunaraQCrit YunaraQCrit2 ZaahenQ2Attack ZaahenQAttack ZyraQPlantMissile",
    "W": "AhriWDamageMissile BlueCardAttack EkkoWPassive GoldCardAttack JaxWAttack KindredWolfBasicAttack KledWAttack1 KledWAttack2 KledWAttack3 KledWAttack4 NamiWEnemy "
         "NamiWMissileEnemy NunuWSnowballMissile PantheonWEmpoweredAttack QuinnWEnhanced RedCardAttack RenektonExecute RenektonSuperExecute ShacoBoxSpell UdyrWAttack1 "
         "UdyrWAttack2 UrgotWMissile ViegoWMis XinZhaoWMissile YunaraW2",
    "E": "AhriEMissile AkaliEMis AkshanEAttack BrandEMissile CaitlynEMissile ChogathEAttack KaisaEAttack KaisaEAttack2 KaisaEAttack3 KaisaEAttack4 KaisaEPAttack KindredE "
         "KindredEWolfMissile KledE2 LeblancEMissile LeonaZenithBladeMissile MordekaiserEMissile NunuESnowballMissile PantheonEShieldSlam PowerFistAttack RengarEEmpMis "
         "RengarEMis SeraphineEMissile SionEMissile TeemoEAttack UdyrEAttack VelkozEMissile ViktorEMissile ViktorEMissile2 ViktorEAugMissile XinZhaoEBasicAttack YorickEMissile "
         "ZyraEPlantAttack ZyraEPlantAttack2",
    "R": "AhriRMissile AkshanRMissile AnnieTibbersBasicAttack AnnieTibbersBasicAttack2 BrandRMissile BraumRMissile CaitlynRMissile GravesChargeShotShot JaxRPassive "
         "JaxRPassiveAttack JhinRShotMis JhinRShotMis4 LeblancRE LeblancREMissile LeblancRQ LeblancRW LuxRMis MaokaiRMis MaokaiRMisExtra NamiRMissile NocturneParanoia2 OrnnRWave "
         "OrnnRWave2 PantheonRMissile2 PoppyRSpell QuinnRFinale RivenWindslashMissileCenter RivenWindslashMissileLeft UdyrRAttack1 UdyrRAttack2 UrgotRRecast VarusRMissile "
         "YorickBigGhoulBasicAttack YorickRSpellPassive ZyraRSplash",
    "passive": "AkshanPassiveAttack BrandPassive BraumPassive GangplankPassive JhinPassiveAttack KaisaPAttack KaisaPassive KaynPassive LeonaSunlightPassive LockePassive LuluPassiveMissile "
               "LuxIlluminationPassive MaokaiPassiveAttack MelPassive MilioPassive MordekaiserPassive NaafiriP NocturneUmbraBladesAttack PoppyPassiveAttack QuinnPassive "
               "RengarPassiveAttack RivenPassive SeraphinePassiveAttack ShacoPassive SionPassive TaricPassive TaricPassiveAttack TaricPassiveAttack2 UrgotPassive "
               "VelkozPassive VolibearP XinZhaoP XinZhaoPassiveCritAttack YorickGhoulMeleeBasicAttack YunaraPassive",
    "attack": "AkaliBasicAttackPassive AkaliBasicAttackPassiveMelee BraumBasicAttackPassiveOverride EkkoBasicAttackP1 EkkoBasicAttackP2 EkkoBasicAttackP3 GnarBigBasicAttack GnarBigBasicAttack2 "
              "GravesBasicAttackSpread KledRiderBasicAttack KledRiderBasicAttack2 MelBasicAttackEnhanced SionBasicAttackPassive VayneUltAttack",
    "summoner": "S5_SummonerSmitePlayerGanker SummonerSmiteAvatarOffensive SummonerSmiteAvatarUtility SnowballFollowupCast",
    "item": "3077Active 3152Active 3152Missile 6631Active 6655Missile 6698Active",
}
ITEMS = {"3077Active": "Tiamat", "3152Active": "Hextech Rocketbelt", "3152Missile": "Hextech Rocketbelt", "6631Active": "Stridebreaker", "6655Missile": "Luden's Echo", "6698Active": "Profane Hydra"}
SUMMONER = {"SummonerDot": "Ignite", "S5_SummonerSmitePlayerGanker": "Smite", "SummonerSmiteAvatarOffensive": "Smite", "SummonerSmiteAvatarUtility": "Smite", "SnowballFollowupCast": "Snowball"}
# Ids without a known name. All their owners share one rune, spell or champion. See the study.
OWNERS = {0xdf892: ("rune", "Summon Aery"), 0xc2cfd53: ("rune", "Arcane Comet"), 0x3a5dc23: ("rune", "Arcane Comet"), 0x7c34f11: ("rune", "Lethal Tempo"), 0x7c34f12: ("rune", "Lethal Tempo"),
          0xbc6ec11: ("rune", "Lethal Tempo"), 0xbc6ec12: ("rune", "Lethal Tempo"), 0x3bbb755: ("summoner", "Snowball"),
          0x9c95027: ("other", "A burn of true damage, perhaps the red buff")}
# What the detail byte and the type add for the two shared ids and for hits without an id.
GROUPS = [
    {"id": None, "detail": 0x3c, "type": "magic", "key": "item", "title": "Blackfire Torch", "items": [2503]},
    {"id": None, "detail": None, "type": "magic", "key": "item", "title": "Liandry's Torment, if the champion has it", "items": [6653]},
    {"id": None, "key": "item"},
    {"id": hex(ITEM), "detail": 0x69, "type": "magic", "key": "item", "title": "Malignance or an item made of Bami's Cinder", "items": [3118, 6660]},
    {"id": hex(ITEM), "detail": 0x04, "type": "true", "key": "other", "title": "A buff of the whole team"},
    {"id": hex(ITEM), "key": "item"},
    {"id": hex(RUNE), "detail": 0x69, "type": "magic", "key": "rune", "title": "Scorch"},
    {"id": hex(RUNE), "detail": 0x3c, "type": "magic", "key": "rune", "title": "Deathfire Touch"},
    {"id": hex(RUNE), "detail": None, "type": "true", "key": "rune", "title": "Cheap Shot or Sudden Impact, whichever the champion has"},
    {"id": hex(RUNE), "key": "rune"},
]
# The list names them, but not by a key: champion passives, and spells under another name.
LISTED = {"RenektonDice": "E", "YasuoQE1": "Q", "KaynAssW": "W", "NunuBloodBoilAttack1": "passive", "ViegoQPassive": "Q", "SylasE2": "E", "EkkoEAttack": "E", "VarusWBasicAttack": "W", "VarusWBasicAttack2": "W", "AkaliP": "passive", "KSanteP": "passive"}


def elf(name):
    """The ELF hash of the lower-case name, 28 bits."""
    h = 0
    for c in name.lower().encode():
        h = (h << 4) + c
        top = h & 0xf0000000
        h = (h ^ top >> 24) & 0xfffffff
    return h


def damage_table(a=0x04, b=0x74, n=2, c=0x8e):
    return bytes(rotl((x ^ a) + b & 255, n) ^ c for x in R256)


def spell_table(a=0x8f, b=0xfd, c=0x04):
    return bytes(rotl(rotl(rotl(swap(x + a & 255), 2) + b & 255, 5) + c & 255, 2) for x in R256)


def number(raw, table):
    """A varint through a table from hidden to plain bytes: value and the bytes behind it."""
    value = 0
    for i, h in enumerate(raw):
        x = table[h]
        value |= (x & 127) << 7 * i
        if x < 128:
            return value, raw[i + 1:]
    raise ValueError("open varint")


def parse(raw, table):
    """Effect id or None, four extra bytes, state byte, detail byte. Selectors of 3 bits in the 4 flag bytes say what is stored."""
    flags = int.from_bytes(raw[:4], "little")
    body = raw[:-4] if combat.stored(raw) else raw
    _, body = number(body[4:], SOURCE)
    _, body = number(body, TARGET)
    effect = None
    if flags >> 19 & 5:
        effect, body = number(body, table)
    extra = b""
    if flags >> 16 & 5 != 5:
        extra, body = body[:4], body[4:]
    detail = None
    if flags >> 10 & 7 not in (3, 5):
        body, detail = body[:-1], body[-1]
    return effect, extra, body, detail


def load(path):
    data = rofl.read(path)
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    live = defaultdict(list)
    for rec in rofl.records(data, start, end):
        if rec.tag == 1:
            body = rofl.inflate(rec)
            for b in rofl.blocks(body):
                if b.packet in (combat.DEATH, combat.CAST, combat.HIT):
                    live[b.packet].append((b.time, b.param, body[b.start:b.start + b.length]))
    dead = {p for _, p, _ in live[combat.DEATH]}
    base = next(b for b in combat.KILLERS if all(0 <= p - b < 10 for p in dead))
    players = json.loads(meta["statsJson"])
    table = inverse(damage_table())
    hits, hidden, rest = [], [], Counter()
    for t, p, raw in live[combat.HIT]:
        source = 0x40000000 + number(raw[4:], SOURCE)[0] - base
        effect, extra, state, detail = parse(raw, table)
        rest[len(state)] += 1
        if 0 <= source < 10:
            if effect is not None:
                hidden.append((t, source, number(raw[4:], SOURCE)[1]))
            if 0 <= p - base < 10:
                hits.append((t, source, p - base, effect, detail, TYPE[raw[0] >> 3], combat.amount(AMOUNT, raw), state[0] if state else None))
    casts = []
    for t, p, raw in live[combat.CAST]:
        if 0 <= p - base < 10 and raw[0] == 0xe4:
            code, stored = combat.cast_key(raw)
            slot = int(combat.number((code, stored))) if code == combat.STORED else {4: 0, 14: 1, 12: 2}[code]
            at = combat.ANCHOR.search(raw, 28).end() + 16 + (stored is not None)
            casts.append((t, p - base, slot, raw[at:at + 4]))
    # The id behind the target, still hidden, for the learning.
    hidden = [(t, s, number(b, TARGET)[1][:4]) for t, s, b in hidden]
    keep = [{k: v for k, v in p.items() if k in ("SKIN", "TEAM") or k.startswith(("PERK", "SUMMONER_SPELL_"))} for p in players]
    return dict(path=path, players=keep, hits=hits, hidden=hidden, casts=casts, rest=rest)


# --- the two tables --------------------------------------------------------------


def pairs(labels):
    """Hidden and plain byte with the number of names that say so, most first. Each name counts once."""
    says = defaultdict(set)
    for raw, name in labels:
        plain = combat.varint(elf(name))
        if len(plain) == 4:
            for pair in zip(raw, plain):
                says[pair].add(name)
    return Counter({pair: len(names) for pair, names in says.items()}).most_common()


def solve(vote, settings):
    """The table that explains most votes. One of the two commonest pairs must be right."""
    best = 0, None
    for (h0, p0), _ in vote[:2]:
        more = [pair for pair, _ in vote[:13] if pair != (h0, p0)]
        for inner, last in settings():
            undo = last(inner[p0], h0)
            if sum(undo(inner[p]) == h for h, p in more) >= 6:
                table = bytes(undo(inner[x]) for x in R256)
                best = max(best, (sum(n for (h, p), n in vote if table[p] == h), table))
    return best[1]


def damage_settings():
    for n in range(8):
        turn = [rotl(x, n) for x in R256]
        for a in R256:
            flat = [x ^ a for x in R256]
            for b in R256:
                yield _Lazy(turn, flat, b), lambda u, h: (lambda v, c=u ^ h: v ^ c)


def spell_settings():
    for a in R256:
        flat = [rotl(swap(x + a & 255), 2) for x in R256]
        for b in R256:
            yield _Lazy(FIVE, flat, b), lambda u, h: (lambda v, c=rotl(h, 6) - u: rotl(v + c & 255, 2))


class _Lazy:
    """turn[flat[x] + b], worked out only for the bytes asked for."""
    def __init__(self, turn, flat, b):
        self.turn, self.flat, self.b = turn, flat, b

    def __getitem__(self, x):
        return self.turn[self.flat[x] + self.b & 255]


FIVE = [rotl(x, 5) for x in R256]


def spell_labels(games, spells):
    """The commonest hidden spell of each champion and key, with its public name."""
    seen = defaultdict(Counter)
    for g in games:
        for _, s, slot, raw in g["casts"]:
            if slot < 4:
                seen[g["players"][s]["SKIN"].lower(), slot][raw] += 1
    return [(c.most_common(1)[0][0], spells[who][slot]) for (who, slot), c in seen.items() if who in spells]


def after_cast(times, t, window=WINDOW):
    i = bisect_right(times, t + 0.05)
    return i > 0 and t - times[i - 1] < window


def by_timing(rows, least=8):
    """Key for each (champion, id) whose hits nearly all follow a cast of one key. rows: champion, id, [follows Q, W, E, R]."""
    count = defaultdict(lambda: [0] * 5)
    for who, effect, follows in rows:
        count[who, effect][4] += 1
        for k in range(4):
            count[who, effect][k] += follows[k]
    out = {}
    for key, (*by, n) in count.items():
        first, second = sorted(range(4), key=lambda k: -by[k])[:2]
        if n >= least and by[first] > 0.85 * n and by[second] < 0.6 * n:
            out[key] = first
    return out


def key_times(g):
    times = defaultdict(list)
    for t, s, slot, _ in g["casts"]:
        times[s, slot].append(t)
    return times


def damage_labels(games, spells):
    def rows():
        for g in games:
            times = key_times(g)
            for t, s, raw in g["hidden"]:
                yield g["players"][s]["SKIN"].lower(), raw, [after_cast(times[s, k], t) for k in range(4)]
    return [(raw, spells[who][k]) for (who, raw), k in by_timing(rows()).items() if who in spells]


# --- names -----------------------------------------------------------------------


def label_book(champions, listed):
    """id -> name, champion, key, grade. Exact names win over variants, variants over patterns."""
    book, clash, alone = {}, [], {}

    def add(name, champion, key, grade, title=None):
        h = elf(name)
        if h in book:
            if book[h]["name"].lower() != name.lower() and book[h]["grade"] == grade != "pattern":
                clash.append((book[h]["name"], name))
            return
        book[h] = {"name": name, "champion": champion, "key": key, "grade": grade, "attack": "attack" in name.lower()} | ({"title": title} if title else {})

    def whose(name):
        return max((c for c in champions if name.lower().startswith(c.lower())), key=len, default=None) or next(
            (c for c, v in champions.items() if any(name.lower().startswith(s["id"].lower()) for s in v["spells"])), None)

    for c, v in champions.items():
        for k, s in zip(KEYS, v["spells"]):
            add(s["id"], c, k, "exact", s["name"])
    for name, title in SUMMONER.items():
        if name == "SummonerDot":
            add(name, None, "summoner", "exact", title)
    lower = {c.lower(): c for c in champions}
    for name, who, slots in listed:
        c = whose(name) or lower.get(who)
        if not c:
            continue
        low = name.lower()
        begins = [(len(s["id"]), k) for k, s in zip(KEYS, champions[c]["spells"]) if low.startswith(s["id"].lower())]
        letter = re.match(re.escape(c) + "(?:Big|Spider)?([QWER])(?![a-z])", name)
        if name in LISTED:
            key = LISTED[name]
        elif re.search("basicattack|critattack", low):
            key = "attack"
        elif begins:
            key = max(begins)[1]
        elif letter:
            key = letter[1]
        elif "passive" in low or low == c.lower() + "p":
            key = "passive"
        elif c.lower() == who and min(slots) < 4:  # Sylas, Viego and others cast spells they took, where the slot says nothing.
            key = KEYS[min(slots)]
        else:
            continue
        add(name, c, key, "exact")
    for key, names in VARIANTS.items():
        for name in names.split():
            title = ITEMS.get(name) or SUMMONER.get(name)
            add(name, None if title else whose(name), key, "variant", title)
    for c in champions:
        for kind, most in (("BasicAttack", 6), ("CritAttack", 4)):
            for i in range(1, most + 1):
                add(c + kind + (str(i) if i > 1 else ""), c, "attack", "variant")
    for h, (key, title) in OWNERS.items():
        book[h] = {"name": None, "champion": None, "key": key, "grade": "owner", "attack": False, "title": title}
    for c, v in champions.items():  # Endings that are common above, for champions that these replays lack.
        for stem, key in [(s["id"], k) for k, s in zip(KEYS, v["spells"])] + [(c + k, k) for k in KEYS] + [(c + "Passive", "passive")]:
            for ending in ("", "Missile", "Missile2", "MissileReturn", "Mis", "Return", "Attack", "Attack2", "Damage", "2"):
                add(stem + ending, c, key, "pattern")
                alone.setdefault(elf(stem + ending), key)
    return book, clash, alone


def group(effect, detail, kind):
    """The first row of GROUPS that fits."""
    want = effect if effect is None else hex(effect)
    return next(r for r in GROUPS if r["id"] == want and r.get("detail", detail) == detail and r.get("type", kind) == kind)


def label(book, effect, detail, kind):
    """(key, grade) of a hit."""
    if effect in (None, ITEM, RUNE):
        return group(effect, detail, kind)["key"], "group"
    row = book.get(effect)
    return (row["key"], row["grade"]) if row else (None, None)


# --- all of it -------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--dragon", type=Path, required=True)
    parser.add_argument("--names", type=Path)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    bad = []

    def check(name, got, want, least=1):
        print(f"{name}: {got:,} of {want:,}" + (f", {got / max(1, want):.1%}" if least < 1 else ""))
        if not want or got < least * want:
            bad.append(name)

    champions = json.loads((args.dragon / "championFull.json").read_text("utf-8"))["data"]
    runes = {r["id"]: r["name"] for t in json.loads((args.dragon / "runesReforged.json").read_text("utf-8")) for s in t["slots"] for r in s["runes"]}
    spells = {c.lower(): [s["id"] for s in v["spells"]] for c, v in champions.items()}
    listed = defaultdict(set)
    for r in json.loads(args.names.read_text("utf-8")) if args.names else ():
        if r["name"]:
            listed[r["name"], r["champion"]].add(r["slot"])
            if elf(r["name"]) != int(r["hash"]):
                bad.append("hash of the public list")
    if args.names:
        print("names in the public list, all with our hash:", len({n for n, _ in listed}))

    with ProcessPoolExecutor(5) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
    print("16.24 replays:", len(games))
    if len(games) != args.expect:
        sys.exit(1)

    rest = sum((g["rest"] for g in games), Counter())
    check("hits that read to their end, with one state byte or none", rest[0] + rest[1], rest.total())
    print("  of these without a state byte:", rest[0])

    half = len(games) // 2
    for learn, test in ((games[:half], games[half:]), (games[half:], games[:half])):
        for what, labels, settings, known in (("spell", spell_labels, spell_settings, spell_table()), ("damage", damage_labels, damage_settings, damage_table())):
            vote = pairs(labels(learn, spells))
            table = solve(vote, settings)
            print(f"{what} table from one half, {len(vote)} pairs of bytes:")
            check("  bytes as in the formula", sum(a == b for a, b in zip(table or b"", known)), 256)
            if what == "spell":
                rows = spell_labels(test, spells)
                back = inverse(known)
                check("  champions and keys of the other half with exactly the public name", sum(number(raw, back)[0] == elf(n) for raw, n in rows), len(rows), 0.9)
    whole = defaultdict(Counter)
    for g in games:
        for t, s, v, effect, detail, kind, value, _ in g["hits"]:
            if s != v:
                whole[g["players"][s]["SKIN"].lower()][effect] += 1
    names = {who: {elf(n) for n in spells[who]} for who in whole if who in spells}
    own = sum(len(names[w] & set(whole[w])) for w in names)
    others = [len(names[x] & set(whole[w])) for w in names for x in names if x != w]
    print(f"effects that are exactly a spell of their champion: {own}. With the spells of another champion: {sum(others) / (len(names) - 1):.1f}")

    book, clash, alone = label_book(champions, [(n, c, s) for (n, c), s in listed.items()])
    print("labels:", dict(Counter(r["grade"] for r in book.values())), "| names of one grade that share an id:", len(clash))

    seen = {e for w in whole.values() for e in w if e in book and book[e]["grade"] == "variant" and book[e]["key"] in tuple(KEYS)}
    print(f"variants for a key that the common endings alone also find: {len(seen & set(alone))} of {len(seen)}, the same key: {sum(alone[e] == book[e]['key'] for e in seen & set(alone))}")

    # Timing alone, for ids that have no name.
    def rows():
        for g in games:
            times = key_times(g)
            for t, s, v, effect, *_ in g["hits"]:
                if s != v:
                    yield g["players"][s]["SKIN"], effect, [after_cast(times[s, k], t) for k in range(4)]
    timing = by_timing(rows(), 5)
    known = {k: v for k, v in timing.items() if k[1] in book and book[k[1]]["key"] in tuple(KEYS) and book[k[1]]["champion"] == k[0]}
    check("ids with a name that timing alone would give the same key", sum(book[e]["key"] == KEYS[k] for (_, e), k in known.items()), len(known), 0.8)
    timing = {k: v for k, v in timing.items() if k[1] not in book and k[1] not in (None, ITEM, RUNE) and sum(k[1] in w for w in whole.values()) == 1}

    hits, amount, keys = Counter(), Counter(), defaultdict(float)
    open_ids = Counter()
    for g in games:
        for t, s, v, effect, detail, kind, value, _ in g["hits"]:
            if s == v:
                continue
            key, grade = label(book, effect, detail, kind)
            if grade is None and (g["players"][s]["SKIN"], effect) in timing:
                key, grade = KEYS[timing[g["players"][s]["SKIN"], effect]], "timing"
            hits[grade or "unknown"] += 1
            amount[grade or "unknown"] += value
            keys[key] += value
            if grade is None:
                open_ids[g["players"][s]["SKIN"], effect] += value
    print("hits by champions on other champions:", f"{hits.total():,}", "| damage:", f"{amount.total():,.0f}")
    for grade in ("exact", "variant", "pattern", "group", "owner", "timing", "unknown"):
        print(f"  {grade:8} {hits[grade]:7,} hits {hits[grade] / hits.total():6.1%} | damage {amount[grade] / amount.total():6.1%}")
    print("  damage by label:", {k or "unknown": f"{v / amount.total():.1%}" for k, v in sorted(keys.items(), key=lambda x: -x[1])})
    print("  largest without a label:", [(c, hex(e), round(v)) for (c, e), v in open_ids.most_common(8)])

    # --- independent checks ---
    for grade in ("exact", "variant"):
        last, chance, n, first = 0, 0, 0, Counter()
        for g in games:
            times = key_times(g)
            for t, s, v, effect, *_ in g["hits"]:
                row = book.get(effect)
                if s == v or not row or row["grade"] != grade or row["key"] not in tuple(KEYS) or row["champion"] != g["players"][s]["SKIN"]:
                    continue
                k = KEYS.index(row["key"])
                first["never cast"] += not times[s, k]
                if times[s, k]:  # The E of Teemo and a few others are passive and have no cast.
                    first["all"] += 1
                    first["after the first cast"] += times[s, k][0] <= t + 0.05
                recent = {j: after_cast(times[s, j], t) for j in range(4)}
                if sum(recent.values()) == 1:
                    n += 1
                    last += recent[k]
                    chance += recent[(k + 1) % 4] + recent[(k + 2) % 4] + recent[(k + 3) % 4]
        check(f"{grade}: hits of a key after its first cast", first["after the first cast"], first["all"], 0.99)
        check(f"{grade}: hits just after casts of one key only, and it is the key of the name", last, n, 0.6)
        print(f"  each other key: {chance / 3 / n:.1%} | hits of keys that the player never cast: {first['never cast']}")

    state = Counter()
    for g in games:
        for h in g["hits"]:
            name = (book.get(h[3]) or {}).get("name") or ""
            if h[0] and h[7] and re.search("BasicAttack|CritAttack|QCrit|CritMissile|ProceedCrit", name):
                state["Crit" in name, h[7]] += 1
    for crit in (True, False):
        check(f"attacks {'with' if crit else 'without'} Crit in the name whose state byte is {'9e' if crit else 'not 9e'}", sum(n for (c, b), n in state.items() if c == crit and (b == 0x9e) == crit), sum(n for (c, _), n in state.items() if c == crit), 0.9)

    ignite = elf("SummonerDot")
    count = Counter()
    for g in games:
        back = inverse(spell_table())
        lit = defaultdict(list)
        for t, s, slot, raw in g["casts"]:
            if slot in (4, 5) and number(raw, back)[0] == ignite:
                lit[s].append(t)
        for t, s, v, effect, *_ in g["hits"]:
            spell = {int(g["players"][s][f"SUMMONER_SPELL_{i}"]) for i in (1, 2)}
            title = (book.get(effect) or {}).get("title") if (book.get(effect) or {}).get("key") == "summoner" else None
            if title:
                count[title] += 1
                count[title, "owner"] += {"Ignite": 14, "Smite": 11, "Snowball": 32}[title] in spell
            if effect == ignite:
                count["lit"] += after_cast(lit[s], t, 6)
    for title in ("Ignite", "Smite", "Snowball"):
        check(f"{title}: hits by players who own it", count[title, "owner"], count[title])
    check("Ignite: hits within 6 s after its cast", count["lit"], count["Ignite"], 0.99)

    # Runes: the scoreboard holds the damage of each.
    for rune, detail, kinds in (("Scorch", 0x69, ("magic",)), ("Deathfire Touch", 0x3c, ("magic",)), ("Grasp of the Undying", None, ("magic",)), ("Cheap Shot", None, ("true",)), ("Sudden Impact", None, ("true",))):
        good = n = 0
        for g in games:
            for s, p in enumerate(g["players"]):
                for i in range(6):
                    if runes.get(int(p[f"PERK{i}"])) == rune and (want := int(p[f"PERK{i}_VAR1"])) > 30:
                        got = sum(h[6] for h in g["hits"] if h[1] == s and h[3] == RUNE and h[4] == detail and h[5] in kinds and p["TEAM"] != g["players"][h[2]]["TEAM"])
                        n += 1
                        good += abs(got - want) <= max(2, 0.004 * want)
        print(f"rune damage as on the scoreboard, {rune}: {good} of {n}")

    if args.exe:
        def ask(g):
            run = subprocess.run([args.exe, "economy", str(g["path"])], capture_output=True)
            if run.returncode:
                raise SystemExit("rofl.exe economy failed")  # Without the path, which holds the match id.
            return json.loads(run.stdout)["players"]
        with ThreadPoolExecutor(3) as pool:
            people = list(pool.map(ask, games))
        ult, n, bought, owners = 0, 0, Counter(), defaultdict(set)
        for i, (g, ps) in enumerate(zip(games, people)):
            six = {p["slot"]: next((x["timeMs"] / 1000 for x in p["levels"] if x["level"] == 6), 1e9) for p in ps}
            got = defaultdict(lambda: 1e9)
            for p in ps:
                for e in p["items"] or ():
                    if e.get("item"):
                        got[p["slot"], e["item"] % 10000] = min(got[p["slot"], e["item"] % 10000], e["timeMs"] / 1000)
            for t, s, v, effect, detail, kind, *_ in g["hits"]:
                row = book.get(effect)
                if s != v and row and row["key"] == "R" and row["grade"] in ("exact", "variant") and row["champion"] == g["players"][s]["SKIN"] and row["champion"] not in ("Udyr", "Karma"):
                    n += 1
                    ult += t >= six[s] - 0.1
                if row and row["key"] == "item":
                    name, test = row["name"], [int(row["name"][:4])]
                elif effect in (None, ITEM) and "items" in (r := group(effect, detail, kind)):
                    name, test = r["title"], r["items"]
                else:
                    continue
                bought[name, "all"] += 1
                bought[name, "after"] += any(got[s, x] <= t + 0.1 for x in test)
                owners[name].add((i, s))
                bought[name, "chance"] += sum(any(got[o, x] <= t + 0.1 for x in test) for o in range(10)) / 10
        check("R: hits after level 6, without Udyr and Karma, who have it earlier", ult, n, 0.99)
        for name in owners:
            print(f"  item {name}: {bought[name, 'after']} of {bought[name, 'all']} hits after the purchase, {len(owners[name])} players, any player at that time {bought[name, 'chance'] / bought[name, 'all']:.0%}")

    if args.out:
        out = {"build": "16.24", "hash": "ELF, 28 bits, of the lower-case name", "damageTable": damage_table().hex(), "spellTable": spell_table().hex(),
               "groups": GROUPS,
               "effects": {hex(h): r for h, r in sorted(book.items())},
               "timing": [{"champion": c, "id": hex(e), "key": KEYS[k]} for (c, e), k in sorted(timing.items())]}
        args.out.write_text(json.dumps(out, ensure_ascii=False).replace("}, ", "},\n"), "utf-8")
    if bad:
        print("FAILED:", ", ".join(bad))
        sys.exit(1)


if __name__ == "__main__":
    main()
