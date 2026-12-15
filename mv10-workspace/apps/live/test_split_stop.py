"""Replay the S195 journal with no USB camera."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import livecore as lc
from test_adjacent_stop import Camera


class Split(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(lc, "STATE", root / "state.json"))
        self.enterContext(patch.object(lc, "REPORTS", root))
        self.enterContext(patch.object(lc.time, "sleep"))
        evidence = Path(__file__).resolve().parents[3] / "emulator/reports/s195-evidence/pair/p666"
        a = json.loads(next(evidence.glob("*-c2b-*.json")).read_bytes())["applied"]
        self.c = c = Camera()
        c.identity = lambda: dict(version=148, movie_gate=1)
        c.prop = lambda p: 1
        c.mem.update({0xC18C05F8: 0x19000900, 0xC18C0658: 3})
        ops = [("prm", lc.PRM["t1"], b"test", "t1")]
        for j in a["journal"]:
            c.mem[j["addr"]] = j["old"]
            ops.append(tuple(j[k] for k in ("kind", "addr", "new", "old", "note")))
        self.profile = dict(name=a["name"], ops=ops)
        word, send = c.word, c.send

        def read(addr):
            if addr == 0xC1890980:
                c.mem[addr] = c.mem.get(addr, 0) + 1
            return word(addr)

        def command(op):
            if op == 0x920B:
                self.at_stop = c.mem.copy()
            return send(op)

        c.word, c.send = read, command

    def take(self, **kw):
        return lc.record(self.c, self.profile, d0a0=1, at=(), adjacent_stop=True, split_stop=True, **kw)

    def check(self):
        self.assertEqual(self.at_stop[lc.P], 0)
        for _, addr, new, old, _ in self.profile["ops"][1:]:
            self.assertEqual(self.at_stop[addr], new if addr in lc.MOVIE_WORDS else old)
            self.assertEqual(self.c.mem[addr], old)
        self.assertIsNone(lc.load_state()["applied"])

    def test_order(self):
        steps = self.take()["steps"]
        self.check()
        self.assertEqual(len(steps["preview_return"]), 2)
        e = self.c.events
        self.assertEqual(e[e.index(0x920B) - 1], ("write", lc.P, 0))

    def ambiguous(self, state):
        send = self.c.send
        def command(op):
            response = send(op)
            return (0xa004, []) if op == 0x920a else response
        self.c.send = command
        def observe(c):
            self.assertEqual(c.mem[lc.P], lc.P_MAGIC)
            return state
        result = self.take(seconds=0, resolve_start=observe, during=lambda c: c.mem[lc.P])
        self.assertEqual(result["steps"]["start"], "0xa004")
        self.assertEqual(self.c.events.count(0x920a), 1)
        self.assertIsNone(lc.load_state()["applied"])
        return result

    def test_a004_but_active(self):
        self.assertEqual(self.ambiguous("active")["during"], lc.P_MAGIC)
        self.assertEqual(self.c.events.count(0x920b), 1)
        self.check()

    def test_a004_idle(self):
        self.assertNotIn("during", self.ambiguous("idle"))
        self.assertNotIn(0x920b, self.c.events)

    def test_a004_closing(self):
        self.assertNotIn("during", self.ambiguous("closing"))
        self.assertNotIn(0x920b, self.c.events)

    def test_lost_ack_and_exception(self):
        self.c.fail_ack = lc.PREVIEW_WORDS[-1]
        with self.assertRaises(IOError):
            self.take()
        self.check()

    def test_foreign_word(self):
        addr = lc.MOVIE_WORDS[-1]
        with self.assertRaises(lc.Fail):
            self.take(during=lambda c: c.mem.update({addr: 9}))
        self.assertEqual(self.c.mem[addr], 9)
        self.assertTrue(lc.load_state()["applied"]["split_stop"])

    def test_no_progress(self):
        with patch.object(lc, "wait_preview", side_effect=[[], lc.Fail("busy")]):
            with self.assertRaisesRegex(lc.Fail, "busy"):
                self.take()
        self.assertTrue(lc.load_state()["applied"]["split_stop"])
        self.assertEqual(self.c.mem, self.at_stop)
        lc.revert(self.c)
        self.check()

    def test_ready_alone_insufficient(self):
        for addr, value in [(0xC1816A40, 2), (0xC18C0608, 6 << 8), (0xC182C8DC, 1), (0xC24DFB0C, 1)]:
            with patch.dict(self.c.mem, {addr: value}), self.assertRaises(lc.Fail):
                lc.wait_preview(self.c, timeout=0.001)

    def test_unknown_profile(self):
        self.profile["ops"].pop()
        with self.assertRaises(ValueError):
            self.take()
        self.assertFalse(self.c.events)
