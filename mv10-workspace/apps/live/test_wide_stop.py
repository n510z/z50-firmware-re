"""S197–S199. Compare WI bytes with the USB data, then replay STOP using a fake camera."""

import contextlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

import c2
import livecore as lc
from test_adjacent_stop import Camera

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "open+lut/s174-tools"))
from s190_uhd import LIVE_ROWS, ROW5, Fixture, FIELD_LAB, GUARD_LAB
from s193_pool import layout_for, verified


CASES = (
    ("c2-live-w4", 2652, 4, 666, 3984, 12),
    ("c2-live-w2", 2656, 2, 668, 3984, 16),
    (FIELD_LAB, 2660, 2, 670, 4000, 20),
    (GUARD_LAB, 2656, 2, 670, 4000, 24),
)


class Wide(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(lc, "STATE", self.tmp / "state.json"))
        self.enterContext(patch.object(lc, "REPORTS", self.tmp))
        self.enterContext(patch.object(lc.time, "sleep"))
        self.enterContext(patch.object(lc, "WpdCamera", side_effect=AssertionError("USB blocked")))

    def test_same_geometry_as_guest(self):
        for profile, ch, y, q, pitch, margin in CASES:
            guest = Fixture(ROOT, ROOT / "mv10/apps/out/usbw/EG1630WI.BIN", self.tmp, profile)
            image = guest.path.read_bytes()
            geo = c2.geometry(ch, 2576, y, wide=True, q=q)
            self.assertEqual(geo, image[c2.GEO_LO - c2.BASE : c2.GEO_HI - c2.BASE])
            slot = layout_for(q)[2]
            with patch.object(c2, "expanded_slot", return_value=slot):
                self.assertEqual(
                    c2.pyramid(q, camera=object()), image[c2.PYR_LO - c2.BASE : c2.PYR_HI - c2.BASE]
                )
            self.assertEqual(guest.info["pyramid"], (q, q // 2))
            self.assertEqual(guest.info["pool34"]["slot"], slot)
            self.assertLessEqual((ch + 6) * pitch * 2, 0x146D000)
            self.assertEqual(4 * q - ch, margin)
            self.assertEqual(guest.info["isp_row"], LIVE_ROWS[profile])

    def test_guard_independent_of_w2(self):
        def table(q):
            return c2.geometry(2656, 2576, 2, wide=True, q=q)

        self.assertEqual(c2.geometry(2656, 2576, 2, wide=True), table(668))
        self.assertNotEqual(table(668), table(670))
        for i in range(5):
            origin = c2.IMP_XY - c2.GEO_LO + 4 * i
            self.assertEqual(struct.unpack_from("<2H", table(670), origin - 20), (3992, 2660))
            self.assertEqual(struct.unpack_from("<2H", table(670), origin), (4, 2))
        self.assertEqual(LIVE_ROWS[GUARD_LAB], (4000, 2688, 3, 8, 3988, 2656, 3988, 2656))
        with self.assertRaises(ValueError):
            table(666)

    def test_mismatched_slot(self):
        small = layout_for(666)
        self.assertEqual(small[2], 0x358400)
        self.assertEqual(layout_for(668)[2], 0x35AC00)
        with patch.object(c2, "expanded_slot", return_value=small[2]), self.assertRaises(ValueError):
            c2.pyramid(668, camera=object())
        example = dict(
            tag=0x1220000,
            region=[0x1220000, small[4], small[1], small[2], 4],
            runtime=[0, small[4], small[1], small[2], 0, 4, 0, small[0]],
        )
        self.assertTrue(verified(example))
        self.assertFalse(verified(example, 668))

    def test_profile_and_stop(self):
        for lab, ch, y, q, _, _ in CASES:
            argv = f"c2.py b --wide --ch {ch} --pyr {q} --impy {y} --start 26 --ref1 0xf236b000 --d0a0 1 --dry"
            found = []

            def widen(p):
                original(p)
                found.append(p)

            original = c2.widen
            with (
                patch.object(sys, "argv", argv.split()),
                patch.object(c2, "widen", widen),
                patch.object(c2, "geometry", wraps=c2.geometry) as geometry,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                c2.main()
                geometry.assert_called_once_with(ch, 2576, y, wide=True, q=q)
            (profile,) = found
            cam = Camera()
            cam.identity = lambda: dict(version=148, movie_gate=1)
            cam.prop = lambda _: 1
            for index, value in enumerate(ROW5):
                cam.mem[0xC18FA850 + index * 4] = value
            for op in profile["ops"]:
                if op[0] != "prm":
                    cam.mem[op[1]] = op[3]
            saved = cam.mem.copy()
            send = cam.send

            def command(code):
                row = struct.unpack("<8I", cam.read(0xC18FA850, 32))
                if code == 0x920A:
                    self.assertEqual(row, LIVE_ROWS[lab])
                if code == 0x920B:
                    self.assertEqual(row, ROW5)
                    self.assertTrue(all(cam.mem[a] != saved[a] for a in lc.MOVIE_WORDS))
                    self.assertEqual(cam.mem[lc.P], 0)
                return send(code)

            cam.send = command
            with patch.object(lc, "wait_preview", return_value=[1, 2]):
                lc.record(cam, profile, at=(), d0a0=1, adjacent_stop=True, split_stop=True)
            self.assertTrue(all(cam.mem[a] == saved[a] for a in saved))
            self.assertIsNone(lc.load_state()["applied"])

    def test_unknown_profiles_rejected(self):
        for args in (
            "--ch 2656 --pyr 666 --impy 2",
            "--ch 2652 --pyr 668 --impy 4",
            "--ch 2656 --pyr 668 --impy 4",
            "--ch 2656 --pyr 668 --impy 2 --w 3856",
            "--ch 2660 --pyr 668 --impy 2",
            "--ch 2660 --pyr 670 --impy 2 --w 4096",
            "--ch 2656 --pyr 670 --impy 2 --w 4096",
            "--ch 2656 --pyr 670 --impy 2 --h 2736",
            "--ch 2656 --pyr 670 --impy 4",
            "--ch 2656 --pyr 670 --impy 2 --d0a0 0",
            "--ch 2656 --pyr 670 --impy 2 --start 14",
            "--ch 2656 --pyr 670 --impy 2 --offy 7",
        ):
            argv = "c2.py b --wide --start 26 --ref1 0xf236b000 --d0a0 1 --dry " + args
            with (
                patch.object(sys, "argv", argv.split()),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                c2.main()
