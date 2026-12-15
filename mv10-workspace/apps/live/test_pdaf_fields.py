"""Execute the real S144 hook and register writer; this does NOT emulate ISP pixels."""
import hashlib
import json
import struct
import unittest
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
import c2
import livecore as lc
import pdaf_fields as fields

SOURCE, STACK, RETURN = 0xC261EB6C, 0xC7F00800, 0xC7000000


def execute(entries=(), armed=True):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(0x10000000, 0x2000000)
    mu.mem_write(c2.BASE, c2.IMG)
    for base, size in ((0xC261E000, 0x2000), (lc.P, 0x1000),
                       (0xC7F00000, 0x1000), (RETURN, 0x1000), (0x2006B000, 0x1000)):
        mu.mem_map(base, size)
    snapshot = json.loads((Path(__file__).parent / 'reports/pdaf-range-og-pdaf-155810.json').read_text())
    words = snapshot['preview']['pdaf_struct']['words']
    raw = b''.join(struct.pack('<I', int(w, 0)) for w in words)[0x5C:0xDC]
    mu.mem_write(SOURCE, raw)
    page, _ = lc.prm_page({'ops': fields.operations(entries)})
    mu.mem_write(lc.P, page)
    if armed:
        mu.mem_write(lc.P, struct.pack('<I', lc.P_MAGIC))
    mu.reg_write(UC_ARM_REG_R0, 2)
    mu.reg_write(UC_ARM_REG_R1, SOURCE)
    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_LR, RETURN | 1)
    mu.emu_start(0x1011643B, RETURN, count=10000)
    if mu.reg_read(UC_ARM_REG_PC) != RETURN:
        raise AssertionError('native writer did not return')
    assert bytes(mu.mem_read(SOURCE, len(raw))) == raw, 'hook modified the shared source structure'
    return (struct.unpack('<30I', mu.mem_read(0x2006B348, 0x78)),
            struct.unpack('<I', mu.mem_read(lc.P + fields.HITS, 4))[0])


class PdAfTests(unittest.TestCase):
    def test_native_field_mapping_and_disarm(self):
        baseline, hits = execute()
        self.assertEqual(hits, 0)
        for off, (size, maximum, register) in fields.FIELDS.items():
            with self.subTest(offset=hex(off)):
                # Both extrema detect overlapping fields or silent truncation.
                for value in (0, maximum):
                    actual, hits = execute([(off, size, value)])
                    expected = list(baseline)
                    index = (register - 0x2006B348) // 4
                    if off in (0x0B, 0x0C):
                        shift = 0 if off == 0x0B else 16
                    elif 0x2E <= off <= 0x38:
                        shift = 16 if (off - 0x2E) % 4 else 0
                    else:
                        shift = 11 if off == 0x46 else 0
                    mask = maximum << shift
                    expected[index] = (expected[index] & ~mask) | value << shift
                    self.assertEqual(actual, tuple(expected))
                    self.assertEqual(hits, 1)
                self.assertEqual(execute([(off, size, maximum)], armed=False), (baseline, 0))

    def test_bad_entries_rejected_before_arming(self):
        for arg in ('0x80:4:1', '0x44:4:1', '0x44:2:0x800', '0x2e:2:0x400',
                    '0x1a:2:-1', '1:2', '0x40:4:1'):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                fields.parse_field(arg)
        with self.assertRaises(ValueError):
            fields.operations([(0x44, 2, 0)] * 2)
        with self.assertRaises(ValueError):
            fields.operations([(o, s, 0) for o, (s, _, _) in list(fields.FIELDS.items())[:9]])

    def test_two_packed_fields(self):
        words, hits = execute([(0x44, 2, 31), (0x46, 2, 1023)])
        self.assertEqual(words[(0x398 - 0x348) // 4], 31 | 1023 << 11)
        self.assertEqual(hits, 1)


if __name__ == '__main__':
    print('S144 sha256:', hashlib.sha256(c2.IMG).hexdigest())
    unittest.main()
