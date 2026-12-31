"""Recompute tables. The private manifest is optional for latency and memory."""
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean, median, stdev
import sys

from gate import groups, require


def report(path, manifest=None):
    cases = [f"single-{i:02}" for i in range(1, 15)] + ["batch-a", "batch-b"]
    sizes = {}
    if manifest:
        for case, group in groups(json.loads(manifest.read_text(encoding="utf-8"))["files"]):
            sizes[case] = Counter()
            for r in group:
                sizes[case].update(r["counts"])
    raw = [json.loads(line) for line in path.read_text().splitlines()]
    require(Counter((r["case"], r["phase"], r["round"]) for r in raw) ==
            Counter((case, phase, i+1) for case in cases
                    for phase, n in (("gate", 1), ("warmup", 3), ("sample", 20)) for i in range(n)))
    require(all(0 < r["inflateNs"] and 0 < r["frameNs"]
                and r["frameNs"] + r["inflateNs"] <= r["wallNs"]
                and r["peakWorkingSetBytes"] > 0 for r in raw))
    for title, key, amount in (("Whole process", "wallNs", "fileBytes"),
                               ("GameChunk inflation", "inflateNs", "compressedBytes"),
                               ("GameChunk block framing", "frameNs", "inflatedBytes")):
        print(f"## {title}\n")
        print("| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s |" +
              (" Peak MiB median / max |" if key == "wallNs" else ""))
        print("|---|" + "---:|" * (8 if key == "wallNs" else 7))
        for case in cases:
            gate, = [r[key] / 1e6 for r in raw if r["case"] == case and r["phase"] == "gate"]
            samples = [r for r in raw if r["case"] == case and r["phase"] == "sample"]
            ms = [r[key] / 1e6 for r in samples]
            peak = [r["peakWorkingSetBytes"] / 2**20 for r in samples]
            rate = f"{sizes[case][amount] * 1000 / (2**20 * median(ms)):.2f}" if sizes else "private"
            print(f"| {case} | {gate:.3f} | {median(ms):.3f} | "
                  f"{sorted(ms)[math.ceil(len(ms)*0.95)-1]:.3f} | {stdev(ms):.3f} | "
                  f"{100*stdev(ms)/mean(ms):.1f} | {sum(ms):.3f} | {rate} |" +
                  (f" {median(peak):.2f} / {max(peak):.2f} |" if key == "wallNs" else ""))
        elapsed = sum(r[key] for r in raw if r["phase"] == "sample") / 1e9
        print(f"\nTotal across 320 measured launches was {elapsed:.6f} seconds.\n")


if __name__ == "__main__":
    report(*map(Path, sys.argv[1:]))
