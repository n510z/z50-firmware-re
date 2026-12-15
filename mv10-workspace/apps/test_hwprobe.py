"""Unicorn bench for HWPROBE 4 (apps/hwprobe/hwprobe.c).

Real: the application's code, a Cortex-A7 model with the MMU ON and the stock translation table of the EG image
(0x10030000), so every address the application reads goes through the real table.
Model (this script): the loader services, the kernel clock, the Generic Timer (a fixed step per read: the bench
checks the arithmetic, not the speed), the GIC distributor registers, RAM. The RAM model is `--ram-mb` megabytes
at 0x80000000 repeated up to 0xffffffff, the way an address decoder with unused upper lines behaves.
Two tasks are run by switching the processor context. The worker's iteration count is not a measure here
(Unicorn resumes a stopped loop at its exit); the bench checks only that it starts, runs and ends.

Not covered: the real registers of the camera, the real heap, behaviour of addresses with no RAM behind them.
Usage: python -I -B test_hwprobe.py <z50-eg-stock.bin> <SNAKE.NKA> <out.txt> <out.json> [--ram-mb 1024]
"""
import ctypes, json, struct, sys, zlib
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_UNMAPPED, UcError,
                     UC_PROT_ALL)
from unicorn.arm_const import *

EG_BASE = 0x10020000
APP, API, STUBS, HEAP = 0xC8000010, 0xC7000000, 0xC7100000, 0xCA000000   # 16- not 32-aligned, as on the camera
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
EXIT, STACK, STACK2, GET_OTM, GICD = 0xC7100F80, 0xC7400000, 0xC7500000, 0x10036174, 0x2C001000
POOLS, POOL_FREE, POOL_LARGEST = 0xC1F96B98, 0x10172398, 0x101723BA
TICK_STEP, SLICE, HEAP_LIMIT = 6048, 30000, 24 << 20
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
        UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP,
        UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR]


def cp(mu, crn, crm, op1, op2, value=None):
    reg = (15, 0, 0, crn, crm, op1, op2)
    if value is None:
        return mu.reg_read(UC_ARM_REG_CP_REG, reg)
    mu.reg_write(UC_ARM_REG_CP_REG, reg + (value,))


def main():
    args = sys.argv[1:]
    ram_mb = 1024
    if '--ram-mb' in args:
        k = args.index('--ram-mb'); ram_mb = int(args[k + 1]); del args[k:k + 2]
    eg = bytearray(open(args[0], 'rb').read())
    nka = open(args[1], 'rb').read()
    magic, hdr, ver, image_size, bss, entry, reloc_off, reloc_count = struct.unpack_from('<IHHIIIII', nka, 0)
    assert magic == 0x31414B4E and hdr in (44, 52)
    image = bytearray(nka[hdr:hdr + image_size])
    for i in range(reloc_count):
        site, = struct.unpack_from('<I', image, reloc_off + 4 * i)
        struct.pack_into('<I', image, site, struct.unpack_from('<I', image, site)[0] + APP)
    # the Generic Timer read (mrrc p15, 0, rt, rt2, c14, Thumb-2: EC5x xF0E) becomes a trap served by the bench
    timer_sites = {}
    for at in range(0, image_size - 3, 2):
        h1, h2 = struct.unpack_from('<HH', image, at)
        if h1 & 0xFFF0 == 0xEC50 and h2 & 0x0FFF == 0x0F0E:
            timer_sites[APP + at] = (h2 >> 12, h1 & 15)
            struct.pack_into('<HH', image, at, 0xDFFF, 0xBF00)        # svc #255; nop
    assert timer_sites, 'no Generic Timer read found in the application'
    # SCR read (mrc p15, 0, r0, c1, c1, 0 = EE11 0F11): Unicorn stops with "invalid instruction" instead of an
    # exception, so the bench answers it the way a secure-state core does (r0 = SCR = 0) and steps over it
    scr_sites = [APP + at for at in range(0, image_size - 3, 2) if struct.unpack_from('<HH', image, at) == (0xEE11, 0x0F11)]
    assert len(scr_sites) == 1, scr_sites

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A7)
    struct.pack_into('<I', eg, GET_OTM - EG_BASE, 0xE12FFF1E)        # bx lr; the hook fills the answer
    for at in (POOL_FREE, POOL_LARGEST):
        struct.pack_into('<H', eg, at - EG_BASE, 0x4770)              # Thumb bx lr; the hook fills the answer
    mu.mem_map(EG_BASE & ~0xFFFFF, (len(eg) + (EG_BASE & 0xFFFFF) + 0xFFFFF) & ~0xFFFFF)
    mu.mem_write(EG_BASE, bytes(eg))
    size = ram_mb << 20
    ram = ctypes.create_string_buffer(size)
    for base in range(0x80000000, 0x100000000, size):                 # the same bytes at every repeat
        mu.mem_map_ptr(base, size, UC_PROT_ALL, ram)
    mu.mem_map(0x20000000, 0x00200000)
    mu.mem_map(0x2C000000, 0x00100000)
    mu.mem_map(0x2B000000, 0x00300000)                                # TOP 0x2B200000, block reset 0x2B000000 (stage 18)
    mu.mem_map(0x28000000, 0x00100000)
    mu.mem_write(0x2B200218, struct.pack('<I', 0x12345678))           # a marker the log must show
    mu.mem_write(APP, bytes(image))
    for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                  (0x2500, 1440), (0x2540, 720)):
        mu.mem_write(LCD + at, struct.pack('<I', v))
    lines = 9                                                         # model: 288 lines, 2 processors
    mu.mem_write(GICD, struct.pack('<3I', 1, (1 << 5) | (lines - 1), 0x0200143B))
    for i in range(lines):
        mu.mem_write(GICD + 0x100 + 4 * i, struct.pack('<I', 0x0000FFFF if i == 0 else
                                                       (0x00010001 << i) | (0x100 if i == 1 else 0)))
    mu.mem_write(GICD + 0x800, struct.pack('<I', 0x01010101))
    mu.mem_write(GICD + 0x400 + 40, bytes([0xA0]))                    # line 40: priority, both cores, edge
    mu.mem_write(GICD + 0x800 + 40, bytes([0x03]))
    mu.mem_write(GICD + 0xC00 + 8, struct.pack('<I', 2 << 16))
    stub, table = {}, b''
    for k, name in enumerate(FIELDS):
        value = {'version': 1, 'size': 4 * len(FIELDS), 'buttons': KEYS, 'disp_lcd': LCD, 'keymap': 0, 'keymap_count': 0,
                 'stop_request': STOP, 'touch': TOUCH}.get(name)
        if value is None:
            value = STUBS + 0x10 * k
            stub[value] = name
            mu.mem_write(value, struct.pack('<I', 0xE12FFF1E))
        table += struct.pack('<I', value)
    mu.mem_write(API, table)
    mu.mem_write(POOLS, struct.pack('<10I', 0x01000001, 0x06400000, 0xC2A00000, 0, 0, 0x01000002, 0x00800000, 0xC9000000, 0, 0))
    mu.mem_write(EXIT, struct.pack('<I', 0xE12FFF1E))

    # processor state as the stock start code leaves it: MMU on, the image's table, every domain "client"
    cp(mu, 2, 0, 0, 0, 0x10030000)
    cp(mu, 2, 0, 0, 2, 0)
    cp(mu, 3, 0, 0, 0, 0x55555555)
    cp(mu, 1, 0, 0, 0, cp(mu, 1, 0, 0, 0) | 1)

    R = lambda r: mu.reg_read(r)
    vbar0 = cp(mu, 12, 0, 0, 0)
    st = dict(time=1000, heap=HEAP, dly=0, files={}, log=[], ticks=0x1000, blocks={}, tasks={}, current=0, worker=None,
              switches=0, mallocs=[], result=None)

    def ret(value=0):
        mu.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)

    def leave(value):
        """Return from the stub by hand and stop the run, so the loop can switch tasks."""
        ret(value); st['goto'] = R(UC_ARM_REG_LR); mu.emu_stop()

    def cstr(p):
        out = b''
        while True:
            c = bytes(mu.mem_read(p, 1))
            if c == b'\0':
                return out.decode()
            out += c; p += 1

    def on_code(mu_, addr, size_, ud):
        if addr == EXIT:
            st['result'] = R(UC_ARM_REG_R0); mu.emu_stop(); return
        if addr in (POOL_FREE, POOL_LARGEST):
            pool = R(UC_ARM_REG_R0)
            return ret(((30 << 20, 22 << 20), (3 << 20, 1 << 20))[pool][addr == POOL_LARGEST])
        if addr == GET_OTM:
            mu.mem_write(R(UC_ARM_REG_R0), struct.pack('<II', 0, st['time'])); return ret(0)
        name = stub.get(addr)
        if name is None:
            return
        a = [R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2), R(UC_ARM_REG_R3)]
        if name == 'malloc':
            st['mallocs'].append(a[0])
            if a[0] > HEAP_LIMIT:
                return ret(0)
            p = st['heap'] + 0x40; st['heap'] = (p + a[0] + 0xFFF) & ~0xFFF; st['blocks'][p] = a[0]
            return ret(p)
        if name == 'free':
            assert a[0] in st['blocks'], f'free of {a[0]:#x}'
            if st['heap'] == (a[0] + st['blocks'][a[0]] + 0xFFF) & ~0xFFF:
                st['heap'] = a[0] - 0x40                               # the last block goes back
            del st['blocks'][a[0]]; return ret(0)
        if name == 'memcpy':
            mu.mem_write(a[0], bytes(mu.mem_read(a[1], a[2]))); st['ticks'] += a[2] // 64; return ret(a[0])
        if name == 'bzero':
            mu.mem_write(a[0], bytes(a[1])); st['ticks'] += a[1] // 128; return ret(0)
        if name in ('cache_clean_inval', 'cache_clean', 'cache_inval', 'log'):
            return ret(0)
        if name == 'tk_cre_tsk':
            w = struct.unpack('<14I', bytes(mu.mem_read(a[0], 56)))
            st['tasks'][7] = dict(entry=w[2], priority=w[3], stack=w[4], attr=w[1]); return ret(7)
        if name == 'tk_sta_tsk':
            t = st['tasks'][a[0]]
            st['worker'] = dict(regs={r: 0 for r in REGS}, alive=True)
            st['worker']['regs'].update({UC_ARM_REG_PC: t['entry'] & ~1, UC_ARM_REG_SP: STACK2, UC_ARM_REG_LR: EXIT,
                                         UC_ARM_REG_CPSR: 0x13 | (0x20 if t['entry'] & 1 else 0)})
            return leave(0)                                            # the run loop starts slicing
        if name == 'tk_dly_tsk':
            st['time'] += a[0]; st['ticks'] += a[0] * 48000; st['dly'] += 1
            if st['dly'] > 20000:
                st['log'].append('too many delays'); mu.emu_stop()
            if st['worker'] and st['worker']['alive']:
                return leave(0)                                        # a waiting task gives the processor away
            return ret(0)
        if name in ('tk_ext_tsk', 'tk_exd_tsk'):
            st['worker']['alive'] = False; st['worker']['ended'] = True; mu.emu_stop(); return
        if name == 'file_path':
            mu.mem_write(a[0], struct.pack('<I', a[1])); return ret(0)
        if name == 'file_open':
            path = cstr(struct.unpack('<I', bytes(mu.mem_read(a[0], 4)))[0])
            st['open'] = path; st['files'][path] = b''
            mu.mem_write(a[0] + 8, struct.pack('<I', 5)); return ret(0x04390080)
        if name == 'file_write':
            st['files'][st['open']] += bytes(mu.mem_read(a[1], a[2]))
            mu.mem_write(a[3], struct.pack('<I', a[2])); return ret(0)
        if name == 'file_close':
            st['saves'] = st.get('saves', 0) + 1; return ret(0)
        return ret(0)

    def on_intr(mu_, intno, ud):
        pc = R(UC_ARM_REG_PC)
        site = timer_sites.get(pc - 2) or timer_sites.get(pc)
        if not site:
            st['log'].append(f'exception {intno} at {pc:#x}'); mu.emu_stop(); return
        st['ticks'] += TICK_STEP
        mu.reg_write(UC_ARM_REG_R0 + site[0] if site[0] < 13 else UC_ARM_REG_R0, st['ticks'] & 0xFFFFFFFF)
        mu.reg_write(UC_ARM_REG_R0 + site[1] if site[1] < 13 else UC_ARM_REG_R0, 0)
        if st['worker'] and st['worker']['alive']:                     # a timer read is also a point where tasks switch
            st['goto'] = (pc if pc - 2 in timer_sites else pc + 2) | 1
            mu.emu_stop()

    def on_unmapped(mu_, access, addr, size_, value, ud):
        st['log'].append(f'unmapped access {addr:#x} pc={R(UC_ARM_REG_PC):#x}')
        return False

    def on_scr(mu_, addr, size_, ud):
        mu.reg_write(UC_ARM_REG_R0, 0)
        mu.reg_write(UC_ARM_REG_PC, (addr + 4) | 1)

    mu.hook_add(UC_HOOK_CODE, on_scr, begin=scr_sites[0], end=scr_sites[0])
    for stub_at in list(stub) + [EXIT, GET_OTM, POOL_FREE, POOL_LARGEST]:
        mu.hook_add(UC_HOOK_CODE, on_code, begin=stub_at, end=stub_at)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)

    def save():
        return {r: R(r) for r in REGS}

    def load(regs):
        for r in REGS:
            if r != UC_ARM_REG_PC:
                mu.reg_write(r, regs[r])

    mu.reg_write(UC_ARM_REG_SP, STACK)
    mu.reg_write(UC_ARM_REG_LR, EXIT)
    mu.reg_write(UC_ARM_REG_R0, API)
    mu.reg_write(UC_ARM_REG_CPSR, 0x13 | 0x20)
    pc, thumb = APP + (entry & ~1), 1
    other = None                                                       # the task that is not running: regs, pc, thumb
    try:
        for _ in range(400000):
            st['goto'] = None
            two = st['worker'] and st['worker']['alive']
            mu.emu_start(pc | thumb, 0xFFFFFFF0, count=SLICE if two else 0)
            if st['result'] is not None or st['log']:
                break
            if st['goto'] is not None:
                pc, thumb = st['goto'] & ~1, st['goto'] & 1
            else:
                pc, thumb = R(UC_ARM_REG_PC), (R(UC_ARM_REG_CPSR) >> 5) & 1
            w = st['worker']
            if not w:
                continue
            if w.get('ended'):                                         # the worker left: back to the main task
                w['ended'] = False
                load(other[0]); pc, thumb = other[1], other[2]
                other = None
            elif w['alive']:                                           # switch tasks
                mine = (save(), pc, thumb)
                if other is None:
                    r = w['regs']; nxt = (r, r[UC_ARM_REG_PC], (r[UC_ARM_REG_CPSR] >> 5) & 1)
                else:
                    nxt = other
                load(nxt[0]); pc, thumb = nxt[1], nxt[2]
                other = mine
                st['switches'] += 1
    except UcError as e:
        st['log'].append(f'UcError {e} pc={R(UC_ARM_REG_PC):#x}')

    text = st['files'].get('A:\\HWPROBE.TXT', b'').decode('ascii', 'replace')
    kv0 = dict(l.split('=', 1) for l in text.splitlines() if '=' in l and ' ' not in l.split('=', 1)[0])
    # the undefined-instruction entry of the probe's own vector table, run by hand: the bench cannot make SCR trap
    handler = None
    if 'PROBE_VECTORS' in kv0:
        vec = int(kv0['PROBE_VECTORS'], 16)
        logged = len(st['log'])                                      # Unicorn may run one step past the count
        try:
            mu.reg_write(UC_ARM_REG_CPSR, 0x1B | 0xC0)                # undefined mode, ARM state
            mu.reg_write(UC_ARM_REG_SPSR, 0x13 | 0x20 | 0xC0)         # came from Thumb, supervisor
            mu.reg_write(UC_ARM_REG_LR, APP + 0x102)                  # instruction at APP+0x100, Thumb: +2
            mu.reg_write(UC_ARM_REG_R12, 0)
            mu.emu_start(vec + 4, 0xFFFFFFF0, count=4)
            handler = (R(UC_ARM_REG_PC), R(UC_ARM_REG_R12), R(UC_ARM_REG_CPSR) & 0x3F)
            del st['log'][logged:]
        except UcError as e:
            handler = str(e)
    crc = {l.split()[1]: l.split()[2] for l in text.splitlines() if l.startswith('CRC 1')}
    crc_ok = len(crc) == 112 and all(
        v == '%08X' % zlib.crc32(bytes(mu.mem_read(int(k, 16), 0x10000))) for k, v in crc.items())
    ramwrite = [l for l in text.splitlines() if l.startswith('RAMWRITE ') and 'writing' not in l]
    boot = st['files'].get('A:\\HWBOOT.BIN', b'')
    bootcrc = {l.split()[1]: l.split()[2] for l in text.splitlines() if l.startswith('BOOTCRC ')}
    samples = [l for l in text.splitlines() if l.startswith('MHZ_X10_SAMPLE ')]
    regs = [l for l in text.splitlines() if l.startswith('REG 200')]
    top = [l for l in text.splitlines() if l.startswith(('REG 2B', 'REG 28'))]
    groups = [l for l in text.splitlines() if l.startswith('REGGROUP ')]
    irqs = [l for l in text.splitlines() if l.startswith('IRQ ') and 'PRIO=' in l]
    open(args[2], 'w', newline='').write(text)
    kv = dict(l.split('=', 1) for l in text.splitlines() if '=' in l and ' ' not in l.split('=', 1)[0])
    alias = {l.split()[1]: ' '.join(l.split()[4:]) for l in text.splitlines() if l.startswith('ALIAS BIT') and 'reading' not in l}
    maps = [l for l in text.splitlines() if l.startswith('MAP ') and l[4] in '0123456789ABCDEF']
    report = dict(result=hex(st['result']) if st['result'] is not None else None, log=st['log'], saves=st.get('saves'),
                  delays=st['dly'], switches=st['switches'], ram_mb=ram_mb, values=kv, alias=alias, map_lines=len(maps),
                  blocks_left=len(st['blocks']), ended=text.rstrip().endswith('== END'),
                  largest_malloc_tried=max(st['mallocs']) if st['mallocs'] else 0)
    open(args[3], 'w').write(json.dumps(report, indent=1))
    checks = {
        'returned 0x600d': st['result'] == 0x600D,
        'log complete': report['ended'],
        'no heap leak': not st['blocks'],
        'map has the 18 ranges of the stock table': len(maps) == 18,
        'RAM range mapped to the top': any(l.startswith('MAP CD900000-FFFFFFFF S') for l in maps),
        'GIC: 2 processors, 288 lines': kv.get('GIC_CPUS') == '2' and kv.get('GIC_LINES') == '288',
        'timer rate': kv.get('TIMER_HZ_MEASURED', '').startswith('48'),
        'chain frequency = the model figure': kv.get('CORE_MHZ_X10_BY_CHAIN') == str(126000 * (int(kv.get('CNTFRQ', '0'), 16) // 100000) // TICK_STEP),
        'worker ran and ended': kv.get('WORKER_ENDED') == '1' and int(kv.get('SPIN_WORKER', '0')) > 0,
        'cores in the cluster reported': kv.get('CORES_IN_CLUSTER') == '1',      # the Unicorn model has one
        'GIC: one line per enabled interrupt': len(irqs) == int(kv.get('GIC_ENABLED_LINES', '-1')) == 33
                                               and 'IRQ 40 PRIO=A0 TARGET=03 EDGE=1 GROUP=0' in irqs,
        'per-core registers of the core we run on': 'CPU0_MPIDR' in kv and 'CPU0_GICD_ISENABLER0' in kv,
        'code CRC: 112 blocks equal zlib': crc_ok,
        'RAM write: every address above the window answers RAM': len(ramwrite) == 4 and all(l.endswith(' RAM') for l in ramwrite),
        'RAM write: each word holds its OLD value again': not any(
            bytes(mu.mem_read(int(l.split()[1], 16), 4)) != struct.pack('<I', int(l.split('OLD=')[1][:8], 16))
            for l in ramwrite),
        'secure state reported (bench answers SCR = 0)': 'STATE=SECURE' in text and kv.get('SCR_READ_UNDEFINED') == '0',
        'undefined-instruction entry returns past the instruction in Thumb with r12 = 1': handler == (APP + 0x104, 1, 0x33),
        'VBAR put back': cp(mu, 12, 0, 0, 0) == vbar0,

        'stage 14: vector table 32-byte aligned (copied when the image is not)':
            'PROBE_VECTORS' in kv and int(kv['PROBE_VECTORS'], 16) % 32 == 0 and int(kv['PROBE_VECTORS'], 16) != 0,
        'stage 15: A:\\HWBOOT.BIN = 256 KiB of 0x10000000 as mapped': boot == bytes(mu.mem_read(0x10000000, 0x40000))
                                                                     and kv.get('BOOT_DUMP_SAVED') == '1',
        'stage 15: BOOTCRC lines equal zlib of the dump': len(bootcrc) == 4 and all(
            v == '%08X' % zlib.crc32(boot[int(k, 16) - 0x10000000:int(k, 16) - 0x10000000 + 0x10000])
            for k, v in bootcrc.items()),
        'stage 16: 8 frequency samples': len(samples) == 8,
        'stage 17: every listed register read as a device word': len(regs) == 122
                                                                 and all('=' in l for l in regs),
        'stage 17: log saved before every 4 KiB group (9 per window)':
            len([g for g in groups if g.split()[1].startswith('200')]) == 18,
        'stage 18: 80 TOP / reset / 0x28000000 words read, 5 saved groups':
            len(top) == 80 and all('=' in l for l in top) and len(groups) == 23
            and 'REG 2B200218=12345678' in top,
        'stage 19: speeds with stock, prefetch and restored ACTLR':
            all(f'{p}_MEMCPY_4MB_MB_PER_S' in kv and f'{p}_READ_4MB_MB_PER_S' in kv for p in ('STOCK', 'PREFETCH', 'BACK')),
        'stage 19: ACTLR written back on every core': kv.get('ACTLR_RESTORED_OK') == '1'
                                                      and kv.get('CPU0_ACTLR_BACK') == kv.get('CPU0_ACTLR_STOCK')
                                                      and cp(mu, 1, 0, 0, 1) == int(kv.get('CPU0_ACTLR_STOCK', '-1'), 16),
        'heap: both pools reported': 'POOL0 ID=01000001 BASE=C2A00000 SIZE_KB=102400 FREE_KB=30720 LARGEST_KB=22528' in text
                                     and 'POOL1 ID=01000002 BASE=C9000000 SIZE_KB=8192 FREE_KB=3072 LARGEST_KB=1024' in text,
    }
    expect = {}
    probe = int(kv.get('PROBE_PA', '0'), 16)
    for bit in range(24, 32):
        c = probe ^ (1 << bit)
        if c < 0x80000000:
            expect[f'BIT{bit}'] = 'NOT MAPPED'
        else:
            expect[f'BIT{bit}'] = 'ALIAS (SAME RAM)' if (1 << bit) % (ram_mb << 20) == 0 else 'OTHER MEMORY'
    checks['alias verdicts match the RAM model'] = alias == expect
    bad = [k for k, v in checks.items() if not v]
    for k, v in checks.items():
        print(('PASS ' if v else 'FAIL ') + k)
    if alias != expect:
        print(' got', alias, '\n want', expect)
    print('ACTLR stock/prefetch/back:', kv.get('CPU0_ACTLR_STOCK'), kv.get('CPU0_ACTLR_PREFETCH'), kv.get('CPU0_ACTLR_BACK'))
    print(json.dumps(dict(result=report['result'], log=st['log'], saves=report['saves'], switches=st['switches'],
                          handler=handler, ramwrite=ramwrite)))
    sys.exit(1 if bad else 0)


main()
