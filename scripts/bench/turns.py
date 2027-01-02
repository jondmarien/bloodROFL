"""Time the metadata benchmark programs of two or more releases, and of Rust if given, in turns.

Separate sessions differ by more than the releases do, so their ratios cannot
show whether a release got slower. Here every program takes its turn on the same
case within the same second. Every launch must return the expected bytes.

    turns.py OUTPUT.jsonl REPLAY_DIR LABEL=PROGRAM LABEL=PROGRAM [...] [rust=PROGRAM]
    turns.py OUTPUT.jsonl            prints the table of an earlier run
"""
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import time

from run import cases

WARMUP, ROUNDS = 2, 16


def measure(output, directory, programs):
    manifest = json.loads((directory / "before.private.json").read_text(encoding="utf-8"))
    # Normalizing has a timer of its own. Its process time would repeat the batch.
    jobs = {n: [(c[0], c[1], c[3]) for c in cases(exe, directory, manifest) if c[0] != "normalize"] for n, exe in programs}
    order = list(jobs)
    with output.open("x", encoding="utf-8", newline="\n") as out:
        for number in range(WARMUP + ROUNDS):
            turn = order[number % len(order):] + order[:number % len(order)]
            for case in range(len(jobs[order[0]])):
                for name in turn + turn[::-1]:
                    label, args, want = jobs[name][case]
                    start = time.perf_counter_ns()
                    p = subprocess.run(args, capture_output=True, timeout=60)
                    wall = time.perf_counter_ns() - start
                    if p.returncode or p.stdout != want:
                        sys.exit(f"{name} gave a wrong answer for {label}")
                    if number >= WARMUP:
                        out.write(json.dumps(dict(case=label, program=name, round=number - WARMUP + 1, wallNs=wall)) + "\n")


def table(output):
    times = defaultdict(lambda: defaultdict(list))
    for line in output.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        times["one scoreboard" if r["case"].startswith("single") else r["case"]][r["program"]].append(r["wallNs"] / 1e6)
    base = "rust" if any("rust" in by for by in times.values()) else min(n for by in times.values() for n in by)
    print(f"| Case | Program | Median ms | {base} / program | Launches |")
    print("|---|---|---:|---:|---:|")
    for case, by in times.items():
        for name in sorted(by, key=lambda n: (n != base, n)):
            print(f"| {case} | {name} | {median(by[name]):.2f} | {median(by[base]) / median(by[name]):.2f} | {len(by[name])} |")


if __name__ == "__main__":
    target = Path(sys.argv[1])
    if len(sys.argv) > 3:
        measure(target, Path(sys.argv[2]), [(n, Path(p).resolve()) for n, p in (a.split("=", 1) for a in sys.argv[3:])])
    table(target)
