"""Prove the other scoreboard fields of the 16.24 keyframes from replay files alone, then compare rofl.exe.

Keyframe packet 539 holds a champion's scoreboard once a minute. economy_16_24.py proves
its table and seven fields. Here every other place is matched with a scoreboard name and
tested on its own, on replays left out of the choice. The rules were fixed before the
first run and stand in docs/research/16.24-stats.md. Prints totals only, never names.
Needs Python 3.14+, no packages.

    python -I scripts/research/stats_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import json
from math import floor, isfinite
from pathlib import Path
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import economy_16_24 as economy
from deaths_16_24 import multikill, spree

PLACES = range(3, 1263, 4)
# One block for each kill, death and assist of a champion, proved by deaths_16_24.py.
SCORED = 958
economy.LIVE += (SCORED,)
KILLS_AT, DEATHS_AT, ASSISTS_AT = 1183, 1179, 1175
ENOUGH, KINDS, FIT = 20, 4, 98
# Each total and its physical, magic and true part.
SUMS = {
    "TOTAL_DAMAGE_DEALT": ("PHYSICAL_DAMAGE_DEALT_PLAYER", "MAGIC_DAMAGE_DEALT_PLAYER", "TRUE_DAMAGE_DEALT_PLAYER"),
    "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS": ("PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS", "MAGIC_DAMAGE_DEALT_TO_CHAMPIONS", "TRUE_DAMAGE_DEALT_TO_CHAMPIONS"),
    "TOTAL_DAMAGE_TAKEN": ("PHYSICAL_DAMAGE_TAKEN", "MAGIC_DAMAGE_TAKEN", "TRUE_DAMAGE_TAKEN"),
}

# Name of each field in the output of `rofl.exe stats`.
NAMES = dict(line.split() for line in """\
LAST_TAKEDOWN_TIME lastTakedownTime
NEED_VISION_PINGS needVisionPings
ENEMY_VISION_PINGS enemyVisionPings
ALL_IN_PINGS allInPings
ENEMY_MISSING_PINGS enemyMissingPings
ASSIST_ME_PINGS assistMePings
ON_MY_WAY_PINGS onMyWayPings
RETREAT_PINGS retreatPings
GET_BACK_PINGS getBackPings
COMMAND_PINGS commandPings
TIME_CCING_OTHERS timeCcingOthers
TOTAL_TIME_SPENT_DEAD timeSpentDead
LONGEST_TIME_SPENT_LIVING longestTimeSpentLiving
TOTAL_UNITS_HEALED unitsHealed
TOTAL_HEAL heal
TOTAL_TIME_CROWD_CONTROL_DEALT_TO_CHAMPIONS timeCrowdControlDealtToChampions
TOTAL_TIME_CROWD_CONTROL_DEALT timeCrowdControlDealt
LARGEST_CRITICAL_STRIKE largestCriticalStrike
LARGEST_ABILITY_DAMAGE largestAbilityDamage
LARGEST_ATTACK_DAMAGE largestAttackDamage
TOTAL_DAMAGE_DEALT_TO_EPIC_MONSTERS damageToEpicMonsters
TOTAL_DAMAGE_DEALT_TO_OBJECTIVES damageToObjectives
TOTAL_DAMAGE_SHIELDED_ON_TEAMMATES damageShieldedOnTeammates
TOTAL_DAMAGE_SELF_MITIGATED damageSelfMitigated
TOTAL_DAMAGE_TAKEN_FROM_BUILDINGS damageTakenFromBuildings
TOTAL_DAMAGE_TAKEN_FROM_CHAMPIONS damageTakenFromChampions
TRUE_DAMAGE_TAKEN trueDamageTaken
MAGIC_DAMAGE_TAKEN magicDamageTaken
PHYSICAL_DAMAGE_TAKEN physicalDamageTaken
TOTAL_DAMAGE_TAKEN damageTaken
TRUE_DAMAGE_DEALT_TO_CHAMPIONS trueDamageToChampions
MAGIC_DAMAGE_DEALT_TO_CHAMPIONS magicDamageToChampions
PHYSICAL_DAMAGE_DEALT_TO_CHAMPIONS physicalDamageToChampions
TOTAL_DAMAGE_DEALT_TO_CHAMPIONS damageToChampions
TRUE_DAMAGE_DEALT_PLAYER trueDamageDealt
MAGIC_DAMAGE_DEALT_PLAYER magicDamageDealt
PHYSICAL_DAMAGE_DEALT_PLAYER physicalDamageDealt
TOTAL_DAMAGE_DEALT damageDealt
SUMMON_SPELL2_CAST summonerSpell2Casts
SUMMON_SPELL1_CAST summonerSpell1Casts
SPELL4_CAST spell4Casts
SPELL3_CAST spell3Casts
SPELL2_CAST spell2Casts
SPELL1_CAST spell1Casts
VISION_SCORE vision
WARD_PLACED_DETECTOR controlWardsPlaced
WARD_KILLED wardsKilled
WARD_PLACED wardsPlaced
CONSUMABLES_PURCHASED consumablesPurchased
DRAGON_KILLS dragons
TURRETS_KILLED turrets
BARRACKS_TAKEDOWNS inhibitorTakedowns
DOUBLE_KILLS doubleKills
LARGEST_MULTI_KILL largestMultiKill
KILLING_SPREES killingSprees
LARGEST_KILLING_SPREE largestKillingSpree
ASSISTS assists
NUM_DEATHS deaths
NEUTRAL_MINIONS_KILLED_ENEMY_JUNGLE monstersEnemyJungle
NEUTRAL_MINIONS_KILLED_YOUR_JUNGLE monstersOwnJungle
""".splitlines())


def load(path):
    game = economy.load(path)
    if game:
        for p in game["people"]:
            raw = [r.translate(economy.SCORE) for _, r in p["score"]]
            p["times"] = [t for t, _ in p["score"]]
            p["ints"] = [struct.unpack(">315I", r[3:]) for r in raw]
            p["floats"] = [struct.unpack(">315f", r[3:]) for r in raw]
            p["died"] = [t for t, n, _ in p["live"] if n == economy.DEATH]
            p["stats"] = {k: int(v) for k, v in p["stats"].items() if str(v).isdigit()}
            p["scored"] = [t for t, n, _ in p["live"] if n == SCORED]
            del p["live"], p["score"], p["stock"]
    return game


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

    with ProcessPoolExecutor(2) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
    check("16.24 replays", len(games), args.expect)
    people = [(i, p) for i, g in enumerate(games) for p in g["people"]]

    # A place is f32 if any value would be huge as a whole number. Unused places are all 0.
    tracks, kind = {}, {}
    for at in PLACES:
        k = at // 4
        top = max(row[k] for _, p in people for row in p["ints"])
        kind[at] = "f32" if top >= 1 << 24 else "u32"
        rows = [[row[k] for row in p["floats" if kind[at] == "f32" else "ints"]] for _, p in people]
        if top and all(isfinite(v) for row in rows for v in row):
            tracks[at] = rows
    print(f"places in use: {len(tracks)} of {len(PLACES)}")
    tracks[0] = [[0] for _ in people]  # Stands for every unused place.
    names = sorted(set.intersection(*(set(p["stats"]) for _, p in people)))
    final = {n: [p["stats"][n] for _, p in people] for n in names}
    names = [n for n in names if len(set(final[n])) > 1]
    print(f"scoreboard names that differ between players: {len(names)}")

    folds = range(len(games))
    miss = {(at, n): [0.0] * len(games) for at in tracks for n in names}
    for at, rows in tracks.items():
        last = [row[-1] for row in rows]
        for n in names:
            for (i, _), a, b in zip(people, last, final[n]):
                miss[at, n][i] += abs(a - b)
    whole = {k: sum(v) for k, v in miss.items()}
    step = {at: [max((b - a for (i, _), row in zip(people, rows) if i == f for a, b in zip(row, row[1:])), default=0) for f in folds]
            for at, rows in tracks.items()}

    def below(at, n):
        return sum(floor(row[-1]) <= want for row, want in zip(tracks[at], final[n]))

    def gap(at, n):
        room = [max(s for f, s in enumerate(step[at]) if f != i) for i in folds]
        return sum(want - row[-1] <= room[i] for (i, _), row, want in zip(people, tracks[at], final[n]))

    def passes(at, n):
        return below(at, n) == len(people) and gap(at, n) >= FIT

    proved, out = {}, Counter()
    print("\nplace type name | nearest in folds | below | rises | gap | above 0, kinds | already final | rivals")
    for at in sorted(tracks)[1:]:
        n = min(names, key=lambda n: whole[at, n])
        chosen = sum(min(tracks, key=lambda a: whole[a, n] - miss[a, n][f]) == at for f in folds)
        rises = sum(all(a <= b for a, b in zip(row, row[1:])) for row in tracks[at])
        filled, kinds = sum(v > 0 for v in final[n]), len(set(final[n]))
        near = 2 * whole[at, n]
        rivals = [m for m in names if m != n and whole[at, m] <= near and passes(at, m)]
        rivals += [f"@{a}" for a in tracks if a not in (0, at) and whole[a, n] <= near and passes(a, n)]
        tests = dict(choice=chosen == len(games), below=below(at, n) == len(people), rises=rises == len(people), gap=gap(at, n) >= FIT,
                     evidence=filled >= ENOUGH and kinds >= KINDS, alone=not rivals)
        good = all(tests.values())
        if good:
            proved[at] = n
        else:
            out[next(k for k, v in tests.items() if not v)] += 1
        done = sum(floor(row[-1]) == want for row, want in zip(tracks[at], final[n]))
        print(f"{'+' if good else '-'} {at} {kind[at]} {n} | {chosen} | {below(at, n)} | {rises} | {gap(at, n)} | {filled}, {kinds} | {done} |",
              *(rivals or ["none"]), "" if good else "| fails " + " ".join(k for k, v in tests.items() if not v))
    print(f"\nproved: {len(proved)}, left out by the first rule they fail: {dict(out)}")

    print("\nChecks that do not use the scoreboard")
    place = {n: at for at, n in proved.items()}
    moments = sum(len(p["times"]) for _, p in people)
    def track(n, j):
        return tracks[place[n]][j]
    for whole_name, parts in SUMS.items():
        if all(n in place for n in (whole_name, *parts)):
            check(f"{whole_name} is the sum of its three parts, within 1 or 0.1%", sum(
                abs(a - sum(b)) <= max(1, a / 1000) for j in range(len(people))
                for a, *b in zip(*(track(n, j) for n in (whole_name, *parts)))), moments)
    if "NUM_DEATHS" in place:
        check("NUM_DEATHS equals the death feed", sum(
            v == bisect_right(p["died"], t) for j, (_, p) in enumerate(people) for t, v in zip(p["times"], track("NUM_DEATHS", j))), moments)

    # Added after the first run. A mission counter fits the place of ASSISTS nearly as well,
    # and the score updates decide between them.
    updates = sum(a + b + c == bisect_right(p["scored"], t) for j, (_, p) in enumerate(people)
                  for t, a, b, c in zip(p["times"], tracks[KILLS_AT][j], tracks[DEATHS_AT][j], tracks[ASSISTS_AT][j]))
    check("kills, deaths and ASSISTS add up to the score updates so far", updates, moments)
    if updates == moments:
        proved[ASSISTS_AT] = "ASSISTS"

    if args.exe:
        def run(command, g):
            return json.loads(subprocess.run([args.exe.resolve(), command, g["path"]], capture_output=True, timeout=60, check=True).stdout)
        with ThreadPoolExecutor(2) as pool:
            falls = list(pool.map(lambda g: [(d["timeMs"] / 1000, d["victim"], d["killer"]) for d in run("deaths", g)["deaths"]], games))
            wards = list(pool.map(lambda g: run("wards", g)["wards"], games))
        def rebuilt(name, count):
            got = sum(count(i, j % 10, t) == v for j, (i, p) in enumerate(people) for t, v in zip(p["times"], track(name, j)))
            print(f"{name} equals the one rebuilt from events: {got:,} of {moments:,}")
        rebuilt("WARD_PLACED", lambda i, s, t: sum(w["owner"] == s and w["placedMs"] <= t * 1000 for w in wards[i]))
        rebuilt("WARD_PLACED_DETECTOR", lambda i, s, t: sum(
            w["owner"] == s and w["kind"] == "JammerDevice" and w["placedMs"] <= t * 1000 for w in wards[i]))
        rebuilt("LARGEST_MULTI_KILL", lambda i, s, t: multikill([f for f in falls[i] if f[0] <= t], s))
        # `stats` names each proved field. `economy` has six, and mission counters are left out.
        ours = {at: n for at, n in sorted(proved.items()) if at not in (*economy.FIELDS.values(), economy.BOUGHT_AT) and not n.startswith("Missions_")}
        check("names of these fields in the output", len(set(ours.values()) & set(NAMES)), len(NAMES))
        with ThreadPoolExecutor(2) as pool:
            reports = list(pool.map(lambda g: run("stats", g), games))
        same = 0
        for i, r in enumerate(reports):
            mine = [(j, p) for j, (g, p) in enumerate(people) if g == i]
            same += r["timeline"] == "ok" and r["durationMs"] == games[i]["end"] and all(
                q["timesMs"] == [floor(t * 1000 + 0.5) for t in p["times"]]
                and q["values"] == {NAMES[n]: [floor(v) for v in tracks[at][j]] for at, n in ours.items()} for (j, p), q in zip(mine, r["players"], strict=True))
        check(f"rofl.exe stats equal to these {len(ours)} fields", same, len(games))
        for j, (i, p) in enumerate(people):  # A best spree of 1 cannot be told from none.
            tracks[place["LARGEST_KILLING_SPREE"]][j] = [v * (v > 1) for v in track("LARGEST_KILLING_SPREE", j)]
        rebuilt("LARGEST_KILLING_SPREE", lambda i, s, t: spree([f for f in falls[i] if f[0] <= t], s))
    sys.exit(bool(bad))

if __name__ == "__main__":
    main()
