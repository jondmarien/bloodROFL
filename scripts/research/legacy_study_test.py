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


def full(clocked, time, packet, param, payload, nibble=1):
    clock = struct.pack("<f", time + 20) if clocked else b""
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


def build(layout, version=None):
    lead, frame = layout
    clocked = frame == s.CLOCKED
    byte = b"" if lead == "never" else b"\x04"
    parts = (
        (1, 2, 3, full(clocked, 0.0, 1, 0, b"x" * 300), False),
        (2, 3, 4, full(clocked, 0.0, 2, 0, b"yz"), True),
        (1, 3, 2, chunk(clocked, step=0), False),
        (3, 4, 1, chunk(clocked), False),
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
