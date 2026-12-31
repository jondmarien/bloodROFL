"""Prove the 16.24 vision timeline from replay files alone, then compare rofl.exe with it.

Finds the packets whose payload is fixed by the champion's team, decides which
one opens a window, and tests the windows against deaths and against the
keyframes, which snapshot the game about once a minute. Prints totals and replay
ordinals only, never names. Needs Python 3.14+, no packages.
Findings: docs/research/16.24-vision.md

    python -I scripts/research/vision_16_24.py DIR [DIR ...] --expect 10 [--exe rofl.exe]
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import rofl_16_24 as rofl
from deaths_16_24 import BUILDS

DEATH = 197  # Proved by deaths_16_24.py.


def load(path):
    """Everything the study needs from one replay, or None for another build."""
    data = path.read_bytes()
    try:
        start, end, version, meta = rofl.envelope(data)
    except rofl.FormatError:
        return None
    if version not in BUILDS:
        return None
    events, totals, frames, kinds = defaultdict(list), Counter(), [], defaultdict(set)
    for rec in rofl.records(data, start, end):
        if rec.tag not in (1, 2):
            continue
        body = rofl.inflate(rec)
        frame = defaultdict(set)
        for b in rofl.blocks(body):
            if rec.tag == 1:
                totals[b.packet] += 1
            if not 0x40000000 <= b.param < 0x40000200:
                continue
            if rec.tag == 2:
                frame[b.packet].add((b.param, body[b.start:b.start + b.length]))
                continue
            kinds[b.param].add(b.packet)
            # Only two-byte payloads matter, and deaths for their time.
            if b.length == 2 or b.packet == DEATH:
                events[b.param].append((b.time, b.packet, body[b.start:b.start + 2]))
        if rec.tag == 2:
            frames.append((b.time, dict(frame)))
    # Deaths name the roster: the ten ids in a row that cover them all, most active first.
    dead = {p for p, rows in events.items() if any(n == DEATH for _, n, _ in rows)}
    base = max((p for p in range(max(dead) - 9, min(dead) + 1)), key=lambda p: sum(len(kinds[p + i]) for i in range(10)))
    return dict(path=path, base=base, end=meta["gameLength"], totals=totals, frames=frames,
                teams=[p["TEAM"] for p in json.loads(meta["statsJson"])], events=[events[base + i] for i in range(10)])


def team_packets(game):
    """Packets that hold one value for every blue champion and another for every red one."""
    values = defaultdict(lambda: defaultdict(set))
    for team, rows in zip(game["teams"], game["events"]):
        for _, packet, payload in rows:
            if packet != DEATH:
                values[packet][team].add(payload)
    return {n: (v["100"], v["200"]) for n, v in values.items()
            if len(v["100"]) == len(v["200"]) == 1 and v["100"] != v["200"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("dirs", type=Path, nargs="+")
    parser.add_argument("--expect", type=int, required=True)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    with ProcessPoolExecutor(6) as pool:
        games = [g for g in pool.map(load, [p for d in args.dirs for p in sorted(d.glob("*.rofl"))]) if g]
    bad = []

    def check(name, got, want):
        print(f"{name}: {got} of {want}")
        if got != want:
            bad.append(name)

    check("16.24 replays", len(games), args.expect)
    found = [team_packets(g) for g in games]
    pair = [n for n in found[0] if all(f.get(n) == found[0][n] for f in found)]
    if len(pair) != 2:
        sys.exit(f"Expected two team packets, found {len(pair)}")
    totals = sum((g["totals"] for g in games), Counter())
    # Many objects vanish while visible, so windows open more often than they close.
    enter, leave = sorted(pair, key=lambda n: -totals[n])
    print("opens:", enter, f"({totals[enter]:,} blocks for all objects)", "closes:", leave, f"({totals[leave]:,})")
    print("payload for blue and red champions:", *(next(iter(v)).hex() for v in found[0][enter]),
          "same in both packets:", found[0][enter] == found[0][leave])

    steps = turns = seen = deaths = shown = snaps = exact = near = 0
    open_ms = life_ms = 0
    for g in games:
        g["windows"] = []
        for slot, rows in enumerate(g["events"]):
            sight = [(t, n) for t, n, _ in rows if n in pair]
            seen += len(sight)
            steps += len(sight) - 1
            turns += sum(a[1] != b[1] for a, b in zip(sight, sight[1:]))
            times = [t for t, _ in sight]

            def visible(time):
                i = bisect_right(times, time) - 1
                return i >= 0 and sight[i][1] == enter

            for t, n, _ in rows:
                if n == DEATH:
                    deaths += 1
                    shown += visible(t - 0.05)
            # A keyframe lists every champion for its own team, and for the enemy
            # only while the enemy sees it. The one at 0 predates the first events.
            code, = found[0][enter][slot > 4]
            for t, frame in g["frames"]:
                if t > 0:
                    snap = (g["base"] + slot, code) in frame.get(enter, ())
                    snaps += 1
                    exact += snap == visible(t)
                    near += snap in (visible(t - 0.05), visible(t + 0.05))
            windows, start = [], None
            for t, n in sight:
                if n == enter:
                    start = round(t * 1000)
                elif start is not None:
                    windows.append([start, round(t * 1000)])
                    start = None
            if start is not None:
                windows.append([start, max(start, g["end"])])
            g["windows"].append(windows)
            open_ms += sum(b - a for a, b in windows)
            life_ms += g["end"]
    print(f"champion events: {seen}")
    check("a window opens and closes in turn", turns, steps)
    print(f"keyframe agrees at its exact time: {exact} of {snaps}")
    check("keyframe agrees within 0.05 s", near, snaps)
    print(f"dying champion visible to the enemy 0.05 s before: {shown} of {deaths} ({shown / deaths:.1%})")
    print(f"visible share of all champion time, for comparison: {open_ms / life_ms:.1%}")

    if args.exe:
        same = 0
        for g in games:
            report = json.loads(subprocess.run([args.exe.resolve(), "vision", g["path"]], capture_output=True,
                                               timeout=30, check=True).stdout)
            same += report["timeline"] == "ok" and [p["windows"] for p in report["players"]] == g["windows"]
        check("rofl.exe windows equal to these", same, len(games))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
