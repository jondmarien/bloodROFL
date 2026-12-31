"""Offline correctness gate. Manifest and transient smoke input stay private."""
from collections import Counter
from compression import zstd
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from struct import unpack_from
import subprocess
import sys
from tempfile import TemporaryDirectory


def require(ok):
    if not ok:
        raise ValueError("mismatch")


def encode(rows):
    return (json.dumps(rows, separators=(",", ":")) + "\n").encode()


def version_key(row):
    return tuple(map(int, row["version"].split("."))), row["sha256"]


def groups(rows):
    passed = sorted((r for r in rows if r["status"] == "pass"), key=version_key)
    require(len(passed) == 14)
    for i, row in enumerate(passed, 1):
        yield f"single-{i:02}", [row]
    yield "batch-a", passed[:7]
    yield "batch-b", passed[7:]


def blocks(body):
    # Independent length-only walk. No packet or payload interpretation.
    p = count = payload = 0
    while p < len(body):
        marker = body[p]
        p += 2 if marker & 128 else 5
        if marker & 16:
            n = body[p]
            p += 1
        else:
            n, = unpack_from("<I", body, p)
            p += 4
        p += (0 if marker & 64 else 2) + (1 if marker & 32 else 4) + n
        payload += n
        count += 1
    require(p == len(body))
    return count, payload


def independent(data):
    end = len(data) - 260 - int.from_bytes(data[-4:], "little")
    cursor = 15 + data[14]
    records = []
    # Complete the chunk boundary check first, including unknown streams.
    while cursor < end:
        if cursor + 17 > end:
            return None
        tag = data[cursor + 8]
        size, compressed = unpack_from("<II", data, cursor + 9)
        cursor += 17
        if cursor + (compressed or size) > end:
            return None
        records.append((tag, cursor, size, compressed))
        require(len(records) <= 65536)
        cursor += compressed or size
    require(cursor == end)
    tags = Counter(tag for tag, *_ in records)
    require(set(tags) == {1, 2, 3, 4})
    result = dict(fileBytes=len(data), chunks=len(records), gameChunks=tags[1],
                  keyframes=tags[2], starts=tags[3], sentinels=tags[4],
                  compressedBytes=0, inflatedBytes=0, blocks=0, payloadBytes=0)
    for tag, start, size, length in records:
        if tag != 1:
            continue
        require(0 < size <= 64 << 20 and length >= 5)
        result["inflatedBytes"] += size
        require(result["inflatedBytes"] <= 1 << 30)
        frame = data[start:start+length]
        require(frame[4] in (0x60, 0xa0) and zstd.get_frame_info(frame).decompressed_size == size)
        decoder = zstd.ZstdDecompressor()
        body = decoder.decompress(frame, size + 1)
        require(decoder.eof and not decoder.unused_data and len(body) == size)
        n, payload = blocks(body)
        result["compressedBytes"] += length
        result["blocks"] += n
        result["payloadBytes"] += payload
    return result


def smoke_check(smoke, parent, data, counts):
    # The unchanged upstream test only takes a directory. Give it one copy
    # at a time, never linking to or modifying the original.
    with TemporaryDirectory(dir=parent) as scratch:
        (Path(scratch) / "sample.rofl").write_bytes(data)
        env = dict(os.environ, ROFL_X_SAMPLES_DIR=scratch, RUST_TEST_THREADS="1",
                   RAYON_NUM_THREADS="1")
        p = subprocess.run([smoke, "--exact", "walks_every_replay_cleanly", "--nocapture"],
                           capture_output=True, timeout=15, env=env)
        text = p.stdout + p.stderr
        if counts is None:
            require(p.returncode == 101 and b"chunk walk" in text)
        else:
            match = re.search(rb"transport smoke: 1 replays, (\d+) chunks, (\d+) blocks, 0 errors", text)
            require(p.returncode == 0 and match and tuple(map(int, match.groups())) ==
                    (counts["chunks"], counts["blocks"]))


def verify(exe, root, rows):
    for _, group in groups(rows):
        p = subprocess.run([exe, "verify", *(root / r["name"] for r in group)],
                           capture_output=True, timeout=15)
        require(p.returncode == 0 and not p.stderr and
                p.stdout == encode([r["counts"] for r in group]))


def main(directory, reference, smoke, exe, output):
    require(not output.exists() and not output.resolve().is_relative_to(directory.resolve()))
    prior = json.loads(reference.read_text(encoding="utf-8-sig"))
    lookup = {row["sha256"].lower(): row for row in prior}
    paths = sorted(directory.glob("*.rofl"))
    require(len(paths) == len(lookup) == len(prior) == 22)
    rows = []
    for path in paths:
        require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 256 << 20)
        data = path.read_bytes()
        digest = sha256(data).hexdigest()
        old = lookup.pop(digest)
        fmt = int.from_bytes(data[4:6], "little")
        require(data[:4] == b"RIOT" and fmt == old["format"] and len(data) == old["size"])
        row = dict(name=path.name, sha256=digest, size=len(data), format=fmt)
        if fmt == 0:
            row.update(status="outside", version=old.get("version"), counts=None)
        else:
            version = data[15:15+data[14]].decode("ascii")
            require(fmt == 2 and version == old["version"])
            counts = independent(data)
            status = "pass" if counts else "chunk walk"
            require(old["status"] == status)
            if counts:
                require(old["game_blocks"] == counts["blocks"] and old["chunks"] == counts["chunks"])
            else:
                p = subprocess.run([exe, "verify", path], capture_output=True, timeout=15)
                require(p.returncode == 1 and not p.stdout and p.stderr.strip() == b"stream")
            smoke_check(smoke, output.parent, data, counts)
            row.update(status=status, version=version, counts=counts)
        rows.append(row)
    require(not lookup and Counter(r["status"] for r in rows) ==
            {"pass": 14, "outside": 4, "chunk walk": 4})
    verify(exe, directory, rows)
    total = Counter()
    for r in rows:
        if r["counts"]:
            total.update(r["counts"])
    require(total["chunks"] == 1428 and total["blocks"] == 20071224)
    with output.open("x", encoding="utf-8") as out:
        json.dump(dict(files=rows, totals=total, comparatorSha256=sha256(exe.read_bytes()).hexdigest(),
                       smokeSha256=sha256(smoke.read_bytes()).hexdigest()), out, indent=2)
    print("14 passed, 4 chunk failures, 4 outside scope")
    print(dict(total))


if __name__ == "__main__":
    try:
        main(*map(Path, sys.argv[1:]))
    except Exception as error:
        tb = error.__traceback__
        lines = []
        while tb:
            lines.append(tb.tb_lineno)
            tb = tb.tb_next
        sys.exit(f"Private gate aborted ({type(error).__name__}, lines {lines})")
