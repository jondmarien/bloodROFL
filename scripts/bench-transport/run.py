"""One native Windows child at a time, including preflight and postflight."""
import ctypes as c
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from gate import encode, groups, require, verify


class Memory(c.Structure):
    _fields_ = [("cb", c.c_uint32), ("faults", c.c_uint32),
                ("peak", c.c_size_t), ("other", c.c_size_t * 7)]


def execute(args, expected):
    require(len(expected) < 4096)
    start = time.perf_counter_ns()
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as child:
        try:
            rc = child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        wall = time.perf_counter_ns() - start
        info = Memory()
        info.cb = c.sizeof(info)
        ok = c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(int(child._handle)),
                                                  c.byref(info), info.cb)
        require(rc == 0 and ok and info.peak > 0 and child.stdout.read() == expected)
        timers = child.stderr.read().split()
        require(len(timers) == 2 and all(t.isdigit() for t in timers))
        inflate, frame = map(int, timers)
        require(inflate > 0 and frame > 0 and inflate + frame <= wall)
    return dict(wallNs=wall, inflateNs=inflate, frameNs=frame, peakWorkingSetBytes=info.peak)


def check(root, rows):
    paths = sorted(root.glob("*.rofl"))
    require(len(paths) == len(rows) == 22)
    for path, row in zip(paths, rows):
        require(path.name == row["name"] and not path.is_symlink() and path.is_file())
        require(path.stat().st_size == row["size"] <= 256 << 20)
        require(sha256(path.read_bytes()).hexdigest() == row["sha256"])


def main(exe, directory, manifest, output):
    require(os.name == "nt" and c.sizeof(c.c_void_p) == 8 and not output.exists())
    require(not output.resolve().is_relative_to(directory.resolve()))
    os.environ["RAYON_NUM_THREADS"] = "1"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    rows = data["files"]
    check(directory, rows)
    digest = sha256(exe.read_bytes()).hexdigest()
    if exe.name.lower() == "rofl-transport-before.exe":
        require(digest == data["comparatorSha256"])
    verify(exe, directory, rows)
    jobs = []
    for case, group in groups(rows):
        counts = [r["counts"] for r in group]
        args = [exe, "measure", *(directory / r["name"] for r in group)]
        jobs.append((case, args, encode(counts)))
    samples = []
    for phase, rounds in (("gate", 1), ("warmup", 3), ("sample", 20)):
        for iteration in range(rounds):
            offset = iteration % len(jobs)
            for case, args, expected in jobs[offset:] + jobs[:offset]:
                sample = execute(args, expected)
                samples.append(dict(case=case, phase=phase, round=iteration+1, **sample))
        print(f"{phase} passed: {rounds} x {len(jobs)} byte comparisons", flush=True)
    require(sha256(exe.read_bytes()).hexdigest() == digest)
    check(directory, rows)
    with output.open("x", encoding="utf-8", newline="\n") as out:
        for sample in samples:
            print(json.dumps(sample, separators=(",", ":")), file=out)


if __name__ == "__main__":
    try:
        main(*map(Path, sys.argv[1:]))
    except Exception as exc:
        sys.exit(f"Measurement aborted ({type(exc).__name__})")
