"""Offline transport and block-framing study across ROFL2 builds.

For each replay the layout is found from the bytes, by trying every
leading-byte rule and every framing from rofl_16_24.py, and only then compared
with ALLOWLIST. Prints one JSON object grouped by build and exits non-zero on
any failure. It never prints a file name, metadata value, packet id, entity id
or payload byte. Needs Python 3.14+ (compression.zstd), no packages.

    python -I scripts/research/legacy_study.py $env:ROFL_LEGACY_DIR --expect 22

Findings: docs/research/legacy-builds.md
"""

import argparse
import json
import math
import re
import struct
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rofl_16_24 import (  # noqa: E402
    CLOCK_TOLERANCE,
    F4,
    FRAMINGS,
    MAX_FILE,
    MAX_TOTAL,
    SIGNATURE,
    U2,
    U4,
    ZSTD_MAGIC,
    FormatError,
    consume,
    envelope,
    inflate,
    records,
    spread,
    walk_outcome,
)

LEADS = ("never", "always", "counted", "compressed")
PLAIN, CLOCKED = ("never", "t"), ("always", "tx")

# Layout is (leading-byte rule, block framing).
A = ("never", PLAIN)
B = ("always", PLAIN)
C = ("always", CLOCKED)
NAMES = {A: "A", B: "B", C: "C"}
ALLOWLIST = {
    "15.15.701.6241": A,
    "15.18.710.2811": A,
    "15.19.714.7225": A,
    "15.19.715.1836": A,
    "15.23.728.3286": A,
    "16.8.764.3737": A,
    "16.13.791.5903": A,
    "16.14.794.5912": A,
    "16.14.794.9266": A,
    "16.18.817.5716": A,
    "16.21.834.2754": B,
    "16.24.845.1217": C,
    "16.24.846.9498": C,
}

F4_ROUND = struct.Struct("<f")
F32_MILLI = F4_ROUND.unpack(F4_ROUND.pack(0.001))[0]


def round32(value):
    return F4_ROUND.unpack(F4_ROUND.pack(value))[0]


def decode(body, clocked):
    """Yield (offset, marker, time, clock, packet, param, payload start, length).

    `clock` is None when the layout has none. Bounds are strict. Values are not
    judged here, so the caller can count what it finds.
    """
    at, size = 0, len(body)
    base = 0.0
    millis = packet = param = 0
    clock = None
    while at < size:
        offset = at
        marker = body[at]
        at += 1
        try:
            if marker & 0x80:
                millis += body[at]
                at += 1
            else:
                (base,), millis = F4(body, at), 0
                at += 4
            if clocked:
                (clock,) = F4(body, at)
                at += 4
            if marker & 0x10:
                length = body[at]
                at += 1
            else:
                (length,) = U4(body, at)
                at += 4
            if not marker & 0x40:
                (packet,) = U2(body, at)
                at += 2
            if marker & 0x20:
                param = (param + (body[at] ^ 0x80) - 0x80) & 0xFFFFFFFF
                at += 1
            else:
                (param,) = U4(body, at)
                at += 4
        except (struct.error, IndexError):
            raise FormatError("block header", offset) from None
        if length > size - at:
            raise FormatError("block payload", offset)
        yield offset, marker, base + millis * 0.001, clock, packet, param, at, length
        at += length


def plausible(body, clocked):
    """The value rules an adapter can add to exact consumption of one chunk.

    The clock offset is compared with the first block of the same chunk only.
    """
    last = 0.0
    for offset, m, time, clock, *_ in decode(body, clocked):
        if m & 0x0F not in (1, 2, 3) or (offset == 0 and m & 0xF0) or not last <= time < math.inf:
            return False
        if clocked:
            if offset == 0:
                first = clock - time
            if not abs(clock - time - first) <= CLOCK_TOLERANCE:
                return False
        last = time
    return True


def study(path):
    """Return (build, facts or failure text). Never includes the path."""
    build = "unidentified"
    try:
        if path.stat().st_size > MAX_FILE:
            raise FormatError("limit", 0)
        data = path.read_bytes()
        if data[:4] == b"RIOT" and data[4:6] == b"\0\0":
            found = set(re.findall(rb'"gameVersion"\s*:\s*"([0-9.]{3,24})"', data))
            if len(found) != 1:
                raise FormatError("format 0 without one gameVersion", 4)
            return found.pop().decode(), None
        start, end, build, meta = envelope(data)
        return build, facts(data, start, end, build, meta)
    except FormatError as error:
        return build, str(error)
    except OSError:
        return build, "io"


def facts(data, start, end, build, meta):
    if not all(type(meta.get(k)) is int for k in ("gameLength", "lastGameChunkId", "lastKeyFrameId")):
        raise FormatError("metadata field", end + SIGNATURE)
    count, span = Counter(), {}

    def note(name, value):
        span[name] = spread(span.get(name), value)

    # 1. Which leading-byte rule reads every record?
    outcomes = {lead: walk_outcome(data, start, end, lead, inflate) for lead in LEADS}
    fitting = [lead for lead in LEADS if outcomes[lead] == "ok"]
    if len(fitting) != 1:
        raise FormatError("leading byte undecided", start)
    lead = fitting[0]
    seen = list(records(data, start, end, lead))
    if sum(r.ulen for r in seen) > MAX_TOTAL:
        raise FormatError("limit", start)
    bodies = [inflate(r) for r in seen]

    # 2. Which framing consumes every chunk that holds more than one block?
    walked = [{key: consume(body, table) for key, table in FRAMINGS.items()} for body in bodies]
    many = [i for i, w in enumerate(walked) if max(filter(None, w.values()), default=0) > 1]
    hits = Counter(key for i in many for key, n in walked[i].items() if n is not None)
    fitting = [key for key in FRAMINGS if hits[key] == len(many)]
    if len(fitting) != 1 or fitting[0] not in (PLAIN, CLOCKED):
        raise FormatError("framing undecided", start)
    frame = fitting[0]
    count["chunks with many blocks"] = len(many)
    count["chunks consumed by the best rival framing"] = max(n for k, n in hits.items() if k != frame) if len(hits) > 1 else 0

    # 3. Negative controls. Each one should fail.
    lengths = lambda record: None  # noqa: E731
    shifted = [
        walk_outcome(data, start + a, end + b, lead, lengths) == "ok"
        for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1))
    ]
    count["control: record walk with a bound moved one byte, tried"] = 4
    count["control: record walk with a bound moved one byte, accepted"] = sum(shifted)
    for i in many:
        body, half = bodies[i], len(bodies[i]) // 2
        for name, bad in (
            ("first byte removed", body[1:]),
            ("middle byte removed", body[:half] + body[half + 1 :]),
            ("middle byte doubled", body[: half + 1] + body[half:]),
            ("last byte removed", body[:-1]),
        ):
            accepted = consume(bad, FRAMINGS[frame]) is not None
            count[f"control: {name}, accepted"] += accepted
            count[f"control: {name}, accepted with plausible values"] += accepted and plausible(bad, frame == CLOCKED)

    # 4. Decode every block with a separate reader and test what lengths cannot.
    explicit, signed, unsigned = set(), Counter(), Counter()
    packets, packets_swapped, nibbles = set(), set(), {}
    final_time = 0.0
    shared = None
    for r, body, walk in zip(seen, bodies, walked):
        n = 0
        last_time = last_clock = -1.0
        swapped = param_unsigned = 0
        late = drift = 0.0
        f32_breaks = False
        times = set()
        for offset, m, time, clock, packet, param, at, length in decode(body, frame == CLOCKED):
            n += 1
            if clock is not None:
                gap = clock - time
                raw = body[offset + 5] * 0.001 if m & 0x80 else F4(body, offset + 5)[0]
                late = late + raw if m & 0x80 else raw
                if n == 1:
                    first = gap
                count["clock offset breaks"] += abs(gap - first) > CLOCK_TOLERANCE
                if r.tag == 3:
                    count["stream 3 blocks with time or clock not 0"] += time != 0 or clock != 0
                else:
                    shared = gap if shared is None else shared
                    count["blocks off the offset shared by streams 1, 2 and 4"] += (
                        abs(gap - shared) > CLOCK_TOLERANCE
                    )
                note("clock offset drift inside a chunk, ms", (gap - first) * 1000)
                count["clock offset breaks, clock read before time"] += not (
                    abs(F4(body, offset + 1)[0] - late + first) <= CLOCK_TOLERANCE
                )
                count["clock steps backwards"] += clock < last_clock
                last_clock = clock
            if m & 0x80:
                drift = round32(drift + round32(body[offset + 1] * F32_MILLI))
                note("f32 accumulator error, ms", abs(drift - time) * 1000)
                f32_breaks |= clock is not None and abs(clock - drift - first) > CLOCK_TOLERANCE
            else:
                drift = time
                if n > 1:
                    count["absolute time after first block"] += 1
                    count["absolute time after first block, at 0 or after 255 ms"] += (
                        time == 0 or time - last_time > 0.255
                    )
            if not m & 0x40:
                swapped = U2(body, at - 2)[0]
            packets.add(packet)
            packets_swapped.add(swapped)
            if m & 0x20:
                step = body[at - 1]
                param_unsigned = (param_unsigned + step) & 0xFFFFFFFF
                if step > 127:
                    signed[param] += 1
                    unsigned[param_unsigned] += 1
            else:
                param_unsigned = param
                explicit.add(param)
            nibbles.setdefault(packet, set()).add(m & 0x0F)
            count[f"blocks with low nibble {m & 0x0F}"] += 1
            count["first blocks with a size bit set"] += n == 1 and m & 0xF0 > 0
            count["time steps backwards"] += time < last_time
            count["u32 length under 256, later block"] += n > 1 and not m & 0x10 and length < 256
            last_time = time
            if len(times) < 2:
                times.add(time)
        if n != walk[frame]:
            raise FormatError("readers disagree", r.offset)
        final_time = max(final_time, last_time)
        count["chunks the clock rule would reject with f32 time"] += f32_breaks
        count["blocks"] += n
        count[f"blocks in stream {r.tag}"] += n
        count[f"records in stream {r.tag}"] += 1
        count["keyframes with more than one time"] += r.tag == 2 and len(times) != 1

    count["records"] = len(seen)
    count["zstd frames"] = sum(r.clen > 0 for r in seen)
    count["zstd frames with a checksum"] = sum(r.clen > 0 and r.body[4] >> 2 & 1 for r in seen)
    note("last time minus gameLength, ms", final_time * 1000 - meta["gameLength"])
    note("distinct packets", len(packets))
    note("distinct packets, param read before packet", len(packets_swapped))
    note("highest slot", seen[-1].slot)
    for name, landed in (("signed", signed), ("unsigned", unsigned)):
        count[f"param steps over 127 landing on a stored id, {name}"] = sum(
            n for param, n in landed.items() if param in explicit
        )
    count["param steps over 127"] = signed.total()

    magic, at = set(), data.find(ZSTD_MAGIC, start, end)
    while at >= 0:
        magic.add(at)
        at = data.find(ZSTD_MAGIC, at + 1, end)
    header = 17 + (lead == "always")
    checks = {
        "layout equals allowlist": ALLOWLIST.get(build) == (lead, frame),
        "leading byte absent or 4": {r.lead for r in seen} == ({4} if lead == "always" else {None}),
        "zstd magic scan equals length walk": magic == {r.offset + header for r in seen if r.clen},
        "records equal lastGameChunkId + lastKeyFrameId": len(seen)
        == meta["lastGameChunkId"] + meta["lastKeyFrameId"],
        "streams 3, 4, 1 share counter 1..lastGameChunkId": [r.counter for r in seen if r.tag != 2]
        == list(range(1, meta["lastGameChunkId"] + 1)),
        "stream 2 counter 1..lastKeyFrameId": [r.counter for r in seen if r.tag == 2]
        == list(range(1, meta["lastKeyFrameId"] + 1)),
        "stream order starts 3, 4 and then only 1, 2": [r.tag for r in seen[:2]] == [3, 4]
        and {r.tag for r in seen[2:]} == {1, 2},
        "slots never decrease": all(a.slot <= b.slot for a, b in zip(seen, seen[1:])),
        "only stream 4 is raw, one full header plus 2 bytes": [(r.tag, r.ulen) for r in seen if not r.clen]
        == [(4, FRAMINGS[frame][0][1] + 2)],
        "low nibble is 1, 2 or 3 and fixed per packet": all(
            len(v) == 1 and v <= {1, 2, 3} for v in nibbles.values()
        ),
        "first block of each chunk stores every field": not count["first blocks with a size bit set"],
        "time never runs backwards": not count["time steps backwards"],
        "one time per keyframe": not count["keyframes with more than one time"],
        "record controls all rejected": not any(shifted),
    }
    if frame == CLOCKED:
        checks |= {
            "clock offset fixed inside each chunk": not count["clock offset breaks"],
            "stream 3 time and clock are 0": not count["stream 3 blocks with time or clock not 0"],
            "streams 1, 2 and 4 share one clock offset": not count[
                "blocks off the offset shared by streams 1, 2 and 4"
            ],
        }
    return {
        "layout": NAMES[lead, frame],
        "rejected leads": {k: v for k, v in outcomes.items() if v != "ok"},
        "checks": checks,
        "count": count,
        "span": span,
    }


def merge(results):
    """Group by build. Only failures carry an ordinal, and nothing else does."""
    builds, outside, failures = {}, Counter(), []
    for ordinal, (build, value) in enumerate(results, 1):
        if value is None:
            outside[build] += 1
            continue
        if isinstance(value, str):
            failures.append({"replay": ordinal, "error": value})
            continue
        into = builds.setdefault(
            build, {"replays": 0, "layouts": Counter(), "checks passed": Counter(), "rejected leads": {}, "counts": Counter(), "ranges": {}}
        )
        into["replays"] += 1
        into["layouts"][value["layout"]] += 1
        into["counts"].update(value["count"])
        for name, passed in value["checks"].items():
            into["checks passed"][name] += passed
            if not passed:
                failures.append({"replay": ordinal, "error": name})
        for lead, outcome in value["rejected leads"].items():
            into["rejected leads"].setdefault(lead, Counter())[outcome] += 1
        for name, (low, high) in value["span"].items():
            low, high = round(low, 3), round(high, 3)
            into["ranges"][name] = spread(spread(into["ranges"].get(name), low), high)
    totals = Counter()
    for into in builds.values():
        totals.update(into["counts"])
        into["counts"] = dict(sorted(into["counts"].items()))
    return {
        "replays": len(results),
        "failures": failures,
        "format 0, outside scope": dict(outside),
        "builds": builds,
        "totals": dict(sorted(totals.items())),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expect", type=int, required=True, help="number of replays required")
    parser.add_argument("--jobs", type=int, default=8)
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
