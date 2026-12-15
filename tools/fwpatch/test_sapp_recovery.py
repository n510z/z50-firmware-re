"""Execute actual payload on Cortex-A7, compare RAM, check each core's MMU.

No peripheral emulation: this tests the stub, not camera boot or DDR readiness.
"""
import json
import struct
import unittest
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import *
import build_sapp_recovery as r


class RecoveryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.report, cls.patches = r.build()
        cls.wn = r.b.WN_PATH.read_bytes()

    def cpu(self):
        u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
        u.mem_map(r.LOAD, 0x10000)
        u.mem_map(r.b.NOR_BASE, 0x2000000)
        u.mem_map(r.b.CODE_COPY, r.b.CODE_SIZE)
        u.mem_write(r.b.FW_ENTRY, self.wn)
        u.mem_write(r.LOAD, self.data[:-16])
        u.reg_write(UC_ARM_REG_CPSR, 0x1d3)
        def write(uc, access, address, size, value, data):
            self.assertTrue(r.LOAD <= address < r.LOAD+0x10000 or
                            r.b.CODE_COPY <= address < r.b.CODE_COPY+r.b.CODE_SIZE,
                            f'unexpected write: {address:#x}')
        u.hook_add(UC_HOOK_MEM_WRITE, write)
        return u

    def execute(self, u, secondary=False):
        visits = []
        def step(uc, address, size, _):
            # MPIDR is read at the first Thumb instruction. Force Aff0=1
            # after that instruction to exercise the *real* secondary path.
            if secondary and address == r.LOAD + 28:
                uc.reg_write(UC_ARM_REG_R0, 1)
            if address == r.b.FW_ENTRY:
                visits.append(address)
                uc.emu_stop()
        u.hook_add(UC_HOOK_CODE, step)
        u.emu_start(r.LOAD, 0, count=2500000)
        self.assertEqual(visits, [r.b.FW_ENTRY], f'pc={u.reg_read(UC_ARM_REG_PC):#x}')
        ttbr = u.cpr_read(15, 0, 2, 0, 0, 0, False)
        self.assertEqual(ttbr, r.b.PT_RAM)
        self.assertTrue(u.cpr_read(15, 0, 1, 0, 0, 0, False) & 1)

    def test_actual_both_core_paths_and_complete_ram(self):
        u = self.cpu()
        self.execute(u)
        expected = bytearray(self.wn[:r.b.CODE_SIZE-r.b.FW_OFF])
        for off, data in self.patches:
            expected[off:off+len(data)] = data
        self.assertEqual(u.mem_read(r.b.CODE_COPY+r.b.FW_OFF, len(expected)), expected)
        wm = r.b.WM_PATH.read_bytes()
        for off, n in r.b.HOOK_SITES:
            self.assertEqual(u.mem_read(r.b.CODE_COPY+r.b.FW_OFF+off, n), wm[off:off+n])
        # Walk actual section descriptors: Unicorn CP15 writes alone do not
        # prove that the physical camera will fetch the intended instructions.
        for va, pa in [(r.LOAD, r.LOAD), (r.b.FW_ENTRY, r.b.CODE_COPY+r.b.FW_OFF),
                       (0x101AAAC6, 0xCC5AAAC6)]:
            desc = struct.unpack('<I', u.mem_read(r.b.PT_RAM+(va>>20)*4,4))[0]
            self.assertEqual(desc & 3, 2)
            self.assertEqual(desc & 16, 0)  # executable section
            self.assertEqual((desc & 0xfff00000)+(va & 0xfffff), pa)
        v = self.cpu()
        v.mem_write(r.LOAD, bytes(u.mem_read(r.LOAD, 0x10000)))
        v.mem_write(r.b.CODE_COPY, bytes(u.mem_read(r.b.CODE_COPY, r.b.CODE_SIZE)))
        # Poison r7: historical STP6 mistakenly uses core0's r7 on core1.
        v.reg_write(UC_ARM_REG_R7, 0xDEADBEEF)
        self.execute(v, secondary=True)

    def test_secondary_waits_before_release(self):
        u = self.cpu()
        def secondary(uc, address, size, data):
            if address == r.LOAD+28:
                uc.reg_write(UC_ARM_REG_R0, 1)
        u.hook_add(UC_HOOK_CODE, secondary)
        u.emu_start(r.LOAD, 0, count=1000)
        self.assertEqual(u.cpr_read(15,0,2,0,0,0,False), 0)
        self.assertTrue(r.LOAD < u.reg_read(UC_ARM_REG_PC) < r.LOAD+self.report['code_bytes'])

    def test_card_envelope(self):
        self.assertLess(len(self.data), 512)
        self.assertEqual(self.data[-16:], b'SAPP'+struct.pack('<I', r.LOAD)+bytes([3,0])+bytes(6))
        self.assertEqual(len(self.patches), 25)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RecoveryTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    r.OUT.mkdir(exist_ok=True)
    (r.OUT/'cpu-tests.json').write_text(json.dumps(dict(
        passed=result.wasSuccessful(), tests=result.testsRun,
        scope='Unicorn CPU execution only; peripherals and real camera not validated',
        sha256=RecoveryTest.report['sha256']), indent=2)+'\n')
    raise SystemExit(not result.wasSuccessful())
