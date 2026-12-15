"""Fault injection: a failed read during recording must disarm before stop."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import livecore as lc


class Camera:
    def __init__(self):
        self.cam = self
        self.events = []

    def identity(self): return {'version': 148}
    def prop(self, prop): return 2
    def set_prop(self, *args): pass
    def snap(self, groups): return {}
    def send(self, op):
        self.events.append(op)
        return (0x2001, [])


class CleanupTest(unittest.TestCase):
    def test_normal_stop_and_recovery(self):
        for fail_first in (False, True):
            camera = Camera()
            def revert(c):
                c.events.append('disarm')
                if fail_first and c.events.count('disarm') == 1:
                    raise IOError('first disarm failed')
                return 'reverted'
            with self.subTest(fail_first=fail_first), TemporaryDirectory() as folder, \
                 patch.object(lc, 'REPORTS', Path(folder)), patch.object(lc, 'apply', return_value={}), \
                 patch.object(lc, 'revert', side_effect=revert), patch.object(lc, 'hits', return_value={}), \
                 patch.object(lc, 'load_state', return_value={}), patch.object(lc.time, 'sleep'):
                profile = {'name': 'test', 'ops': []}
                if fail_first:
                    with self.assertRaisesRegex(IOError, 'first disarm'):
                        lc.record(camera, profile, at=())
                    self.assertEqual(camera.events, [0x920A, 'disarm', 'disarm', 0x920B])
                else:
                    result = lc.record(camera, profile, at=())
                    self.assertGreaterEqual(result['steps']['revert_to_stop_ms'], 0)
                    self.assertEqual(camera.events, [0x920A, 'disarm', 0x920B])

    def test_read_exception(self):
        camera = Camera()
        def revert(c):
            c.events.append('disarm')
            return 'reverted'
        def fail(c):
            raise IOError('injected snapshot failure')
        with patch.object(lc, 'apply', return_value={}), patch.object(lc, 'revert', side_effect=revert), \
             patch.object(lc, 'hits', return_value={}), patch.object(lc, 'load_state', return_value={}), \
             patch.object(lc.time, 'sleep'):
            with self.assertRaisesRegex(IOError, 'injected'):
                lc.record(camera, {'name': 'test', 'ops': []}, at=(), during=fail)
        self.assertEqual(camera.events, [0x920A, 'disarm', 0x920B])


if __name__ == '__main__':
    unittest.main()
