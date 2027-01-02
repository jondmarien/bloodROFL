"""Time the shipping rofl.exe of several releases on the same replays.

The Rust comparison uses separate, frozen entry points, so it cannot show a
slowdown in the shipping commands. This can. Releases run in the order A B C C B A
within each round. Every launch must succeed with the bytes of the first one.
Case names are anonymous.

    commands.py OUTPUT.jsonl REPLAY_DIR LABEL=rofl.exe [LABEL=rofl.exe ...]
    commands.py OUTPUT.jsonl            prints the table of an earlier run
"""
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

COMMANDS = ("inspect", "transport", "deaths", "vision", "positions", "wards", "score", "objectives", "units", "economy",
            "stats", "damage", "health", "casts", "pings", "recalls", "all", "paths", "buffs", "missiles")
# It has more timelines since v0.8.0, so a release is only compared with itself.
GROWN = ("all",)
ROUNDS = 5


def launch(exe, command, file):
    start = time.perf_counter_ns()
    p = subprocess.run([exe, command, file], capture_output=True, timeout=60)
    return time.perf_counter_ns() - start, p


def measure(output, directory, releases):
    files = sorted(directory.glob("*.rofl"))
    want, able = {}, defaultdict(list)
    for command in COMMANDS:
        for label, exe in releases:
            # The first launch warms the file cache and shows which releases know the command.
            results = [launch(exe, command, f)[1] for f in files]
            if all(p.returncode == 0 for p in results):
                able[command].append((label, exe))
                for f, p in zip(files, results):
                    if want.setdefault((command, f, command in GROWN and label), p.stdout) != p.stdout:
                        sys.exit(f"{label} prints something else for {command}")
            elif any(b"Usage" not in p.stderr for p in results):
                sys.exit(f"{label} fails on {command}")
    with output.open("x", encoding="utf-8", newline="\n") as out:
        for turn in range(ROUNDS):
            for command in COMMANDS:
                for number, f in enumerate(files, 1):
                    for label, exe in able[command] + able[command][::-1]:
                        ns, p = launch(exe, command, f)
                        if p.returncode or p.stdout != want[command, f, command in GROWN and label]:
                            sys.exit(f"{label} changed its answer for {command}")
                        out.write(json.dumps(dict(command=command, replay=number, release=label,
                                                  round=turn + 1, wallNs=ns)) + "\n")


def table(output):
    rows = defaultdict(lambda: defaultdict(list))
    for line in output.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        rows[r["command"], r["release"]][r["replay"]].append(r["wallNs"] / 1e6)
    print("| Command | Release | Median ms, all replays | Slowest replay, median ms | p95 ms | Launches |")
    print("|---|---|---:|---:|---:|---:|")
    for (command, label), by in rows.items():
        every = sorted(v for values in by.values() for v in values)
        print(f"| `{command}` | {label} | {median(every):.1f} | {max(map(median, by.values())):.1f} | "
              f"{every[math.ceil(0.95 * len(every)) - 1]:.1f} | {len(every)} |")


if __name__ == "__main__":
    target = Path(sys.argv[1])
    if len(sys.argv) > 3:
        pairs = [a.split("=", 1) for a in sys.argv[3:]]
        measure(target, Path(sys.argv[2]), [(label, Path(exe).resolve()) for label, exe in pairs])
    table(target)
