"""Exercise C2b STOP ordering with a fake transport and a real temporary journal."""
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import livecore as lc


LIT, RAM = 0x101247AC, 0xC18FA854
PROFILE = dict(name='c2b-test', ops=[
    ('prm', lc.PRM['t1'], b'test', 't1'),
    ('lit', LIT, 16128000, 13608000, 'frame'),
    ('ram', RAM, 2688, 2268, 'height'),
])


class Camera:
    def __init__(self):
        self.cam = self
        self.mem = {LIT: 13608000, RAM: 2268}
        self.events = []
        self.fail_ack = None
        self.active = False

    def identity(self): return {'version': 148}
    def prop(self, prop): return 2
    def set_prop(self, *args): self.events.append(args)
    def snap(self, groups): return {}

    def read(self, addr, size):
        self.events.append('hits')
        return b''.join(struct.pack('<I', self.mem.get(i, 0)) for i in range(addr, addr+size, 4))

    def word(self, addr):
        self.events.append(('word', addr))
        return self.mem.get(addr, 0)

    def write(self, addr, data):
        if lc.ALIAS <= addr < lc.ALIAS + (lc.CODE_HI-lc.CODE_LO):
            addr = addr - lc.ALIAS + lc.CODE_LO
        for i in range(0, len(data), 4):
            self.mem[addr+i] = int.from_bytes(data[i:i+4], 'little')
        self.events.append(('write', addr, self.mem[addr]))
        if self.active and addr == self.fail_ack:
            self.fail_ack = None
            raise IOError('lost write acknowledgement')

    def send(self, op):
        self.events.append(op)
        self.active = op == 0x920A
        if op == 0x920B:
            self.prm_at_stop = self.mem[lc.P]
            self.words_at_stop = self.mem[LIT], self.mem[RAM]
        return 0x2001, []


class AdjacentStopTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(lc, 'STATE', root/'state.json'))
        self.enterContext(patch.object(lc, 'REPORTS', root))
        self.enterContext(patch.object(lc.time, 'sleep'))
        self.cam = Camera()
        save, load = lc.save_state, lc.load_state

        def logged_save(state):
            self.cam.events.append('save')
            save(state)

        def logged_load():
            self.cam.events.append('load')
            return load()

        self.enterContext(patch.object(lc, 'save_state', logged_save))
        self.enterContext(patch.object(lc, 'load_state', logged_load))

    def take(self, **kw):
        return lc.record(self.cam, PROFILE, at=(), adjacent_stop=True, **kw)

    def assert_restored(self):
        self.assertEqual(self.cam.prm_at_stop, 0)
        self.assertEqual(self.cam.words_at_stop, (13608000, 2268))
        self.assertIsNone(lc.load_state()['applied'])
        self.assertEqual(self.cam.events.count(0x920B), 1)

    def test_exact_order(self):
        report = self.take()
        e = self.cam.events
        self.assertEqual(e[e.index(0x920A)+1:e.index(0x920B)], [
            'hits', ('word', RAM), ('write', RAM, 2268), ('word', LIT),
            ('write', LIT, 13608000), ('write', lc.P, 0)])
        self.assertIn('save', e[e.index(0x920B)+1:])
        self.assertEqual(report['steps']['stop'], '0x2001')
        self.assertGreaterEqual(report['steps']['disarm_ack_to_stop_ms'], 0)
        self.assert_restored()

    def test_original_order_by_default(self):
        lc.record(self.cam, PROFILE, at=())
        e = self.cam.events
        self.assertEqual(e[e.index(0x920A)+1:e.index(0x920B)], [
            'hits', 'load', ('write', lc.P, 0), ('word', RAM), ('write', RAM, 2268),
            ('word', LIT), ('write', LIT, 13608000), 'save'])
        self.assert_restored()

    def test_partial_revert(self):
        self.cam.fail_ack = RAM
        with self.assertRaisesRegex(IOError, 'lost write'):
            self.take()
        self.assertEqual(self.cam.events.count(('write', RAM, 2268)), 1)
        self.assert_restored()

    def test_replay_s191_journals(self):
        # Only use the measured ram/lit journals. No firmware or real device.
        root = Path(__file__).resolve().parent/'reports'
        for name, count in (('20261212-215907-c2b-2688-2640-3840x2560-s26-p660', 10),
                            ('20261212-220110-c2b-2688-2652-3840x2560-s26-y4', 9)):
            path = root/(name+'.json')
            if not path.is_file():
                self.skipTest('S191 USB take reports unavailable')
            a = json.loads(path.read_text())['applied']
            self.assertEqual(len(a['journal']), count)
            ops = [PROFILE['ops'][0]]
            for j in a['journal']:
                ops.append((j['kind'], j['addr'], j['new'], j['old'], j['note']))
            for mode in (False, True):
                with self.subTest(profile=name, adjacent=mode):
                    self.cam = Camera()
                    for j in a['journal']:
                        self.cam.mem[j['addr']] = j['old']
                    lc.record(self.cam, dict(name=a['name'], ops=ops), at=(), adjacent_stop=mode)
                    self.assert_restored()
                    for j in a['journal']:
                        self.assertEqual(self.cam.mem[j['addr']], j['old'])
                    e = self.cam.events
                    gap = e[e.index(('write', lc.P, 0), e.index(0x920A))+1:e.index(0x920B)]
                    self.assertEqual(len(gap), 0 if mode else 2*count+1)

    def test_changed_disk_journal_is_preserved(self):
        def change(c):
            lc.save_state(dict(applied={'name': 'another take'}))
        with self.assertRaisesRegex(lc.Fail, 'journal changed'):
            self.take(during=change)
        self.assertEqual(self.cam.prm_at_stop, 0)
        self.assertEqual(lc.load_state()['applied']['name'], 'another take')

    def test_disarm_retry(self):
        self.cam.fail_ack = lc.P
        with self.assertRaisesRegex(IOError, 'lost write'):
            self.take()
        self.assertEqual(self.cam.events.count(('write', lc.P, 0)), 3)  # apply, disarm, retry
        self.assert_restored()

    def test_snapshot_failure(self):
        def fail(c):
            raise IOError('injected read failure')
        with self.assertRaisesRegex(IOError, 'injected'):
            self.take(during=fail)
        e = self.cam.events
        self.assertEqual(e[e.index(0x920A)+1], ('write', lc.P, 0))
        self.assert_restored()

    def test_foreign_word(self):
        def change(c):
            c.mem[LIT] = 9
        with self.assertRaises(lc.Fail):
            self.take(during=change)
        self.assertEqual(self.cam.prm_at_stop, 0)
        self.assertEqual(self.cam.mem[LIT], 9)
        self.assertIsNotNone(lc.load_state()['applied'])

    def test_keep_refused_before_writes(self):
        with self.assertRaises(ValueError):
            self.take(keep=True)
        self.assertFalse(self.cam.events)


if __name__ == '__main__':
    unittest.main()
