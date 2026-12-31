"""Native Windows driver. No identities, paths or raw streams in observations."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from prepare import require


class Counters(c.Structure):
    _fields_ = [("cb", c.c_uint32), ("faults", c.c_uint32),
                ("peakWorkingSet", c.c_size_t), ("other", c.c_size_t * 7)]


def peak(child):
    info = Counters()
    info.cb = c.sizeof(info)
    # CPython keeps the process handle open until the Popen object is released.
    ok = c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(int(child._handle)),
                                              c.byref(info), info.cb)
    require(ok and info.peakWorkingSet > 0)
    return info.peakWorkingSet


def invoke(args, expected, normalize):
    # Frozen outputs fit in the Windows anonymous pipes. Drain after exit so
    # Python reader threads and JSON comparisons do not enter the wall timer.
    require(len(expected) < 4096)
    started = time.perf_counter_ns()
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          stdin=subprocess.DEVNULL) as child:
        try:
            code = child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise
        wall = time.perf_counter_ns() - started
        memory = peak(child)
        require(code == 0 and child.stdout.read() == expected)
        diagnostic = child.stderr.read()
        if normalize:
            require(diagnostic.strip().isdigit() and 0 < int(diagnostic) <= wall)
        else:
            require(not diagnostic)
    return dict(wallNs=wall, elapsedNs=int(diagnostic) if normalize else wall,
                peakWorkingSetBytes=memory)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def cases(exe, directory, manifest):
    files = manifest["files"]
    paths = sorted(directory.glob("*.rofl"))
    require(len(paths) == len(files) == 7)
    selection = ["--player", manifest["player"]]
    for i, (file, f) in enumerate(zip(paths, files), 1):
        require(file.is_file() and not file.is_symlink() and file.name == f["filename"])
        require(file.stat().st_size == f["size"] <= 256 << 20)
        require(hashlib.sha256(file.read_bytes()).hexdigest() == f["sha256"])
        yield (f"single-{i}", [exe, "summary", file, *selection], f["readBytes"], encode(f["row"]))
    batch = encode(dict(schemaVersion=1, rows=[f["row"] for f in files], totals=manifest["totals"]))
    for mode, metric in (("batch", "readBytes"), ("normalize", "metadataBytes")):
        yield (mode, [exe, mode, directory, *selection, "--format", "json"],
               sum(f[metric] for f in files), batch)


def main(exe, directory, output=None):
    require(os.name == "nt" and c.sizeof(c.c_void_p) == 8)
    os.environ["RAYON_NUM_THREADS"] = "1"
    manifest = json.loads((directory / "before.private.json").read_text(encoding="utf-8"))
    jobs = list(cases(exe, directory, manifest))
    phases = [("gate", 1)]
    if output:
        require(not output.exists())
        phases += [("warmup", 3), ("sample", 20)]
    samples = []
    for phase, count in phases:
        for iteration in range(count):
            offset = iteration % len(jobs)
            for name, args, size, expected in jobs[offset:] + jobs[:offset]:
                measurement = invoke(args, expected, name == "normalize")
                samples.append(dict(case=name, phase=phase, round=iteration+1, inputBytes=size,
                                    **measurement))
        print(f"{phase} passed: {count} x {len(jobs)} byte comparisons")
    require(jobs == list(cases(exe, directory, manifest)))
    if output:
        with output.open("x", encoding="utf-8", newline="\n") as out:
            for row in samples:
                print(json.dumps(row, separators=(",", ":")), file=out)


if __name__ == "__main__":
    try:
        main(*map(Path, sys.argv[1:]))
    except Exception as exc:
        sys.exit(f"Benchmark aborted ({type(exc).__name__})")
