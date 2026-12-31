"""Compare Rust and Blood runs recorded in Rust, Blood, Blood, Rust order.

compare.py KIND DIRECTORY [MANIFEST]   KIND is metadata or transport.
The private manifest only adds transport throughput.
"""
import json
import math
from pathlib import Path
from statistics import mean, median, stdev
import sys

ORDER = ("rust", "blood", "blood", "rust")
CASES = dict(metadata=[f"single-{i}" for i in range(1, 8)] + ["batch", "normalize"],
             transport=[f"single-{i:02}" for i in range(1, 15)] + ["batch-a", "batch-b"])
STAGES = dict(metadata=[("Elapsed", "elapsedNs", "inputBytes")],
              transport=[("Whole process", "wallNs", "fileBytes"),
                         ("GameChunk inflation", "inflateNs", "compressedBytes"),
                         ("GameChunk block framing", "frameNs", "inflatedBytes")])
PHASES = dict(gate=1, warmup=3, sample=20)


def require(ok):
    if not ok:
        raise ValueError("mismatch")


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1]


def cv(values):
    return 100 * stdev(values) / mean(values)


def load(kind, directory):
    runs = []
    for n, side in enumerate(ORDER, 1):
        text = (directory / f"{kind}-{n}-{side}.jsonl").read_text(encoding="utf-8")
        rows = [json.loads(line) for line in text.splitlines()]
        require(sorted((r["case"], r["phase"], r["round"]) for r in rows) ==
                sorted((c, p, i + 1) for c in CASES[kind] for p, k in PHASES.items()
                       for i in range(k)))
        runs.append([r for r in rows if r["phase"] == "sample"])
    return runs


def sizes(kind, runs, manifest):
    if kind == "metadata":
        return {r["case"]: dict(inputBytes=r["inputBytes"]) for r in runs[0]}
    if not manifest:
        return {}
    sys.path.insert(0, str(Path(__file__).parent.parent / "bench-transport"))
    from gate import groups
    files = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    keys = [unit for _, _, unit in STAGES[kind]]
    return {case: {k: sum(r["counts"][k] for r in group) for k in keys}
            for case, group in groups(files)}


def main(kind, directory, manifest=None):
    runs = load(kind, directory)
    size = sizes(kind, runs, manifest)

    def pick(run, case, key, scale=1e6):
        return [r[key] / scale for r in run if r["case"] == case]

    for title, key, unit in STAGES[kind]:
        print(f"### {title}\n")
        print("| Case | Rust median ms | Blood median ms | Rust p95 | Blood p95 | Rust CV % | "
              "Blood CV % | Rust MiB/s | Blood MiB/s | Rust ÷ Blood | Runs 1÷2, 4÷3 |")
        print("|---|" + "---:|" * 10)
        for case in CASES[kind]:
            each = [pick(run, case, key) for run in runs]
            rust, blood = each[0] + each[3], each[1] + each[2]
            rates = [f"{size[case][unit] / 2**20 * 1000 / median(v):.2f}" if size else "private"
                     for v in (rust, blood)]
            pairs = [median(each[0]) / median(each[1]), median(each[3]) / median(each[2])]
            print(f"| {case} | {median(rust):.3f} | {median(blood):.3f} | {p95(rust):.3f} | "
                  f"{p95(blood):.3f} | {cv(rust):.1f} | {cv(blood):.1f} | {rates[0]} | {rates[1]} | "
                  f"{median(rust) / median(blood):.2f} | {pairs[0]:.2f}, {pairs[1]:.2f} |")
        totals = [sum(r[key] for r in run) / 1e9 for run in runs]
        print("\nSummed samples in run order: " +
              ", ".join(f"{side} {t:.3f} s" for side, t in zip(ORDER, totals)) + ".\n")
    print("### Peak working set\n")
    print("| Case | Rust median MiB | Blood median MiB | Rust max | Blood max | Blood − Rust |")
    print("|---|" + "---:|" * 5)
    for case in CASES[kind]:
        rust, blood = ([v for i in ids for v in pick(runs[i], case, "peakWorkingSetBytes", 2**20)]
                       for ids in ((0, 3), (1, 2)))
        print(f"| {case} | {median(rust):.2f} | {median(blood):.2f} | {max(rust):.2f} | "
              f"{max(blood):.2f} | {median(blood) - median(rust):+.2f} |")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1], *map(Path, sys.argv[2:]))
