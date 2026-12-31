"""Compare `rofl.exe transport` with the Python research readers.

Fuzz mode writes synthetic replays to the temp directory. Corpus mode only
reads. Output holds totals, and failures carry a seed or an ordinal, never a
file name, metadata value or payload byte. Needs Python 3.14+
(compression.zstd), no packages. Both sides use libzstd.

    python -I scripts/research/transport_diff.py EXE --fuzz 3000
    python -I scripts/research/transport_diff.py EXE --corpus DIR DIR --expect 29
"""

import argparse
import json
import random
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

from compression import zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from legacy_study import ALLOWLIST, CLOCKED, decode, plausible  # noqa: E402
from rofl_16_24 import MAX_CHUNK, MAX_TOTAL, FormatError, envelope, inflate, records  # noqa: E402

TIMEOUT = 60
CLOCK_LIMIT = 4096


def need(ok, kind, offset):
    if not ok:
        raise FormatError(kind, offset)


def expected(data):
    """The report Blood must print, or a FormatError when it must refuse."""
    start, end, build, meta = envelope(data)
    report = dict(schemaVersion=1, format=2, version=build, transport="unverified", events="unsupported", counts=None)
    if build not in ALLOWLIST:
        return report
    lead, frame = ALLOWLIST[build]
    clocked = frame == CLOCKED
    chunks, blocks = [0] * 4, [0] * 4
    frames = inflated = payload = 0
    for r in records(data, start, end, lead):
        need(r.tag in (1, 2, 3, 4) and r.lead in (None, 4), "stream or lead", r.offset)
        chunks[r.tag - 1] += 1
        need(r.counter == (chunks[1] if r.tag == 2 else sum(chunks) - chunks[1]), "counter", r.offset)
        inflated += r.ulen
        need(0 < r.ulen <= MAX_CHUNK and inflated <= MAX_TOTAL, "limit", r.offset)
        need(not r.clen or (r.clen > 4 and r.body[4] in (0x20, 0x60, 0xA0)), "descriptor", r.offset)
        frames += r.clen > 0
        body = inflate(r)
        need(plausible(body, clocked), "block values", r.offset)
        for _, _, time, clock, _, _, _, length in decode(body, clocked):
            need(not clocked or (time < CLOCK_LIMIT and 0 <= clock < CLOCK_LIMIT), "clock range", r.offset)
            blocks[r.tag - 1] += 1
            payload += length
    need((sum(chunks) - chunks[1], chunks[1]) == (meta.get("lastGameChunkId"), meta.get("lastKeyFrameId")), "total", end)
    report["transport"] = "ok"
    report["counts"] = dict(chunks=sum(chunks), frames=frames, blocks=sum(blocks), inflatedBytes=inflated,
                            payloadBytes=payload, streamChunks=chunks, streamBlocks=blocks)
    return report


def compare(exe, path, data):
    """Return (agrees, report or None)."""
    try:
        want = expected(data)
    except FormatError:
        want = None
    p = subprocess.run([exe, "transport", path], capture_output=True, timeout=TIMEOUT)
    if p.returncode == 0 and not p.stderr:
        return json.loads(p.stdout) == want, want
    return want is None and p.returncode == 1 and not p.stdout and bool(p.stderr), None


def synthetic(blood, seed):
    """One replay with real Zstandard frames, damaged in nine of ten cases."""
    r = random.Random(seed)
    version = r.choice(list(blood.BUILDS))
    lead, clocked = blood.BUILDS[version]
    parts = []
    for counter, stream in ((1, 3), (2, 4), (3, 1), (1, 2)):
        body = b""
        for i in range(r.randint(1, 4)):
            time = i + r.randrange(1000) / 1000
            body += blood.block(time, time + 20 if clocked else None, r.randbytes(r.choice((0, 3, 60, 300))))
            if r.random() < 0.5:
                step = r.randrange(200)
                clock = blood.pack("<f", time + step / 1000 + 20) if clocked else b""
                body += b"\xf1" + bytes([step]) + clock + b"\x02" + r.randbytes(3)
        parts.append(bytearray(blood.raw(counter, body, lead) if stream == 4
                               else blood.record(counter, stream, body, lead, zstd.compress(body))))
    if r.random() < 0.9:
        for _ in range(r.randint(1, 2)):
            x = r.choice(parts)
            # Favour headers, descriptors and first fields over opaque payload.
            at = r.choice((r.randrange(min(60, len(x))), r.randrange(len(x))))
            match r.randrange(4):
                case 0:
                    x[at] ^= 1 << r.randrange(8)
                case 1:
                    x[at] = r.randrange(256)
                case 2:
                    del x[at]
                case 3:
                    x.insert(at, r.randrange(256))
    return blood.make(records=b"".join(parts), version=version, **blood.IDS)


def fuzz(exe, count, first):
    # The process tests hold the replay builder. They take the executable
    # from argv when loaded and have no .py suffix.
    sys.argv[1:] = [str(exe)]
    loader = SourceFileLoader("test_blood", str(HERE.parent / "test-blood"))
    blood = module_from_spec(spec_from_loader("test_blood", loader))
    loader.exec_module(blood)
    with tempfile.TemporaryDirectory(prefix="transport-diff-") as folder:

        def one(seed):
            path = Path(folder) / f"{seed}.rofl"
            data = synthetic(blood, seed)
            path.write_bytes(data)
            agrees, report = compare(exe, path, data)
            path.unlink()
            return seed, agrees, report is not None

        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(one, range(first, first + count)))
    accepted = sum(ok for _, _, ok in results)
    failures = [{"seed": seed} for seed, agrees, _ in results if not agrees]
    print(json.dumps(dict(cases=count, firstSeed=first, accepted=accepted, refused=count - accepted, failures=failures)))
    # Both outcomes must occur, or the comparison proves nothing.
    return bool(failures) or not 0 < accepted < count


def corpus(exe, folders, expect):
    paths = sorted(p for d in folders for p in d.iterdir() if p.suffix.lower() == ".rofl" and p.is_file())
    totals, builds, failures = Counter(), Counter(), []
    with ThreadPoolExecutor(4) as pool:
        jobs = pool.map(lambda p: compare(exe, p, p.read_bytes()), paths)
        for ordinal, (agrees, report) in enumerate(jobs, 1):
            if not agrees:
                failures.append({"replay": ordinal})
            elif report is None:
                totals["refused by both"] += 1
            else:
                totals[report["transport"]] += 1
                builds[report["version"]] += 1
                for name in ("chunks", "frames", "blocks", "inflatedBytes", "payloadBytes"):
                    totals[name] += (report["counts"] or {}).get(name, 0)
    print(json.dumps(dict(replays=len(paths), totals=totals, builds=dict(sorted(builds.items())), failures=failures), indent=2))
    return bool(failures) or len(paths) != expect


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("exe", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fuzz", type=int, metavar="CASES")
    mode.add_argument("--corpus", type=Path, nargs="+", metavar="DIR")
    parser.add_argument("--first-seed", type=int, default=0)
    parser.add_argument("--expect", type=int, help="number of replays required in corpus mode")
    args = parser.parse_args()
    exe = args.exe.resolve()
    try:
        if args.corpus:
            return corpus(exe, args.corpus, args.expect)
        return fuzz(exe, args.fuzz, args.first_seed)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        # These messages can hold paths.
        return f"Comparison aborted ({type(error).__name__})"


if __name__ == "__main__":
    sys.exit(main())
