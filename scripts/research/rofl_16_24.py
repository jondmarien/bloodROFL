"""Offline transport and block-framing study for 16.24 ROFL2 replays.

Reads .rofl files, prints one aggregate JSON object and exits non-zero if any
replay misses the strict layout. It never prints a file name, metadata value,
packet id, entity id or payload byte. Failures carry a kind, a byte offset and
the ordinal of the replay. Needs Python 3.14+ (compression.zstd), no packages.

    python -I scripts/research/rofl_16_24.py FIXTURE_DIR --expect 7

Findings and the adapter proposal: docs/research/16.24.md
"""

import argparse
import json
import math
import struct
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path
from typing import NamedTuple

from compression import zstd

VERSION = "16.24.846.9498"
LEAD = 4
TAGS = (1, 2, 3, 4)
SIGNATURE = 256
MAX_FILE = 256 << 20
MAX_FOOTER = 4 << 20
MAX_CHUNK = 64 << 20
MAX_TOTAL = 1 << 30
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
# How far clock - time may move inside one chunk, in seconds. It covers the 1 ms
# time step plus f32 rounding while the clock is below 8192 s, and it needs time
# summed exactly. It says nothing across chunks: stream 3 has its own offset.
CLOCK_TOLERANCE = 0.002

U2 = struct.Struct("<H").unpack_from
U4 = struct.Struct("<I").unpack_from
F4 = struct.Struct("<f").unpack_from
F4_ROUND = struct.Struct("<f")


class FormatError(Exception):
    """A typed failure. `offset` is absolute in the buffer being read."""

    def __init__(self, kind, offset):
        super().__init__(f"{kind} at {offset}")
        self.kind = kind
        self.offset = offset


class Record(NamedTuple):
    offset: int
    counter: int
    slot: int
    tag: int
    ulen: int
    clen: int
    lead: int | None
    body: bytes


class Block(NamedTuple):
    offset: int
    marker: int
    time: float
    clock: float
    packet: int
    param: int
    start: int
    length: int


# --- strict reference reader -------------------------------------------------


def envelope(data):
    """Return (chunks start, chunks end, version, metadata)."""
    size = len(data)
    if size > MAX_FILE:
        raise FormatError("limit", 0)
    if size < 15:
        raise FormatError("short", size)
    if data[:4] != b"RIOT":
        raise FormatError("magic", 0)
    if U2(data, 4)[0] != 2:
        raise FormatError("format", 4)
    start = 15 + data[14]
    if start + SIGNATURE + 4 > size:
        raise FormatError("short", size)
    version = data[15:start]
    parts = version.split(b".")
    if len(parts) < 2 or not all(p.isdigit() for p in parts):
        raise FormatError("version", 15)
    footer = U4(data, size - 4)[0]
    if footer > MAX_FOOTER:
        raise FormatError("limit", size - 4)
    end = size - 4 - footer - SIGNATURE
    if end < start:
        raise FormatError("overlap", size - 4)
    try:
        meta = json.loads(data[size - 4 - footer : size - 4].decode("utf-8"))
    except (ValueError, RecursionError):
        raise FormatError("metadata", size - 4 - footer) from None
    if not isinstance(meta, dict):
        raise FormatError("metadata", size - 4 - footer)
    return start, end, version.decode("ascii"), meta


def records(data, start, end, lead="always"):
    """Walk chunk records. `lead` picks the leading-byte hypothesis:

    never       legacy 17-byte header
    always      one extra byte after the header, outside both lengths (16.24)
    counted     one extra byte, inside compressed_len
    compressed  one extra byte, only when compressed_len is not zero
    """
    at = start
    while at < end:
        if end - at < 17:
            raise FormatError("record header", at)
        counter, slot, tag, ulen, clen = struct.unpack_from("<IIBII", data, at)
        has_lead = lead != "never" and (clen > 0 or lead != "compressed")
        body = at + 17 + has_lead
        length = clen or ulen
        if lead == "counted":
            length -= 1
        if length < 0 or body > end or length > end - body:
            raise FormatError("record body", at)
        value = data[at + 17] if has_lead else None
        yield Record(at, counter, slot, tag, ulen, clen, value, data[body : body + length])
        at = body + length


def inflate(rec):
    """Return the exact body of a record, never more than its stated length."""
    if rec.ulen > MAX_CHUNK:
        raise FormatError("limit", rec.offset)
    if rec.clen == 0:
        return rec.body
    try:
        if zstd.get_frame_info(rec.body).decompressed_size != rec.ulen:
            raise FormatError("frame size", rec.offset)
        decoder = zstd.ZstdDecompressor()
        out = decoder.decompress(rec.body, max_length=rec.ulen + 1)
    except zstd.ZstdError:
        raise FormatError("zstd", rec.offset) from None
    if len(out) != rec.ulen or not decoder.eof:
        raise FormatError("inflated size", rec.offset)
    if decoder.unused_data:
        raise FormatError("frame trailer", rec.offset)
    return out


def blocks(body):
    """Decode 16.24 blocks: marker, time, clock, length, packet, param, payload."""
    at, size = 0, len(body)
    base, millis, packet, param = 0.0, 0, 0, 0
    while at < size:
        offset = at
        marker = body[at]
        if marker & 0x0F not in (1, 2, 3):
            raise FormatError("marker", offset)
        if offset == 0 and marker & 0xF0:
            raise FormatError("relative first block", offset)
        at += 1
        try:
            if marker & 0x80:
                millis += body[at]
                at += 1
            else:
                base, millis = F4(body, at)[0], 0
                at += 4
            clock = F4(body, at)[0]
            at += 4
            if marker & 0x10:
                length = body[at]
                at += 1
            else:
                length = U4(body, at)[0]
                at += 4
            if not marker & 0x40:
                packet = U2(body, at)[0]
                at += 2
            if marker & 0x20:
                step = body[at]
                param = (param + step - (step > 127) * 256) & 0xFFFFFFFF
                at += 1
            else:
                param = U4(body, at)[0]
                at += 4
        except (struct.error, IndexError):
            raise FormatError("block header", offset) from None
        time = base + millis * 0.001
        if not (0 <= time < math.inf and 0 <= clock < math.inf):
            raise FormatError("block time", offset)
        if length > size - at:
            raise FormatError("block payload", offset)
        yield Block(offset, marker, time, clock, packet, param, at, length)
        at += length


# --- framing hypotheses ------------------------------------------------------

PRESENCE = {
    "never": lambda m: False,
    "always": lambda m: True,
    "iff bit 0x01": lambda m: m & 1,
    "iff bit 0x02": lambda m: m & 2,
    "iff absolute time": lambda m: not m & 0x80,
}


def framing(present, before):
    """Per-marker (length offset, header size).

    Only the set of fields stored before `length` can change where a walk
    lands, so their order does not matter here. t=time, x=extra f32, p=packet,
    a=param.
    """
    table = []
    for m in range(256):
        width = {
            "t": 1 if m & 0x80 else 4,
            "x": 4 if PRESENCE[present](m) else 0,
            "p": 0 if m & 0x40 else 2,
            "a": 1 if m & 0x20 else 4,
        }
        length_width = 1 if m & 0x10 else 4
        table.append((1 + sum(width[f] for f in before), 1 + sum(width.values()) + length_width))
    return table


FRAMINGS = {
    (present, "".join(before)): framing(present, before)
    for present in PRESENCE
    for n in range(5)
    for before in combinations("txpa" if present != "never" else "tpa", n)
}


def consume(body, table):
    """Blocks walked if `table` lands exactly on the end of `body`, else None."""
    at, size, count = 0, len(body), 0
    try:
        while at < size:
            marker = body[at]
            length_at, header = table[marker]
            length_at += at
            at += header + (body[length_at] if marker & 0x10 else U4(body, length_at)[0])
            count += 1
    except (struct.error, IndexError):
        return None
    return count if at == size else None


# --- study -------------------------------------------------------------------


def walk_outcome(data, start, end, lead, read):
    """Name the first failure of a leading-byte hypothesis, or 'ok'."""
    index = 0
    try:
        for rec in records(data, start, end, lead):
            read(rec)
            index += 1
    except FormatError as error:
        return f"{error.kind}, record {index}"
    return "ok"


def spread(old, value):
    return (value, value) if old is None else (min(old[0], value), max(old[1], value))


def read(path):
    """The bytes of a replay. As with `ask`, an error does not show the path."""
    try:
        return path.read_bytes()
    except OSError as error:
        sys.exit(f"cannot read a replay: {type(error).__name__}")


def ask(exe, command, path, timeout=60):
    """What a rofl.exe command prints as JSON. An error does not show the path, because its name holds the match id."""
    try:
        done = subprocess.run([Path(exe).resolve(), command, path], capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        sys.exit(f"rofl.exe {command} did not finish: {type(e).__name__}")
    if done.returncode:
        sys.exit(f"rofl.exe {command} failed: {done.stderr.decode(errors='replace').strip()}")
    return json.loads(done.stdout)


def study(path):
    """Return ('ok', facts) or ('failed', kind). Never includes the path."""
    try:
        size = path.stat().st_size
        if size > MAX_FILE:
            raise FormatError("limit", 0)
        return "ok", facts(path.read_bytes())
    except FormatError as error:
        return "failed", str(error)
    except OSError:
        return "failed", "io"


def facts(data):
    start, end, version, meta = envelope(data)
    if version != VERSION:
        raise FormatError("unsupported version", 15)
    if not all(type(meta.get(k)) is int for k in ("gameLength", "lastGameChunkId", "lastKeyFrameId")):
        raise FormatError("metadata field", end + SIGNATURE)

    count = Counter()
    span = {}

    def note(name, value):
        span[name] = spread(span.get(name), value)

    leads = {
        f"{lead}, {how}": walk_outcome(data, start, end, lead, read)
        for lead in ("never", "always", "counted", "compressed")
        for how, read in (("lengths only", lambda rec: None), ("inflating", inflate))
    }

    seen = []
    frames = set()
    total = 0
    framings = Counter()
    explicit, signed, unsigned = set(), Counter(), Counter()
    packets, swapped_packets, channel = set(), set(), {}
    offset = None
    final_time = 0.0

    for rec in records(data, start, end):
        if rec.lead != LEAD or rec.tag not in TAGS:
            raise FormatError("record tag", rec.offset)
        body = inflate(rec)
        total += len(body)
        if total > MAX_TOTAL:
            raise FormatError("limit", rec.offset)
        seen.append(rec._replace(body=b""))
        count["records"] += 1
        count[f"records in stream {rec.tag}"] += 1
        if rec.clen:
            frames.add(rec.offset + 18)
            count["zstd frames exact"] += 1
            # Frame descriptor: bit 5 single segment, bit 2 checksum, bits 0-1 dictionary.
            count["frames single segment"] += rec.body[4] >> 5 & 1
            count["frames with checksum"] += rec.body[4] >> 2 & 1
            count["frames with dictionary"] += rec.body[4] & 3 > 0
            note("compressed bytes", rec.clen)
        note("inflated bytes", rec.ulen)
        note("highest slot", rec.slot)

        n = 0
        first = None
        last_time = last_clock = -1.0
        times = set()
        packet_swapped = param_unsigned = 0
        time_swapped = drift32 = 0.0
        f32_breaks = False
        for b in blocks(body):
            n += 1
            m = b.marker
            gap = b.clock - b.time
            if first is None:
                first = gap
                first_swapped = -gap
            note("clock offset drift inside a chunk, ms", (gap - first) * 1000)
            if rec.tag == 3:
                count["stream 3 blocks with time or clock not 0"] += b.time != 0 or b.clock != 0
            else:
                offset = gap if offset is None else offset
                count["blocks off the offset shared by streams 1, 2 and 4"] += (
                    abs(gap - offset) > CLOCK_TOLERANCE
                )

            # Same bytes, extra f32 read before time instead of after it.
            at = b.offset + 1
            late = body[at + 4] * 0.001 if m & 0x80 else F4(body, at + 4)[0]
            time_swapped = time_swapped + late if m & 0x80 else late
            wrong = F4(body, at)[0] - time_swapped - first_swapped
            count["clock breaks, clock after time"] += abs(gap - first) > CLOCK_TOLERANCE
            count["clock breaks, clock before time"] += not abs(wrong) <= CLOCK_TOLERANCE

            # Same bytes, param read before packet instead of after it.
            if not m & 0x40:
                packet_swapped = U2(body, b.start - 2)[0]
            packets.add(b.packet)
            swapped_packets.add(packet_swapped)

            # Upstream accumulates an f32 of (delta * 0.001f32).
            if m & 0x80:
                step = F4_ROUND.unpack(F4_ROUND.pack(body[at] * 0.0010000000474974513))[0]
                drift32 = F4_ROUND.unpack(F4_ROUND.pack(drift32 + step))[0]
                note("f32 accumulator error, ms", abs(drift32 - b.time) * 1000)
                f32_breaks |= abs(b.clock - drift32 - first) > CLOCK_TOLERANCE
            else:
                drift32 = b.time

            # A one-byte param step should land on an id also stored in full.
            if m & 0x20:
                step = body[b.start - 1]
                param_unsigned = (param_unsigned + step) & 0xFFFFFFFF
                if step > 127:
                    signed[b.param] += 1
                    unsigned[param_unsigned] += 1
            else:
                param_unsigned = b.param
                explicit.add(b.param)

            channel.setdefault(b.packet, set()).add(m & 3)
            count[f"blocks with low nibble {m & 0x0F}"] += 1
            count["time steps backwards"] += b.time < last_time
            count["clock steps backwards"] += b.clock < last_clock
            if not m & 0x80 and n > 1:
                count["absolute time after first block"] += 1
                count["absolute time after first block, time is 0"] += b.time == 0
                count["absolute time after first block, gap over 255 ms"] += b.time - last_time > 0.255
            if not m & 0x10:
                count["u32 length, first block" if n == 1 else "u32 length, later block"] += 1
                count["u32 length under 256, later block"] += n > 1 and b.length < 256
            last_time, last_clock = b.time, b.clock
            if len(times) < 2:
                times.add(b.time)
            note("payload bytes", b.length)
        count["blocks"] += n
        count[f"blocks in stream {rec.tag}"] += n
        count["chunks with one block"] += n == 1
        count["keyframes with one time"] += rec.tag == 2 and len(times) == 1
        final_time = max(final_time, last_time)
        count["chunks the clock rule would reject with f32 time"] += f32_breaks

        if n > 1:
            count["chunks with many blocks"] += 1
            for key, table in FRAMINGS.items():
                walked = consume(body, table)
                framings[key] += walked is not None
                if key == ("always", "tx") and walked != n:
                    raise FormatError("walkers disagree", rec.offset)

    span["last time minus gameLength, ms"] = (final_time * 1000 - meta["gameLength"],) * 2
    if offset is not None:
        note("clock minus time outside stream 3, s", offset)
    note("records per replay", len(seen))
    note("inflated bytes per replay", total)
    note("distinct packets", len(packets))
    note("distinct packets, param before packet", len(swapped_packets))
    note("highest packet", max(packets))
    for name, landed in (("signed", signed), ("unsigned", unsigned)):
        count[f"param steps over 127, {name}"] += landed.total()
        count[f"param steps over 127 landing on a stored id, {name}"] += sum(
            c for param, c in landed.items() if param in explicit
        )

    # Every frame magic in the region must be one the length walk reached.
    magic, at = set(), data.find(ZSTD_MAGIC, start, end)
    while at >= 0:
        magic.add(at)
        at = data.find(ZSTD_MAGIC, at + 1, end)

    delta = [r for r in seen if r.tag == 1]
    key = [r for r in seen if r.tag == 2]
    checks = {
        # Reaching this point means every strict read above succeeded.
        "strict walk: leading byte 4, exact frames, exact blocks, ends at signature": True,
        "zstd magic scan equals length walk": magic == frames,
        "records equal lastGameChunkId + lastKeyFrameId": len(seen)
        == meta["lastGameChunkId"] + meta["lastKeyFrameId"],
        "stream order starts 3, 4": [r.tag for r in seen[:2]] == [3, 4],
        "streams 3, 4, 1 share counter 1..lastGameChunkId": [
            r.counter for r in seen if r.tag != 2
        ]
        == list(range(1, meta["lastGameChunkId"] + 1)),
        "stream 2 counter 1..lastKeyFrameId": [r.counter for r in key]
        == list(range(1, meta["lastKeyFrameId"] + 1)),
        "slots never decrease": all(a.slot <= b.slot for a, b in zip(seen, seen[1:])),
        "stream 1 slot is counter + 1": all(r.slot == r.counter + 1 for r in delta),
        "stream 2 slot is 2 * counter + 1": all(r.slot == 2 * r.counter + 1 for r in key),
        "each packet keeps one low nibble": all(len(v) == 1 for v in channel.values()),
        "clock offset fixed inside each chunk": not count["clock breaks, clock after time"],
        "stream 3 time and clock are 0": not count["stream 3 blocks with time or clock not 0"],
        "streams 1, 2 and 4 share one clock offset": not count[
            "blocks off the offset shared by streams 1, 2 and 4"
        ],
        "only the sentinel is stored raw": [r.tag for r in seen if not r.clen] == [4],
        "single-block chunks are streams 3 and 4": count["chunks with one block"] == 2,
    }
    return {
        "count": count,
        "span": span,
        "leads": leads,
        "framings": framings,
        "checks": checks,
        "channel": {packet: min(v) for packet, v in channel.items()},
        "opaque": data[4:14],
    }


def merge(results):
    """Fold per-replay facts into one report that identifies no replay."""
    count, framings, checks, span = Counter(), Counter(), Counter(), {}
    leads = {}
    failures = []
    channel = {}
    opaque = set()
    good = 0
    for ordinal, (status, value) in enumerate(results, 1):
        if status != "ok":
            failures.append({"replay": ordinal, "error": value})
            continue
        good += 1
        count.update(value["count"])
        framings.update(value["framings"])
        for name, passed in value["checks"].items():
            checks[name] += passed
            if not passed:
                failures.append({"replay": ordinal, "error": name})
        for name, (low, high) in value["span"].items():
            span[name] = spread(spread(span.get(name), low), high)
        for lead, outcome in value["leads"].items():
            leads.setdefault(lead, Counter())[outcome] += 1
        for packet, nibble in value["channel"].items():
            channel.setdefault(packet, set()).add(nibble)
        opaque.add(value["opaque"])
    many = count["chunks with many blocks"]
    return {
        "version": VERSION,
        "replays": len(results),
        "replays passing": good,
        "failures": failures,
        "checks (replays passing)": dict(checks),
        "leading byte hypotheses (replays)": {k: dict(v) for k, v in leads.items()},
        "framings tried": len(FRAMINGS),
        "framings (multi-block chunks consumed exactly)": {
            f"extra f32 {present}, before length: {before or '-'}": f"{framings[present, before]}/{many}"
            for present, before in FRAMINGS
            if framings[present, before] or (present, before) == ("never", "t")
        },
        "counts": dict(sorted(count.items())),
        "ranges": {k: [round(v, 6) for v in span[k]] for k in sorted(span)},
        "packets by low nibble": dict(Counter(min(v) for v in channel.values())),
        "packets with one low nibble across replays": all(len(v) == 1 for v in channel.values()),
        "distinct values of header bytes 4..14": len(opaque),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expect", type=int, required=True, help="number of replays required")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args(argv)
    paths = sorted(p for p in args.directory.iterdir() if p.suffix == ".rofl" and p.is_file())
    if args.jobs > 1 and len(paths) > 1:
        with ProcessPoolExecutor(min(args.jobs, len(paths))) as pool:
            results = list(pool.map(study, paths))
    else:
        results = [study(p) for p in paths]
    report = merge(results)
    print(json.dumps(report, indent=2))
    return int(bool(report["failures"]) or len(paths) != args.expect)


if __name__ == "__main__":
    sys.exit(main())
