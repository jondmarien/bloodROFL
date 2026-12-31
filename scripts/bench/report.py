"""Recompute the Markdown result table from all public JSONL observations."""
from collections import Counter
import json
import math
from pathlib import Path
from statistics import mean, median, stdev
import sys

from prepare import require


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def table(path):
    observations = [json.loads(line) for line in path.read_text().splitlines()]
    cases = [f"single-{i}" for i in range(1, 8)] + ["batch", "normalize"]
    phases = dict(gate=1, warmup=3, sample=20)
    require(Counter((o["case"], o["phase"], o["round"]) for o in observations) ==
            Counter((case, phase, i + 1) for case in cases
                    for phase, n in phases.items() for i in range(n)))
    print("| Case | Gate ms | Median ms | p95 ms | SD ms | CV % | Sum ms | MiB/s | Peak MiB median / max |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for name in cases:
        group = [r for r in observations if r["case"] == name]
        gate, = [r for r in group if r["phase"] == "gate"]
        require(all(0 < r["elapsedNs"] <= r["wallNs"] and r["peakWorkingSetBytes"] > 0
                    and r["inputBytes"] == gate["inputBytes"] > 0 for r in group))
        samples = [r for r in group if r["phase"] == "sample"]
        ms = [r["elapsedNs"] / 1e6 for r in samples]
        peak = [r["peakWorkingSetBytes"] / 2**20 for r in samples]
        rate = gate["inputBytes"] / 2**20 * 1000 / median(ms)
        print(f'| {name} | {gate["elapsedNs"]/1e6:.3f} | {median(ms):.3f} | {p95(ms):.3f} | '
              f'{stdev(ms):.3f} | {100*stdev(ms)/mean(ms):.1f} | {sum(ms):.3f} | {rate:.2f} | '
              f'{median(peak):.2f} / {max(peak):.2f} |')
    measured = [o for o in observations if o["phase"] == "sample"]
    print(f'\nMeasured launches total {sum(o["wallNs"] for o in measured)/1e6:.3f} ms wall, '
          f'including {sum(o["wallNs"] for o in measured if o["case"] == "normalize")/1e6:.3f} ms '
          'for the full normalization processes.')


if __name__ == "__main__":
    table(Path(sys.argv[1]))
