"""Synthetic tests for rofl_16_24.py. No replay data, every value is invented.

    python -I scripts/research/test_rofl_16_24.py
"""

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rofl_16_24 as r  # noqa: E402

from compression import zstd  # noqa: E402

CLOCK = 20.0
PRIVATE = "Invented Name"


def full(time, packet, param, payload, nibble=1, offset=CLOCK):
    """A block with every field stored in full."""
    return (
        struct.pack("<BffIHI", nibble, time, time + offset, len(payload), packet, param) + payload
    )


def short(marker, delta, clock, payload, packet=None, param=b""):
    """A block with one-byte time and length."""
    out = struct.pack("<BBfB", marker, delta, clock, len(payload))
    if packet is not None:
        out += struct.pack("<H", packet)
    return out + param + payload


def chunk(time=1.0, drift=0.0):
    """Four blocks that use every marker flag and two low nibbles."""
    return (
        full(time, 7, 0x40000010, b"abc")
        + short(0x92, 5, time + 0.005 + CLOCK, b"de", 8, struct.pack("<I", 0x40000012))
        + short(0xB1, 0, time + 0.005 + CLOCK, b"", 9, b"\xfe")
        + short(0xF1, 250, time + 0.255 + CLOCK + drift, b"f", None, b"\x02")
    )


def record(counter, slot, tag, body, raw=False, lead=b"\x04"):
    packed = b"" if raw else zstd.compress(body)
    head = struct.pack("<IIBII", counter, slot, tag, len(body), len(packed))
    return head + lead + (body if raw else packed)


def replay(chunks=None, meta=None, version=r.VERSION.encode()):
    if chunks is None:
        chunks = (
            # As in every real replay, stream 3 does not share the clock offset.
            record(1, 2, 3, full(0.0, 1, 0, b"x" * 300, offset=0.0))
            + record(2, 3, 4, full(0.0, 2, 0, b"yz"), raw=True)
            + record(1, 3, 2, chunk(0.0))
            + record(3, 4, 1, chunk(1.0))
        )
    if meta is None:
        meta = {"gameLength": 1255, "lastGameChunkId": 3, "lastKeyFrameId": 1, "statsJson": PRIVATE}
    footer = json.dumps(meta).encode()
    head = b"RIOT\x02\x00" + bytes(8) + bytes([len(version)]) + version
    return head + chunks + bytes(range(256)) + footer + struct.pack("<I", len(footer))


def read_all(data):
    start, end, _, _ = r.envelope(data)
    return [list(r.blocks(r.inflate(rec))) for rec in r.records(data, start, end)]


class Transport(unittest.TestCase):
    def fails(self, kind, data):
        with self.assertRaises(r.FormatError) as caught:
            read_all(data)
        self.assertEqual(caught.exception.kind, kind)

    def test_reads_raw_and_compressed_records(self):
        data = replay()
        start, end, version, _ = r.envelope(data)
        got = list(r.records(data, start, end))
        self.assertEqual(version, r.VERSION)
        self.assertEqual([(x.counter, x.slot, x.tag) for x in got], [(1, 2, 3), (2, 3, 4), (1, 3, 2), (3, 4, 1)])
        self.assertEqual({x.lead for x in got}, {4})
        self.assertEqual(got[0].offset, start)
        self.assertEqual([len(b) for b in read_all(data)], [1, 1, 4, 4])

    def test_only_the_uncounted_leading_byte_fits(self):
        data = replay()
        start, end, _, _ = r.envelope(data)
        for read in (lambda rec: None, r.inflate):
            got = {
                lead: r.walk_outcome(data, start, end, lead, read) == "ok"
                for lead in ("never", "always", "counted", "compressed")
            }
            self.assertEqual(got, {"never": False, "always": True, "counted": False, "compressed": False})

    def test_legacy_records_need_the_legacy_walk(self):
        data = replay(record(1, 2, 3, chunk(), lead=b"") + record(2, 3, 4, b"q" * 17, raw=True, lead=b""))
        start, end, _, _ = r.envelope(data)
        self.assertEqual(r.walk_outcome(data, start, end, "never", r.inflate), "ok")
        self.assertNotEqual(r.walk_outcome(data, start, end, "always", r.inflate), "ok")

    def test_every_truncation_is_a_typed_failure(self):
        data = replay()
        for size in range(len(data)):
            with self.subTest(size=size), self.assertRaises(r.FormatError):
                read_all(data[:size])

    def test_every_chunk_region_truncation_is_a_typed_failure(self):
        data = replay()
        start, end, _, _ = r.envelope(data)
        boundaries = {rec.offset for rec in r.records(data, start, end)}
        for stop in range(start + 1, end):
            if stop not in boundaries:
                with self.subTest(stop=stop), self.assertRaises(r.FormatError):
                    for rec in r.records(data, start, stop):
                        r.inflate(rec)

    def test_no_flipped_byte_escapes_as_another_exception(self):
        data = replay()
        for at in range(len(data)):
            for bit in (0x01, 0x80):
                bad = bytearray(data)
                bad[at] ^= bit
                with contextlib.suppress(r.FormatError):
                    read_all(bytes(bad))

    def test_rejects_wrong_lengths_and_frames(self):
        body = chunk()
        packed = zstd.compress(body)

        def one(ulen, clen, frame):
            return replay(struct.pack("<IIBIIB", 1, 2, 3, ulen, clen, 4) + frame)

        n, z = len(body), len(packed)
        self.assertEqual(len(read_all(one(n, z, packed))), 1)
        self.fails("frame size", one(n + 1, z, packed))
        self.fails("frame size", one(n - 1, z, packed))
        self.fails("record body", one(n, z + 1, packed))
        self.fails("inflated size", one(n, z - 1, packed[:-1]))
        self.fails("frame trailer", one(n, z + 1, packed + b"\0"))
        self.fails("frame trailer", one(n, 2 * z, packed + packed))
        self.fails("zstd", one(n, z, b"\0" + packed[1:]))
        self.fails("record body", one(0xFFFFFFFF, 0xFFFFFFFF, packed))
        self.fails("limit", one(r.MAX_CHUNK + 1, z, packed))
        unsized = zstd.compress(body, options={zstd.CompressionParameter.content_size_flag: 0})
        self.fails("frame size", one(n, len(unsized), unsized))
        # All output present, but the frame itself is cut inside its checksum.
        summed = zstd.compress(body, options={zstd.CompressionParameter.checksum_flag: 1})[:-1]
        self.fails("inflated size", one(n, len(summed), summed))

    def test_frames_without_a_checksum_hide_corruption(self):
        # The reason exact inflation does not prove the bytes are intact.
        body = bytes(range(200))
        frame = bytearray(zstd.compress(body))
        self.assertEqual(frame[4] >> 2 & 1, 0)
        frame[-1] ^= 1
        rec = r.Record(0, 1, 2, 3, len(body), len(frame), 4, bytes(frame))
        self.assertNotEqual(r.inflate(rec), body)

    def test_envelope_limits(self):
        good = replay()
        self.fails("magic", b"RIOX" + good[4:])
        self.fails("format", good[:4] + b"\x03" + good[5:])
        self.fails("version", replay(version=b"16.x"))
        self.fails("limit", good[:-4] + struct.pack("<I", r.MAX_FOOTER + 1))
        self.fails("overlap", good[:-4] + struct.pack("<I", len(good) - 40))
        self.fails("metadata", replay(meta=[]))


class Framing(unittest.TestCase):
    def fails(self, kind, body):
        with self.assertRaises(r.FormatError) as caught:
            list(r.blocks(body))
        self.assertEqual(caught.exception.kind, kind)

    def test_decodes_every_flag(self):
        body = chunk()
        got = list(r.blocks(body))
        self.assertEqual([b.packet for b in got], [7, 8, 9, 9])
        self.assertEqual([b.param for b in got], [0x40000010, 0x40000012, 0x40000010, 0x40000012])
        self.assertEqual([body[b.start : b.start + b.length] for b in got], [b"abc", b"de", b"", b"f"])
        for b, time in zip(got, (1.0, 1.005, 1.005, 1.255)):
            self.assertAlmostEqual(b.time, time)
            self.assertAlmostEqual(b.clock - b.time, CLOCK, places=5)

    def test_empty_body_has_no_blocks(self):
        self.assertEqual(list(r.blocks(b"")), [])

    def test_every_block_truncation_is_a_typed_failure(self):
        body = chunk()
        boundaries = {b.offset for b in r.blocks(body)}
        for size in range(1, len(body)):
            if size not in boundaries:
                with self.subTest(size=size), self.assertRaises(r.FormatError):
                    list(r.blocks(body[:size]))

    def test_rejects_bad_blocks(self):
        self.fails("relative first block", short(0xF1, 1, 1.0, b"", None, b"\0"))
        for nibble in (0, 4, 8, 15):
            self.fails("marker", full(1.0, 7, 0, b"", nibble))
        for time in (float("nan"), float("inf"), -1.0):
            self.fails("block time", full(time, 7, 0, b""))
        self.fails("block payload", struct.pack("<BffIHI", 1, 1.0, 21.0, 0xFFFFFFFF, 7, 0))

    def test_exact_consumption_picks_one_framing(self):
        body = chunk()
        passing = {key for key, table in r.FRAMINGS.items() if r.consume(body, table) is not None}
        self.assertEqual(passing, {("always", "tx")})
        self.assertEqual(r.consume(body, r.FRAMINGS["always", "tx"]), 4)

    def test_exact_consumption_cannot_order_time_and_clock(self):
        # Why the study also needs the clock and packet-count checks.
        self.assertEqual(r.framing("always", "tx"), r.framing("always", "xt"))

    def test_legacy_block_needs_the_legacy_framing(self):
        body = struct.pack("<BfIHI", 1, 0.0, 2, 7, 0) + b"ab"
        self.assertEqual(len(body), 17)
        self.assertEqual(r.consume(body, r.FRAMINGS["never", "t"]), 1)
        self.assertIsNone(r.consume(body, r.FRAMINGS["always", "tx"]))


class Report(unittest.TestCase):
    def run_main(self, files, expect):
        with tempfile.TemporaryDirectory() as folder:
            for name, data in files.items():
                (Path(folder) / name).write_bytes(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = r.main([folder, "--expect", str(expect), "--jobs", "1"])
        return code, out.getvalue()

    def test_passes_and_stays_anonymous(self):
        code, text = self.run_main({"SECRET-1234567890.rofl": replay()}, 1)
        report = json.loads(text)
        self.assertEqual((code, report["failures"]), (0, []))
        self.assertEqual(set(report["checks (replays passing)"].values()), {1})
        self.assertEqual(report["counts"]["blocks"], 10)
        for private in ("SECRET", "1234567890", PRIVATE):
            self.assertNotIn(private, text)

    def test_failure_names_the_ordinal_only(self):
        files = {"A-SECRET.rofl": replay(), "B-SECRET.rofl": replay()[:-9]}
        code, text = self.run_main(files, 2)
        self.assertEqual(code, 1)
        self.assertEqual([f["replay"] for f in json.loads(text)["failures"]], [2])
        self.assertNotIn("SECRET", text)

    def test_wrong_replay_count_fails(self):
        self.assertEqual(self.run_main({"a.rofl": replay()}, 7)[0], 1)
        self.assertEqual(self.run_main({}, 7)[0], 1)

    def test_rejects_what_the_study_does_not_cover(self):
        meta = {"gameLength": 1, "lastGameChunkId": True, "lastKeyFrameId": 1}
        cases = {
            "unsupported version": replay(version=b"16.23.1.1"),
            "record tag": replay(record(1, 2, 3, chunk(), lead=b"\x05")),
            "metadata field": replay(meta=meta),
            "clock offset fixed inside each chunk": replay(record(3, 4, 1, chunk(drift=0.003))),
            "stream 3 time and clock are 0": replay(record(1, 2, 3, full(0.0, 1, 0, b""))),
        }
        for kind, data in cases.items():
            code, text = self.run_main({"a.rofl": data}, 1)
            self.assertEqual(code, 1)
            errors = [f["error"] for f in json.loads(text)["failures"]]
            self.assertTrue(any(kind in e for e in errors), (kind, errors))


if __name__ == "__main__":
    unittest.main()
