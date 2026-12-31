"""Synthetic tests for legacy_study.py. No replay data, every value is invented.

    python -I scripts/research/legacy_study_test.py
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
import legacy_study as s  # noqa: E402
from test_rofl_16_24 import record, replay  # noqa: E402

BUILDS = {s.A: "15.15.701.6241", s.B: "16.21.834.2754", s.C: "16.24.845.1217"}
META = {"gameLength": 1255, "lastGameChunkId": 3, "lastKeyFrameId": 1, "statsJson": "Invented Name"}


def full(clocked, time, packet, param, payload, nibble=1, offset=20):
    clock = struct.pack("<f", time + offset) if clocked else b""
    return struct.pack("<Bf", nibble, time) + clock + struct.pack("<IHI", len(payload), packet, param) + payload


def short(clocked, marker, delta, time, tail, payload):
    clock = struct.pack("<f", time + 20) if clocked else b""
    return struct.pack("<BB", marker, delta) + clock + bytes([len(payload)]) + tail + payload


def chunk(clocked, step=5):
    """Every size bit, two low nibbles, a negative param step."""
    a, b = 1 + step / 1000, 1 + step * 51 / 1000
    return (
        full(clocked, 1.0, 7, 0x40000010, b"abc")
        + short(clocked, 0x92, step, a, struct.pack("<HI", 8, 0x40000012), b"de")
        + short(clocked, 0xB1, 0, a, b"\x09\0\xfe", b"")
        + short(clocked, 0xF1, step * 50, b, b"\x02", b"f")
    )


def build(layout, version=None, first_offset=0, delta=None):
    """A replay. As in every real one, stream 3 does not share the clock offset."""
    lead, frame = layout
    clocked = frame == s.CLOCKED
    byte = b"" if lead == "never" else b"\x04"
    parts = (
        (1, 2, 3, full(clocked, 0.0, 1, 0, b"x" * 300, offset=first_offset), False),
        (2, 3, 4, full(clocked, 0.0, 2, 0, b"yz"), True),
        (1, 3, 2, chunk(clocked, step=0), False),
        (3, 4, 1, delta or chunk(clocked), False),
    )
    chunks = b"".join(record(c, slot, tag, body, raw, byte) for c, slot, tag, body, raw in parts)
    return replay(chunks, META, (version or BUILDS[layout]).encode())


def run_main(files, expect):
    with tempfile.TemporaryDirectory() as folder:
        for name, data in files.items():
            (Path(folder) / name).write_bytes(data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = s.main([folder, "--expect", str(expect), "--jobs", "1"])
    return code, json.loads(out.getvalue()), out.getvalue()


class Study(unittest.TestCase):
    def test_finds_each_layout_from_the_bytes(self):
        files = {f"{i}-SECRET-1234567890.rofl": build(layout) for i, layout in enumerate(BUILDS)}
        code, report, text = run_main(files, 3)
        self.assertEqual((code, report["failures"]), (0, []))
        self.assertEqual(
            {k: v["layouts"] for k, v in report["builds"].items()},
            {BUILDS[layout]: {name: 1} for layout, name in s.NAMES.items()},
        )
        self.assertEqual(report["totals"]["blocks"], 30)
        self.assertEqual(report["totals"]["records"], 12)
        for private in ("SECRET", "1234567890", "Invented"):
            self.assertNotIn(private, text)

    def test_the_allowlist_never_steers_the_result(self):
        for actual in BUILDS:
            for claimed, version in BUILDS.items():
                with self.subTest(actual=s.NAMES[actual], claimed=s.NAMES[claimed]):
                    code, report, _ = run_main({"a.rofl": build(actual, version)}, 1)
                    self.assertEqual(report["builds"][version]["layouts"], {s.NAMES[actual]: 1})
                    self.assertEqual(code, int(actual != claimed))

    def test_an_unlisted_build_fails_even_when_it_reads(self):
        code, report, _ = run_main({"a.rofl": build(s.C, "16.25.1.1")}, 1)
        self.assertEqual(code, 1)
        self.assertEqual(report["failures"], [{"replay": 1, "error": "layout equals allowlist"}])

    def test_format_0_is_named_but_never_walked(self):
        old = b"RIOT\0\0" + bytes(300) + b'{"gameVersion":"13.10.1.2","x":1}' + bytes(50)
        code, report, _ = run_main({"a.rofl": old}, 1)
        self.assertEqual((code, report["builds"]), (0, {}))
        self.assertEqual(report["format 0, outside scope"], {"13.10.1.2": 1})
        self.assertEqual(run_main({"a.rofl": old.replace(b"gameVersion", b"gameVersioX")}, 1)[0], 1)

    def test_failures_and_wrong_counts_exit_non_zero(self):
        good = build(s.B)
        code, report, text = run_main({"A-SECRET.rofl": good, "B-SECRET.rofl": good[:-9]}, 2)
        self.assertEqual(code, 1)
        self.assertEqual([f["replay"] for f in report["failures"]], [2])
        self.assertNotIn("SECRET", text)
        self.assertEqual(run_main({"a.rofl": good}, 2)[0], 1)

    def test_wrong_leading_value_is_reported(self):
        good = build(s.B)
        start = 15 + good[14]
        bad = bytearray(good)
        bad[start + 17] = 5
        report = run_main({"a.rofl": bytes(bad)}, 1)[1]
        self.assertEqual([f["error"] for f in report["failures"]], ["leading byte absent or 4"])


class Clock(unittest.TestCase):
    """The clock offset is fixed inside a chunk, not across a replay."""

    def drifting(self, *drifts, time=1.0, step=1):
        """One full block, then one block per drift, each `step` ms later."""
        out = full(True, time, 7, 0, b"a")
        for i, drift in enumerate(drifts, 1):
            out += short(True, 0xF1, step, time + i * step / 1000 + drift, b"\0", b"b")
        return out

    def test_stream_3_keeps_its_own_offset(self):
        data = build(s.C)
        start, end, _, _ = s.envelope(data)
        gaps = {}
        for rec in s.records(data, start, end):
            body = s.inflate(rec)
            self.assertTrue(s.plausible(body, True))
            gaps[rec.tag] = [b[3] - b[2] for b in s.decode(body, True)]
        self.assertEqual(gaps[3], [0])
        for tag in (1, 2, 4):
            for gap in gaps[tag]:
                self.assertAlmostEqual(gap, 20, places=5)
        # A replay-wide rule would reject this valid replay.
        every = [gap for tag in gaps for gap in gaps[tag]]
        self.assertGreater(max(every) - min(every), s.CLOCK_TOLERANCE)
        self.assertEqual(run_main({"a.rofl": data}, 1)[0], 0)

    def test_a_stream_3_that_shares_the_offset_is_reported(self):
        code, report, _ = run_main({"a.rofl": build(s.C, first_offset=20)}, 1)
        self.assertEqual(code, 1)
        self.assertEqual([f["error"] for f in report["failures"]], ["stream 3 time and clock are 0"])

    def test_drift_inside_a_chunk_is_rejected(self):
        self.assertTrue(s.plausible(self.drifting(0, 0.0015, -0.0015), True))
        for bad in ((0.0025,), (-0.0025,), (0, 0, 0.0025), (0.001, 0.002, 0.003), (float("nan"),)):
            with self.subTest(bad=bad):
                self.assertFalse(s.plausible(self.drifting(*bad), True))

    def test_drift_inside_a_chunk_fails_the_study(self):
        bad = chunk(True) + full(True, 1.3, 7, 0, b"", offset=20.0025)
        code, report, _ = run_main({"a.rofl": build(s.C, delta=bad)}, 1)
        self.assertEqual(code, 1)
        self.assertIn("clock offset fixed inside each chunk", [f["error"] for f in report["failures"]])

    def test_what_the_rule_cannot_see(self):
        # A wrong offset shared by a whole chunk, and any single block.
        wrong = full(True, 1.0, 7, 0, b"", offset=99) + full(True, 1.5, 7, 0, b"", offset=99)
        self.assertTrue(s.plausible(wrong, True))
        self.assertTrue(s.plausible(full(True, 1.0, 7, 0, b"", offset=-0.5), True))

    def test_time_summed_in_f32_would_break_the_rule(self):
        body = self.drifting(*[0] * 200, time=2000.0)
        self.assertTrue(s.plausible(body, True))
        summed = 0.0
        for offset, marker, *_ in s.decode(body, True):
            step = s.round32(body[offset + 1] * s.F32_MILLI)
            summed = s.round32(summed + step) if marker & 0x80 else 2000.0
        self.assertGreater(abs(summed - 2000.2), s.CLOCK_TOLERANCE)


class Decode(unittest.TestCase):
    def test_every_field_in_both_framings(self):
        for clocked in (False, True):
            body = chunk(clocked)
            got = list(s.decode(body, clocked))
            self.assertEqual([b[4] for b in got], [7, 8, 9, 9])
            self.assertEqual([b[5] for b in got], [0x40000010, 0x40000012, 0x40000010, 0x40000012])
            self.assertEqual([body[b[6] : b[6] + b[7]] for b in got], [b"abc", b"de", b"", b"f"])
            for b, time in zip(got, (1.0, 1.005, 1.005, 1.255)):
                self.assertAlmostEqual(b[2], time)
                if clocked:
                    self.assertAlmostEqual(b[3] - b[2], 20, places=5)
                else:
                    self.assertIsNone(b[3])
            self.assertTrue(s.plausible(body, clocked))

    def test_every_truncation_is_a_typed_failure(self):
        for clocked in (False, True):
            body = chunk(clocked)
            boundaries = {b[0] for b in s.decode(body, clocked)}
            for size in range(1, len(body)):
                if size not in boundaries:
                    with self.subTest(clocked=clocked, size=size), self.assertRaises(s.FormatError):
                        list(s.decode(body[:size], clocked))

    def test_plausible_rejects_bad_values(self):
        good = full(True, 1.0, 7, 0, b"")
        self.assertTrue(s.plausible(good, True))
        self.assertFalse(s.plausible(full(True, 1.0, 7, 0, b"", nibble=4), True))
        self.assertFalse(s.plausible(short(True, 0xF1, 1, 1.0, b"\0", b""), True))
        self.assertFalse(s.plausible(good + full(True, 0.5, 7, 0, b""), True))
        self.assertFalse(s.plausible(full(False, float("nan"), 7, 0, b""), False))
        self.assertFalse(s.plausible(good + short(True, 0xF1, 0, 1.5, b"\0", b""), True))


if __name__ == "__main__":
    unittest.main()
