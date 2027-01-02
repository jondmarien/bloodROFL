"""Prove the 16.24 buffs from replay files alone: who has which buff, from when until when.

Five packets carry them: one adds, one removes, two give a new end and one counts
stacks. Six short byte tables were found in a wider search outside this script and stand
below as formulas. The other two have no short formula. They are learned here from one
half of the replays and tested on the other, and then the other way round. So are the
buffs of dragons and grubs. The strongest test is that of the keyframes, which state
every running buff again. With --exe the buffs of
champions are compared with rofl.exe buffs. Prints totals only, never player names. Needs
Python 3.14+, no packages. Findings: docs/research/16.24-buffs.md

    python -I scripts/research/buffs_16_24.py DIR [DIR ...] --expect 10 [--names DIR] [--labels FILE] [--exe rofl.exe]
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
from math import floor
from pathlib import Path
import re
import struct
import sys

# Outside the repository, set RESEARCH to its scripts/research folder through --research.
HERE = Path(__file__).parent
if "--research" in sys.argv:
    HERE = Path(sys.argv[sys.argv.index("--research") + 1])
sys.path.insert(0, str(HERE))
import combat_16_24 as combat
import objectives_16_24 as taken
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

ADD, REMOVE, PROLONG, RESTART, COUNT = 311, 1127, 587, 601, 1259
DEATH, CAST, USE = 197, 901, 937
BASES = 0x40000151, 0x4000003d
FOREVER = 25000.0  # seconds, what the game gives a buff without an end
NEAR = 0.05  # seconds


# --- the tables that are short sums ---------------------------------------------

def rotl(v, n):
    return (v << n | v >> 8 - n) & 255


def swap(v):
    return (v & 0x55) << 1 | v >> 1 & 0x55


def turned(hide):
    """The table from hidden to plain of a formula from plain to hidden."""
    table = bytearray(256)
    for x in range(256):
        table[hide(x) & 255] = x
    return bytes(table)


NAME = turned(lambda x: swap(rotl(swap(rotl(x + 0x55 & 255, 3)) ^ 0x16, 6)) + 0x1f)         # packet 311
CASTER = turned(lambda x: swap(rotl(x + 0xef & 255, 6) + 0x63 & 255) ^ 0x78)                # packet 311
ELAPSED = turned(lambda x: swap(rotl(x ^ 0xda, 4)) + 0x4a)                                  # packet 311, keyframes
GONE = turned(lambda x: rotl(x + 0x17 & 255, 5) ^ 0xff)                                     # name in packet 1127
SHARED = turned(lambda x: swap(rotl(rotl(x ^ 0x85, 4) + 0x38 & 255, 4)) ^ 0xb8)             # duration in 587, name in 1259
SMALL = bytes(0xe8 - rotl(h, 3) & 255 for h in range(256))                                  # type in 311, stacks in 1259


# --- names ------------------------------------------------------------------------

def elf(name):
    """The ELF hash of the lower-case name, 28 bits."""
    h = 0
    for c in name.lower().encode():
        h = (h << 4) + c
        h = (h ^ (h & 0xf0000000) >> 24) & 0x0fffffff
    return h


def varint(v):
    out = []
    while v > 127:
        out.append(v & 127 | 128)
        v >>= 7
    return bytes(out + [v])


# --- the five packets -------------------------------------------------------------

STORED = 0, 2, 6, 7  # of the selector of the slot, in all five packets
FIXED = {2: 2.0, 6: 1.0}  # seconds, of the selector of the duration in packet 311
AGAIN = {3: 1.0, 5: 2.0}  # the same in packets 587 and 601


class Bad(Exception):
    pass


def number(raw, i, table):
    v = 0
    for k in range(5):
        if i >= len(raw):
            raise Bad
        b = table[raw[i]]
        v, i = v | (b & 127) << 7 * k, i + 1
        if b < 128:
            return v, i
    raise Bad


def place(selector, raw, i):
    """The slot. It stays hidden: a byte, or one of three fixed slots as a negative number."""
    if selector in STORED:
        return raw[i], i + 1
    return -selector, i


def added(raw):
    """(slot, name, type, caster, hidden elapsed, seconds or the hidden duration, hidden stacks or the selector)."""
    flags = int.from_bytes(raw[:6], "little")
    pick, i = lambda bit: flags >> bit & 7, 6
    elapsed = None
    if pick(35):
        elapsed, i = raw[i:i + 4], i + 4
    if pick(27) in (0, 1, 4, 5):
        kind, i = SMALL[raw[i]], i + 1
    else:
        kind = {2: 0, 6: 2, 3: -3}[pick(27)]
    i += pick(9) in (1, 2, 3, 7)  # one byte, always the same. Not understood
    i += pick(12) == 0  # the same again
    package = (0,) if pick(38) == 5 else (4, 5)  # a second hash, of 32 bits and the same for many buffs. Not read
    sizes = (1, 2, 3, 4, 5) if pick(20) in (0, 2, 4, 7) else (0,)
    for n in sizes:
        try:
            j = i + n
            lasts = pick(17)
            if lasts in FIXED:
                lasts = FIXED[lasts]
            else:
                lasts, j = raw[j:j + 4], j + 4
            slot, j = place(pick(6), raw, j)
            caster, j = number(raw, j, CASTER)
            name, j = number(raw, j, NAME)
            # The stacks come twice, the second time behind the name. Only bit 23 tells if they do so without the first.
            if any(len(raw) - j - again in package for again in ((n,) if n else (0, 1, 2) if pick(23) & 1 else (0,))):
                return slot, name, kind, caster, elapsed, lasts, raw[i:i + n] if n else pick(20)
        except (Bad, IndexError):
            pass
    raise Bad


def removed(raw):
    i = 2 if raw[0] & 7 == 7 else 6  # a time may come first. Not read
    name, i = number(raw, i, GONE)
    slot, i = place(raw[0] >> 3 & 7, raw, i)
    if i != len(raw):
        raise Bad
    return slot, name


def prolonged(raw):
    """(slot, seconds). The time since the start, if it is there, and the caster are not read."""
    flags, i, end = int.from_bytes(raw[:2], "little"), 2, len(raw)
    lasts, slot = flags >> 12 & 7, -(flags >> 3 & 7)
    i += flags >> 6 & 7 in (0, 1, 4, 5)  # one more byte. Not understood
    if lasts in (0, 2, 4, 6):
        lasts, i = struct.unpack(">f", raw[i:i + 4].translate(SHARED))[0], i + 4
    else:
        lasts = AGAIN[lasts]
    if -slot in STORED:
        slot, end = raw[-1], end - 1
    if flags >> 9 & 7:
        end -= 4
    if not 1 <= end - i <= 4 or not 0 <= lasts < 1e6:
        raise Bad
    return slot, lasts


def restarted(raw):
    """(slot, seconds). The caster in front has a table of its own and is not read."""
    flags, end = int.from_bytes(raw[:2], "little"), len(raw)
    lasts, slot = flags & 7, -(flags >> 3 & 7)
    if lasts in AGAIN:
        lasts = AGAIN[lasts]
    else:
        lasts, end = struct.unpack(">f", raw[end - 4:end].translate(SHARED))[0], end - 4
    if -slot in STORED:
        slot, end = raw[end - 1], end - 1
    if not 1 <= end - 2 <= 4:
        raise Bad
    return slot, lasts


def counted(raw):
    flags, i = int.from_bytes(raw[:2], "little"), 2
    stacks = {2: 1, 6: 2, 3: 0}.get(flags >> 7 & 7)
    if stacks is None:
        stacks, i = number(raw, i, SMALL)
    slot, i = place(flags >> 4 & 7, raw, i)
    name, i = number(raw, i, SHARED)
    if i != len(raw):
        raise Bad
    return slot, name, stacks


READ = {ADD: added, REMOVE: removed, PROLONG: prolonged, RESTART: restarted, COUNT: counted}


def load(path):
    data = rofl.read(path)
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    players = json.loads(meta["statsJson"])
    game = dict(path=path, events=[], frames=[], dead=[], casts=[], uses=[], epic=[], read=Counter(), lost=Counter(),
                skins=[p.get("SKIN", "") for p in players],
                items=[{int(p.get(f"ITEM{k}") or 0) for k in range(7)} for p in players],
                runes=[{int(p.get(f"PERK{k}") or 0) for k in range(6)} for p in players])
    died = defaultdict(set)
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body, frame = rofl.inflate(rec), defaultdict(list)
        for b in rofl.blocks(body):
            if b.packet in READ if rec.tag == 1 else b.packet == ADD:
                raw = body[b.start:b.start + b.length]
                what = b.packet if rec.tag == 1 else "keyframe"
                try:
                    found = READ[b.packet](raw)
                except (Bad, LookupError, struct.error):
                    game["lost"][what] += 1
                    continue
                game["read"][what] += 1
                if rec.tag == 1:
                    game["events"].append((b.time, b.packet, b.param, found))
                else:
                    frame[b.time].append((b.param, found))
            elif rec.tag == 1:
                raw = body[b.start:b.start + b.length] if b.packet in (CAST, USE, taken.DIES, taken.EPIC) else b""
                if b.packet == DEATH:
                    game["dead"].append((b.time, b.param))
                elif b.packet == CAST and raw[0] == 0xe4 and (key := combat.cast_key(raw)):
                    slot = {4: 0, 14: 1, 12: 2}.get(key[0]) if key[0] != combat.STORED else int(combat.number(key))
                    game["casts"].append((b.time, b.param, slot))
                elif b.packet == USE and raw[-1] == 0xd0:
                    game["uses"].append((b.time, b.param))
                elif b.packet == taken.DIES:
                    died[taken.ms(b.time)].add(taken.killer(raw) if raw else None)
                elif b.packet == taken.EPIC and b.length > 60:
                    game["epic"].append((b.time, taken.MONSTERS.get(raw[20:25].hex())))
        game["frames"] += frame.items()
    if not game["dead"]:
        return None
    game["base"] = next(b for b in BASES if all(0 <= p - b < 10 for _, p in game["dead"]))
    game["epic"] = [(t, n, teams.pop()) for t, n in game["epic"] if len(teams := {s > 4 for s in died[taken.ms(t)] if s is not None}) == 1]
    game["died"] = {t: s - {None} for t, s in died.items() if s - {None}}
    game["events"] = merge(game)
    return game


def merge(game):
    """The events in file order with each keyframe after all that came up to its time."""
    out, frames = [], sorted(game.pop("frames"))
    for e in game["events"]:
        while frames and frames[0][0] < e[0]:
            out.append((frames[0][0], "keyframe", None, frames.pop(0)[1]))
        out.append(e)
    return out + [(t, "keyframe", None, f) for t, f in frames]


NUMBERS = {elf(str(i)): i for i in range(1000, 10000)}  # items are buffs too, and have their number as the name


# --- what the packets add up to ---------------------------------------------------

class Buff:
    __slots__ = "name", "kind", "caster", "start", "until", "stacks", "how", "seed"

    def __init__(self, t, name, kind, caster, lasts):
        self.name, self.kind, self.caster, self.start, self.stacks, self.how, self.seed = name, kind, caster, t, 0, "as added", False
        self.until = lasts if lasts is None or isinstance(lasts, bytes) else t + lasts


def votes(game, forever):
    """For each table that is learned, how often a hidden byte stood where a plain one is expected."""
    out, now = defaultdict(Counter), {}
    for t, packet, unit, e in game["events"]:
        if packet == ADD:
            now[unit, e[0]] = Buff(t, e[1], e[2], e[3], e[5])
        elif packet == REMOVE:
            now.pop((unit, e[0]), None)
        elif packet == "keyframe":
            for unit, (slot, name, _, _, elapsed, lasts, stacks) in e:
                b = now.get((unit, slot))
                if not b or b.name != name or elapsed is None:
                    continue
                run = struct.unpack("<f", elapsed.translate(ELAPSED))[0]
                if b.until == forever and isinstance(lasts, bytes) and 0 < run < FOREVER:
                    out["duration"].update(zip(lasts[:3], struct.pack(">f", FOREVER - run)))
                if isinstance(stacks, bytes) and len(stacks) == len(varint(b.stacks)):
                    out["stacks"].update(zip(stacks, varint(b.stacks)))
        elif packet == COUNT and (b := now.get((unit, e[0]))):
            b.stacks = e[2]
    return out


def learn(all_votes):
    """The plain byte that stood most often for each hidden one."""
    tables = {}
    for field in ("duration", "stacks"):
        seen = defaultdict(Counter)
        for v in all_votes:
            for (hidden, plain), n in v[field].items():
                seen[hidden][plain] += n
        tables[field] = {h: c.most_common(1)[0][0] for h, c in seen.items()}
    return tables


def seconds(raw, table):
    """A hidden float, or None if a byte of it was never seen."""
    plain = [table.get(b) for b in raw]
    return None if None in plain else struct.unpack(">f", bytes(plain))[0]


def play(game, tables):
    """Follow every buff by the first keyframe and the events. Yields what ended, and counts what fits."""
    now, count, done, first = {}, Counter(), [], True
    last = next((t for t, packet, _, _ in reversed(game["events"]) if packet == "keyframe"), None)
    champion = lambda unit: 0 <= unit - game["base"] < 10

    def close(unit, b, t):
        if champion(unit):
            done.append((unit - game["base"], b, t))

    for t, packet, unit, e in game["events"]:
        if packet == ADD:
            count["added to a free slot" if (unit, e[0]) not in now else "added to a taken slot"] += 1
            if (unit, e[0]) in now:
                close(unit, now[unit, e[0]], t)
            lasts = seconds(e[5], tables["duration"]) if isinstance(e[5], bytes) else e[5]
            now[unit, e[0]] = Buff(t, e[1], e[2], e[3], lasts)
        elif packet == REMOVE:
            b = now.pop((unit, e[0]), None)
            count["removed", "nothing there" if not b else "same name" if b.name == e[1] else "other name"] += 1
            if b:
                close(unit, b, t)
        elif packet in (PROLONG, RESTART):
            b, how = now.get((unit, e[0])), f"new end from {packet}"
            count[how, "a buff" if b else "nothing there"] += 1
            if b:
                b.until, b.how = t + e[1], how
        elif packet == COUNT:
            b = now.get((unit, e[0]))
            count["counted", "nothing there" if not b else "same name" if b.name == e[1] else "other name"] += 1
            if b:
                b.stacks = e[2]
        else:
            stated = {(u, r[0]): r for u, r in e}
            if first:  # no event adds what runs from the start. Hidden buffs, of type -3, stay out
                first = False
                for k, r in stated.items():
                    if r[2] >= 0 and k not in now:
                        run = struct.unpack("<f", r[4].translate(ELAPSED))[0] if r[4] else 0
                        now[k] = Buff(t, r[1], r[2], r[3], seconds(r[5], tables["duration"]) if isinstance(r[5], bytes) else r[5])
                        now[k].start, now[k].how, now[k].seed = t - run, "from the first keyframe", True
                        count["from the first keyframe", "champions" if champion(k[0]) else "other units"] += 1
            if t == last:
                for s in range(10):
                    held = {NUMBERS[r[1]] for (u, _), r in stated.items() if u - game["base"] == s and r[2] < 0 and r[1] in NUMBERS}
                    count["hidden buffs named by a number, in the last keyframe", "an item that the scoreboard has too"] += len(held & game["items"][s])
                    count["hidden buffs named by a number, in the last keyframe", "all"] += len(held)
            for k, b in now.items():
                if champion(k[0]):
                    r = stated.get(k)
                    count["frame", "both" if r and r[1] == b.name else "events only, added this moment" if t - b.start < .3 else "events only"] += 1
            for k, r in stated.items():
                if champion(k[0]) and not (k in now and now[k].name == r[1]):
                    run = struct.unpack("<f", r[4].translate(ELAPSED))[0] if r[4] else 0
                    count["frame", "keyframe only, a type that is never added" if r[2] < 0 else "keyframe only, since the start of the game" if run > t - 2 else "keyframe only"] += 1
            for k, r in stated.items():
                b = now.get(k)
                if not b or b.name != r[1]:
                    continue
                count["type", b.kind == r[2]] += 1
                count["caster", b.caster == r[3]] += 1
                run = struct.unpack("<f", r[4].translate(ELAPSED))[0] if r[4] else 0
                count["start", b.how, abs(t - run - b.start) < NEAR] += 1
                left = seconds(r[5], tables["duration"]) if isinstance(r[5], bytes) else r[5]
                if left is not None and b.until is not None:
                    count["end", b.how, "no end" if b.until - b.start > 20000 else "timed", abs(t + left - b.until) < NEAR] += 1
                stacks = [tables["stacks"].get(h) for h in r[6]] if isinstance(r[6], bytes) else {1: 0, 6: 1, 3: 2}.get(r[6])
                if isinstance(stacks, list):
                    stacks = None if None in stacks else sum((p & 127) << 7 * n for n, p in enumerate(stacks))
                count["stacks", "none" if not b.stacks else "some", stacks == b.stacks if stacks is not None else None] += 1
    return count, done, [(k[0] - game["base"], b) for k, b in now.items() if champion(k[0])]


# --- what the names and the types mean --------------------------------------------

# The order of BuffType in the source of LeagueSandbox, a public server for an old version,
# with one more type at 9, which moves the rest up by one. Their 18, sleep, is now 19 and
# slows attacks here. Type 33 is not in that list. Its one name is Grounded.
TYPES = {0: "internal", 2: "helps", 3: "hurts", 4: "spell shield", 5: "stun", 6: "invisible", 7: "silence", 8: "taunt", 10: "polymorph", 11: "slow",
         12: "root", 13: "damage", 14: "heal", 15: "haste", 16: "spell immunity", 18: "invulnerable", 19: "attack speed slow", 20: "near sight", 23: "charm",
         24: "poison", 25: "suppression", 26: "blind", 27: "counter", 28: "shred", 29: "flee", 30: "knock up", 31: "knock back", 32: "disarm", 33: "grounded"}
CONTROL = 5, 7, 8, 10, 11, 12, 20, 23, 25, 26, 29, 30, 31, 32, 33
ENDINGS = {"stun": 5, "silence": 7, "taunt": 8, "slow": 11, "snare": 12, "root": 12, "haste": 15, "charm": 23, "flee": 29, "knockup": 30, "knockback": 31, "disarm": 32}
SUFFIXES = """Buff Debuff Slow Stun Root Snare Charm Fear Silence Shield Mark Passive Tracker Counter Stack Stacks Haste MS MoveSpeed Speed AS AttackSpeed
    Knockup Missile Target Self Ally Enemy Cooldown CD Lockout Active Timer Ready Empowered Attack Recast Dash Cast Burn DoT Aura Heal Manager Taunt Pull Armor
    Damage Execute Stealth Invisible Invulnerable Channel Charge Charges Ammo Sleep Drowsy Bleed Reveal Immunity Enrage Wounds""".split()
GENERAL = """recall superrecall SRHomeguardSpeed ExaltedWithBaronNashor baronDebuff ElderDragonBuff BlessingoftheLizardElder BlessingoftheLizardElderSlow
    CrestoftheAncientGolem SRX_DragonSoulBuffInfernal SRX_DragonSoulBuffInfernal_Cooldown PlantHealthSlow GrievousWound Stun Slow Silence Flee Taunt Disarm
    SummonerExhaustSlow SummonerExhaustDebuff SummonerHealCheck ItemSmiteSlow ItemCrystalFlask ItemCrystalFlaskCharge sheen itemstatikshankcharge
    zhonyasringshield willrevive bansheesveil kindredrnodeathbuff itemmagicshankcharge""".split()

# Found outside this script, by guesses and by a search of words that looked only at the buffs of one champion, rune or item.
# They were picked because they fit, so how many there are proves nothing. The tests below do.
FOUND = """AkaliPWeapon AkaliEEndVFX AkaliQSpellPassive AkaliWStealthTracker AkshanPassiveMovementSpeed AkshanWHuntMark AkshanWHuntPassive AnniePassivePrimed AnnieRPen
    AhriWSpeedBuff BrandPassiveSound BraumMark BraumMarkCounter BraumStunDebuff BraumMarkStunReduction BraumEShieldBuff CaitlynPassiveCount CaitlynWSight EkkoStacks
    EkkoSlow EkkoStunMarker GarenEShred GnarWProc GnarTransform GnarStun GnarRKnockback GangplankRUpgrade1 GangplankRUpgrade3 GangplankRUpgradeTracker
    GangplankESpellPassive GravesBasicAttackAmmo1 GravesBasicAttackAmmo2 JhinPassiveReload JhinRSight JhinPassiveAttackBuff JhinETrapSlow JaxRPassiveAttack KSanteWKnockback
    KSanteRTransform KSanteWSpellPassive KSanteRCastRoot KSanteRSpellPassive KaisaPassiveMarker KarmaQMissileSlow KaynAssReady KaynPassiveAssMarker KaynREnemyMark
    KaynRSpellPassive KindredHitTracker KindredQASBuff KindredQSpellPassive KindredWSpellPassive KindredESpellPassive KindredRSpellPassive KledDismountDash KledESpeedBuff
    KledRShieldCounter KledRChargeShield LeblancQDetonate LeblancRQDetonate LockeEAttackReady LockeRSpellPassive LuluWTwo LuluEVision MaokaiQKnockback MelPassiveBonusAttack
    MorganaPassiveHealVFX NaafiriRUntargetable NaafiriRVision NasusEArmorReduction NilahInCombat NilahWAllyBuff NilahQSpellPassive NocturneParanoiaTargeting
    NocturneDuskbringerTrail NocturneParanoiaParticle NocturneParanoiaVO NocturneQSpellPassive NocturneWSpellPassive NocturneESpellPassive NunuPBloodBoil NunuEStackMarker
    OrnnRRecastManager PantheonRArmorPen PoppyWZone PoppyEStunVO QuinnESecond QuinnWVision QuinnQSightReduction RenektonRageReady RengarRVision RengarRShred RengarQASBuff
    RengarPassiveEmpoweredMS RivenKnockback SeraphineW2Warning ShacoBoxSnare ShacoBoxSlow ShenRTargetTracker ShenRChannelManager SionPassiveDelay SionPassiveZombie
    SionWShieldStacks SionWSoundExplosion SionWSoundShield SionEArmorShred SionWSoundPassive SionWSoundHit SionPassiveSoundEnd SorakaQRegen TaliyahWMoveBuff
    TaliyahOutOfCombat TaricRIndicator TaricPassiveAttackParticle TaricWAllyBuff TaricWSelfBuff TeemoWPassiveBuff TeemoPAttackSpeedBuff TeemoPStealthBuff
    TeemoWPassiveCooldown UdyrQActivation UdyrWActivation UdyrEActivation UdyrRActivation UdyrQ2Activation UdyrE2Activation UdyrR2Activation UdyrPAttackReady
    UdyrPRecastReady UdyrQRecastReady UdyrWRecastReady UdyrERecastReady UdyrRRecastReady UdyrEStunCheck UrgotEToss UrgotRSuppress UrgotRSpellPassive UrgotWOnHitManager
    VarusPassiveBuffDisplay VayneHunt VayneTumbleBonus VayneSilveredDebuff ViegoEMist ViegoPassiveCasting ViegoPassiveTransform ViktorQReturn ViktorRGuide
    ViktorPassiveCount ViktorWDebuffSlow ViktorRKillTracker VolibearPStackTracker XinZhaoRKnockback YasuoQ1 YasuoAnimationManager YasuoRArmorPen YoneRKnockback
    YorickEFrenzy YunaraCombatTracker ZaahenPassiveRevive ZaahenQ2ReadyVFX ZaahenRSpellPassive 3084ProcTracker 6653StackCounter 3147StackCounter 4633StackCounter
    6333BleedCounter 3078TrinityForce ItemDoransShieldPassive 3071BlackCleaverShred 3118VisualDebuff 8020VisualDebuff 4646DamageBuff 3147EnrageBuff 4633EnrageBuff LichBane
    4628Marker ItemLostChapter 6665ResistBuff 2065ActiveMovespeed 3302_Buff 3302DarkBuff 2523_Buff 2517_Buff HextechGunbladeDebuff 2524_AuraBuff 3050_StormBuff
    3050_EnemyBuff 3876CooldownDisplay 3073_Speed ItemSmiteCounter SummonerTeleportHaste BaronTarget NearSight Burning ItemImmolateDebuff CardmasterSlow Grounded
    SRX_DragonBuffInfernal SRX_DragonBuffMountain SRX_DragonBuffOcean SRX_DragonBuffChemtech SRX_DragonBuffHextech SRX_DragonSoulBuffMountain SeraphinePassiveEchoStage2
    CaitlynPassiveDriver LuxIlluminatingFraulein LuxLightBindingMis JhinESpottedDebuff NocturneUmbraBlades NocturneParanoiaTargetOrder ShenQBuffStrong ShenQBuffWeak
    RivenTriCleaveSoundOne RivenTriCleaveSoundTwo RivenTriCleaveSoundThree RivenPassiveAABoost RivenWindslashReady KindredWCloneBuffVisible KindredLegendPassive
    KarthusFallenOneCastSound KarthusDeathDefied KarthusDeathDefiedBuff PickACard_tracker BlueCardPreattack RedCardPreattack GoldCardPreattack CardMasterStackParticle
    CardMasterStackHolder Destiny_marker YasuoDashScalar YasuoQ3Mis VayneTumbleFade VelkozResearchStack LeonaSunlight YoneEDeathMark LuluFaerieBurn LuluFaerieShield
    ManaBarrier ManaBarrierIcon ManaBarrierCooldown RocketGrab2 VarusQLaunch VarusQLaunchSound GnarFuryHigh GnarTransformSoon GnarTransformTired GravesSmokeGrenadeBoom
    GravesEGrit ZyraEHold TrinketSweeperLvl3 PlantSatchelKnockback ElixirOfSorcery ElixirOfWrath ElixirOfIron GlobalWallPush SionRSoundExplosion MelPassiveOverwhelm
    RenektonSliceAndDiceDelay RenektonPredator VarusRSecondary KarmaQMissileMantraSlow OrnnVulnerableDebuff GangplankPassiveAttackDot BrandAblaze BrandAblazeDetonateMarker
    RuptureLaunch KaynRHost EkkoQMis NocturneParanoiaTargetOrderVO VarusPassiveBuffDisplayMinion BraumEMSBoost YorickPassiveDeathReady YorickPassiveDeathCounter
    RengarRSecondaryTarget PoppyEPushEnemy KarthusWallOfPainExtra KarthusFallenOneDamageSound AkaliEUI AkaliEMis GnarRKnockbackCC KarthusDeathDefiedRTimer
    KSanteRKnockbackWall LeonaSolarBarrier2 ViegoWMis LuluRBoom DestinySpellPassive GravesSmokeGrenadeBoomSlow ZaahenPassiveReviveReady ZaahenPassiveReviveCooldown
    AkshanWWallPassive NamiPassiveDebuffUlt 3084TargetCooldownBuff SmiteDamageTracker SmiteDamageTrackerStalker SmiteDamageTrackerAvatar EkkoRInvuln TaliyahEMineSlow
    TaliyahEMineStun YorickRSpellPassive LuxIlluminationPassive LeonaSunlightPassive Carnivore KSanteQSpellPassive KSanteESpellPassive YasuoRSpellPassive""".split()
RUNES = """Resolve/GraspOfTheUndying/GraspOfTheUndyingONH Precision/PresenceOfMind/PresenceOfMind_Lockout Resolve/SecondWind/SecondWindHealBuff
    Precision/PressTheAttack/PressTheAttackSelfBuff Inspiration/FirstStrike/FirstStrikeAvailable Resolve/VeteranAftershock/VeteranAftershockDelay
    Resolve/VeteranAftershock/VeteranAftershockCooldownBuff Sorcery/ArcaneComet/ArcaneCometSnipe Sorcery/ArcaneComet/ArcaneCometRechargeSnipe
    Domination/TasteOfBlood/TasteOfBloodTemp""".split()


def vocabulary(folder):
    """{hash: (name, where from)} and how many names of each kind were tried. From public Data Dragon files."""
    def data(name):
        return json.loads((folder / name).read_text("utf-8"))
    spells = {s["id"]: champion for champion, v in data("championFull.json")["data"].items() for s in v["spells"]}
    champions = set(spells.values())
    words = [c + k for c in champions for k in ("Passive", "P", "Q", "W", "E", "R", "Q2", "W2", "E2", "R2", "Q3")]
    runes = []
    for rune in (r for tree in data("runesReforged.json") for slot in tree["slots"] for r in slot["runes"]):
        place_, icon = rune["icon"].removeprefix("perk-images/").removesuffix(".png").rsplit("/", 1)
        runes += [f"ASSETS/Perks/{place_}/{n}" for n in {rune["key"], icon, place_.rsplit("/", 1)[-1]}]
    items = [p + i for i in data("item.json")["data"] for p in ("", "Item")]
    extra = [r["name"] for r in data("vocab.json")] if (folder / "vocab.json").exists() else []
    out, tried = {}, Counter()
    for source, names in (("general", GENERAL), ("spell", spells), ("summoner", [v["id"] for v in data("summoner.json")["data"].values()]), ("other spell", extra),
                          ("suffix", (w + s for w in sorted(set(words) | set(spells) | set(extra)) for s in [""] + SUFFIXES)),
                          ("rune", (w + s + ".lua" for w in runes for s in [""] + SUFFIXES)), ("item", (w + s for w in items for s in [""] + SUFFIXES)),
                          ("found", FOUND + [f"ASSETS/Perks/Styles/{r}.lua" for r in RUNES])):
        for name in names:
            tried[source] += 1
            out.setdefault(elf(name), (name, source))
    return out, tried, spells


# --- dragons, grubs, the herald and the quests of the lanes -----------------------

EYE, RIDE, WARM = 0x5394ab2, 0xf4a5fe4, 0x51f3d1c  # the Eye of the Herald, riding the Herald, an empowered recall
QUESTS = {"top": (0x5ae24f4, 0x63d3e74), "jungle": (0x2a1eee4, 0xa9c4ee4), "mid": (0x9ae0264, 0x454fe74), "bot": (0x9ae1af4, 0x5ddfe74), "support": (0xf9e0ca4, 0x4b89b74)}
SMITE = [elf("SmiteDamageTracker" + s) for s in ("", "Stalker", "Avatar")]
PLAYERS = {"Fire": "Infernal", "Earth": "Mountain", "Water": "Ocean", "Hextech": "Hextech", "Chemtech": "Chemtech", "Air": "Cloud"}


def moments(game):
    """[(what, champions it should reach, {hash: champions that got it then})] and [(hash, champion, stacks then, how many it should be)]."""
    out, stacks, base, taken_, all_ = [], [], game["base"], Counter(), 0
    added_, counts = defaultdict(list), defaultdict(dict)
    for t, packet, unit, e in game["events"]:
        if packet in (ADD, COUNT) and 0 <= unit - base < 10:
            if packet == ADD:
                added_[taken.ms(t)].append((unit - base, e[1]))
            else:
                counts[taken.ms(t)][unit - base, e[1]] = e[2]
    dragons = [(t, n.rsplit("_", 1)[1].capitalize(), own) for t, n, own in sorted(game["epic"]) if n and n.lower().startswith("sru_dragon") and "elder" not in n.lower()]
    for t, n, own in sorted(game["epic"]):
        n = (n or "").lower()
        kind = n.rsplit("_", 1)[1].capitalize() if n.startswith("sru_dragon") and "elder" not in n else "grub" if n == "sru_horde" else None
        if not kind:
            continue
        team, near = set(range(5 * own, 5 * own + 5)), defaultdict(set)
        for ms in range(taken.ms(t) - 60, taken.ms(t) + 61):
            for s, h in added_.get(ms, ()):
                near[h].add(s)
        taken_[own, kind] += 1
        nth = taken_[own, kind]
        if nth == 1:
            out.append((f"first {kind}", team, near))
        if kind == "grub" and nth == 3:
            out.append(("third grub", team, near))
        for ms in range(taken.ms(t) - 60, taken.ms(t) + 61):
            stacks += [(h, kind, v, nth) for (s, h), v in counts.get(ms, {}).items() if s in team]
        if kind != "grub":
            all_ += 1
            if all_ == 2 and len(dragons) > 2:
                out.append((f"second dragon of a game, before {dragons[2][1]}", set(range(10)), near))
            if sum(n for (o, k), n in taken_.items() if o == own and k != "grub") == 4:
                out.append((f"soul {kind}", team, near))
    return out, stacks


def believed(seen):
    """The name that reached just the right champions most often, by what happened."""
    votes_ = defaultdict(Counter)
    for what, who, near in seen:
        votes_[what].update(h for h, got in near.items() if got == who)
    return {what: c.most_common(1)[0][0] for what, c in votes_.items() if c}


def epics(pool, games):
    """Learn the buffs of dragons and grubs from one half of the replays and test them on the other."""
    found = list(pool.map(moments, games))
    halves = [believed([m for g in found[k::2] for m in g[0]]) for k in (1, 0)]
    count = Counter()
    for n, (seen, stacks) in enumerate(found):
        known = halves[n % 2]
        for what, who, near in seen:
            if what in known:
                count[what, "reached just the right champions"] += near.get(known[what]) == who
            count[what, "tested" if what in known else "only in one half, not tested"] += 1
        for h, kind, v, nth in stacks:
            if h == known.get(f"first {kind}"):
                count["stacks of " + kind, "as many as were taken" if v == nth else "another number"] += 1
    print("\nBuffs of dragons and grubs, learned from the other half of the replays:")
    for what in sorted({w for h in halves for w in h}):
        a, b = (h.get(what) for h in halves)
        name = {"first": "SRX_DragonBuff", "soul": "SRX_DragonSoulBuff"}.get(what.split()[0], "") + PLAYERS.get(what.split()[-1], "")
        print(f"  {what}: {' and '.join(f'{h:07x}' for h in sorted({a, b} - {None}))}" + (f", {name} is {elf(name):07x}" if name.startswith("SRX_Dragon") else ""))
    for key, n in sorted(count.items(), key=str):
        print("  " + ", ".join(key) + f": {n}")


def meaning(game, done, left, names, spells):
    """Tests against what other packets say. None of them was used to find a table."""
    count, base = Counter(), game["base"]
    buffs = [(s, b, t) for s, b, t in done] + [(s, b, None) for s, b in left]
    dead = [[t for t, u in game["dead"] if u - base == s] for s in range(10)]
    casts = [[(t, k) for t, u, k in game["casts"] if u - base == s] for s in range(10)]
    uses = [[t for t, u in game["uses"] if u - base == s] for s in range(10)]
    by = defaultdict(list)
    for s, b, end in buffs:
        by[b.name].append((s, b, end))
        name = names.get(b.name, (None,))[0]
        count["types", b.kind] += 1
        count["adds", "named" if name else "not named"] += 1
        source = b.caster + 0x40000000 - base
        if name in spells and 0 <= source < 10:
            count["named like a champion's spell, by that champion", game["skins"][source].lower() == spells[name].lower()] += 1
        if b.kind in CONTROL:
            count["crowd control", "by a champion" if 0 <= source < 10 else "by another unit"] += 1
        if end and b.until and b.until - b.start < 20000:
            x = end - b.until
            death = any(abs(end - t) < .1 for t in dead[s])
            count["timed buffs", "removed at their end or up to 0.4 s later" if -.05 <= x < .4 else "earlier, at the death" if x < 0 and death else "earlier" if x < 0 else "later"] += 1
        first = next((t for t in dead[s] if t > b.start), None)
        if first and (end is None or end > first - .02) and b.kind in CONTROL + (13,):
            count["control and damage over time open at a death", "cleared" if end and end < first + .1 else "not"] += 1
    own = lambda s: s > 4
    called = lambda *wanted: [x for w in wanted for x in by[elf(w)]]
    for what, name in (("SRU_Baron", "ExaltedWithBaronNashor"), ("SRU_Dragon_Elder", "ElderDragonBuff")):
        for s, b, end in called(name):
            count[name, "within 1 s of a kill by the own team", any(n == what and own(s) == team and -.1 < b.start - t < 1 for t, n, team in game["epic"])] += 1
            if end:
                lasted = any(abs(end - t) < .1 for t in dead[s])
                count[name, "ends", "at the death" if lasted else "when its time is up" if abs(end - b.until) < .4 else "otherwise"] += 1
        for t, n, team in game["epic"]:
            if n == what:
                alive = {s for s in range(10) if own(s) == team and not any(d <= t < d + 5 for d in dead[s])}
                count[name, "champions of that team that did not die in the 5 s before", "all"] += len(alive)
                count[name, "champions of that team that did not die in the 5 s before", "have it"] += len(alive & {s for s, b, _ in called(name) if -.1 < b.start - t < 1})
    recalls = called("recall", "superrecall")
    count["recall", "starts in packet 937"] += sum(map(len, uses))
    count["recall", "of these with the buff within 50 ms"] += sum(any(r == s and abs(b.start - t) < .05 for r, b, _ in recalls) for s in range(10) for t in uses[s])
    count["recall", "buffs"] += len(recalls)
    for name in ("SummonerDot", "SummonerExhaust", "SummonerHaste", "SummonerBarrier", "SummonerHeal"):
        for s, b, _ in called(name):
            source = b.caster + 0x40000000 - base
            if 0 <= source < 10:
                count[name, "its caster cast a summoner spell in the second before", any(k in (4, 5) and -.05 < b.start - t < 1 for t, k in casts[source])] += 1
    for name in ("BlessingoftheLizardElder", "CrestoftheAncientGolem"):
        for s, b, _ in called(name):
            count[name, "in the millisecond of a kill by this champion", s in game["died"].get(taken.ms(b.start), ())] += 1
    for role, (runs, finished) in QUESTS.items():
        ends = {(s, taken.ms(end)) for s, b, end in by[runs] if end}
        count["quests", "running"] += len(by[runs])
        count["quests", "done in the millisecond in which the running one ends"] += sum((s, taken.ms(b.start)) in ends for s, b, _ in by[finished])
        count["quests", "done"] += len(by[finished])
    for s, b, _ in by[RIDE]:
        count["Herald", "ridden at most 30 s after an Eye of the own team was used"] += any(own(r) == own(s) and end and 0 <= b.start - end < 30 for r, _, end in by[EYE])
        count["Herald", "ridden"] += 1
    for s, b, _ in by[EYE]:
        count["Herald", "Eyes picked up within 3 s of a Herald of the own team"] += any(n == "SRU_RiftHerald" and own(s) == team and 0 < b.start - t < 3 for t, n, team in game["epic"])
        count["Herald", "Eyes picked up"] += 1
    homeguard = {(s, taken.ms(b.start)) for s, b, _ in by[elf("SRHomeguardSpeed")]}
    for s, b, end in by[WARM]:
        count["Herald", "empowered recalls that end as the homeguard starts"] += bool(end) and (s, taken.ms(end)) in homeguard
        count["Herald", "empowered recalls"] += 1
    for h, damage in zip(SMITE, (600, 1000, 1400)):
        count["Smite", f"stacks are {damage}"] += sum(b.stacks == damage for _, b, _ in by[h])
        count["Smite", "junglers and levels"] += len(by[h])
    keys = defaultdict(Counter)
    for s, b, _ in buffs:
        source = b.caster + 0x40000000 - base
        if 0 <= source < 10 and b.name in names:
            keys[b.name]["all"] += 1
            keys[b.name].update({k for t, k in casts[source] if k in (0, 1, 2, 3) and -.05 < b.start - t < 1})
    return count, [(s, b.name, b.kind, b.start, end, b.stacks) for s, b, end in buffs], dict(keys)


def key_in(name, champions):
    """0 to 3 for the key that a name like KaisaEStealth has behind the champion, or None."""
    for c in champions:
        if name.lower().startswith(c.lower()) and (m := re.match("([QWER])(?![a-z])", name[len(c):])):
            return "QWER".index(m[1])


# The types whose meaning a readable name confirms, in the words of rofl.exe.
WORDS = {2: "helps", 3: "hurts", 4: "spellShield", 5: "stun", 7: "silence", 8: "taunt", 11: "slow", 12: "root", 13: "damageOverTime", 14: "heal", 15: "haste",
         18: "invulnerable", 20: "nearSight", 23: "charm", 24: "poison", 26: "blind", 29: "flee", 30: "knockUp", 31: "knockBack", 32: "disarm"}


def listed(game, done, left):
    """The buffs on champions in the form of rofl.exe buffs, which lists only those that an event adds."""
    ms, source = lambda t: None if t is None else floor(t * 1000 + 0.5), lambda b: b.caster + 0x40000000 - game["base"]
    return [dict(startedMs=ms(b.start), endedMs=ms(end), slot=s, type=b.kind, kind=WORDS.get(b.kind), nameHash=f"0x{b.name:07x}",
                 caster=source(b) if 0 <= source(b) < 10 else None) for s, b, end in done + [(s, b, None) for s, b in left] if not b.seed]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--names", type=Path, help="folder with championFull.json, summoner.json, runesReforged.json and item.json of Data Dragon")
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--labels", type=Path, help="labels.json to test, needs --names")
    parser.add_argument("--research", type=Path, help="folder of the other studies, if this file is elsewhere")
    args = parser.parse_args()
    bad = []

    def check(name, got, want):
        print(f"{name}: {got:,} of {want:,}", flush=True)
        if got != want:
            bad.append(name)

    assert elf("MorganaE") == 0x68d8335 and NAME[0x19] == 3 and SMALL[0x1c] == 8  # the formulas stand as they were found
    with ProcessPoolExecutor(4) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
        check("16.24 replays", len(games), args.expect)
        read, lost = sum((g["read"] for g in games), Counter()), sum((g["lost"] for g in games), Counter())
        for what in (ADD, REMOVE, PROLONG, RESTART, COUNT):
            check(f"packet {what} read to its last byte", read[what], read[what] + lost[what])
        print(f"packet {ADD} in keyframes: {read['keyframe']:,} of {read['keyframe'] + lost['keyframe']:,}")

        forever = Counter(e[3][5] for g in games for e in g["events"] if e[1] == ADD and isinstance(e[3][5], bytes)).most_common(1)[0][0]
        seen = list(pool.map(partial(votes, forever=forever), games))
        halves = learn(seen[1::2]), learn(seen[::2])
        for field in halves[0]:
            a, b = (h[field] for h in halves)
            print(f"{field} table from each half: {len(a)} and {len(b)} bytes, the same for {sum(a[h] == b[h] for h in a.keys() & b.keys())} of {len(a.keys() & b.keys())}; {len(set(a.values()))} and {len(set(b.values()))} different plain bytes")
        played = list(pool.map(play, games, [halves[n % 2] for n in range(len(games))]))
        print("\nEach replay with the tables of the other half:")
        for key, n in sorted(sum((c for c, _, _ in played), Counter()).items(), key=str):
            print("  " + ", ".join(map(str, key if isinstance(key, tuple) else (key,))) + f": {n:,}")
        epics(pool, games)
        if args.names:
            names, tried, spells = vocabulary(args.names)
            found = list(pool.map(meaning, games, [d for _, d, _ in played], [l for _, _, l in played], [names] * len(games), [spells] * len(games)))
            rows = [r for _, rs, _ in found for r in rs]
            different = Counter(r[1] for r in rows)
            print(f"\n{len(rows):,} buffs on champions with {len(different):,} names, {sum(n in names for n in different):,} of them readable")
            for source, n in tried.items():
                hits = [h for h in different if names.get(h, ("", ""))[1] == source]
                print(f"  {source}: {n:,} names tried, {len(hits)} found, {len(different) * n / 2 ** 28:.1f} expected by chance")
            champions = sorted(set(spells.values()), key=len, reverse=True)
            keys = defaultdict(Counter)
            for _, _, k in found:
                for h, c in k.items():
                    keys[h] += c
            fit = defaultdict(Counter)
            for h, c in keys.items():
                key, n = key_in(names[h][0], champions), c.pop("all")
                if key is not None and n >= 3 and c and 2 * max(c.values()) >= n:
                    fit["found" if names[h][1] == "found" else "other"][c[key] == max(c.values())] += 1
            for source, c in fit.items():
                print(f"  {source} names with a key that come within 1 s of one key at least every second time: {sum(c.values())}, and it is the key in the name: {c[True]}")
            if args.labels:
                labels = json.loads(args.labels.read_text("utf-8"))
                check("labels whose script name gives the hash", sum(elf(l["script"]) == int(l["hash"], 16) for l in labels if l["script"]), sum(bool(l["script"]) for l in labels))
                check("labels with the count of these replays", sum(different[int(l["hash"], 16)] == l["count"] for l in labels), len(labels))
                check("labels, each hash once", len({l["hash"] for l in labels}), len(labels))
                print(f"  buffs on champions that have a label: {sum(different[int(l['hash'], 16)] for l in labels):,} of {len(rows):,}")
            for ending, kind in ENDINGS.items():
                fit = {n: k for _, n, k, *_ in rows if n in names and names[n][0].lower().removesuffix(".lua").endswith(ending)}
                print(f"  names that end in {ending}: {len(fit)}, of these with type {kind}: {sum(k == kind for k in fit.values())}")
            for key, n in sorted(sum((c for c, _, _ in found), Counter()).items(), key=str):
                print("  " + ", ".join(f"{TYPES.get(k, k)} ({k})" if key[0] == "types" and k != "types" else str(k) for k in key) + f": {n:,}")
    if args.exe:
        got = [rofl.ask(args.exe, "buffs", g["path"]) for g in games]
        want = [listed(g, done, left) for g, (_, done, left) in zip(games, played)]
        # Those that start at the same moment can come in any order.
        order = lambda b: (b["startedMs"], json.dumps(b))
        print(f"\nbuffs on champions to compare: {sum(map(len, want)):,}, never removed: {sum(b['endedMs'] is None for w in want for b in w):,}")
        check("rofl.exe buffs equal to these", sum(r["timeline"] == "ok" and sorted(r["buffs"], key=order) == sorted(w, key=order) for r, w in zip(got, want)), len(games))
        check("  in the order of their start", sum(r["buffs"] == sorted(r["buffs"], key=lambda b: b["startedMs"]) for r in got), len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
