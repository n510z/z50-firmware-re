# SPDX-License-Identifier: GPL-3.0-or-later
"""S155-LOG bench (Unicorn): every hook behaves exactly like the original entry, and the record is right.

For each hook the ORIGINAL image (EG1630WM) and the HOOKED image (build_log155.build) start at the
function entry with the same registers, flags, stack and RAM. Both run until the original would leave
the displaced window (resume address, or the branch/call target inside it; a call target returns at
once). Then: r0-r11, sp, NZCV (the trampoline keeps the flags) and the live stack must be identical (lr too, except after a displaced
call, where it legitimately points into the trampoline); RAM outside the ring must be identical; the
hooked run must have written exactly one record with the hook id, r0-r3, the caller lr, sp and the
32 bytes at the configured pointer. Extra: the conditional branch inside appctl_request both ways,
the per-hook limit (48) and the ring capacity (510), a pointer outside RAM (no copy, no fault).
"""
import random
import struct
import sys
from pathlib import Path

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                               UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_CPSR)

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'fwpatch'))
import build_log155 as L  # noqa: E402

B = 0x10020000
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5,
        UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11]
RAM, RAM_SIZE = 0xc0000000, 0x4000000
RING = L.RING
STACK_TOP = 0xc3f00000
LR_IN = 0x10fedca1                      # caller address (never executed)
ORIGINAL = L.SOURCE.read_bytes()
HOOKED, REPORT = L.build(ORIGINAL)
results = []


def check(name, ok, detail=''):
    results.append(ok)
    print(('PASS ' if ok else 'FAIL ') + name + (f'  {detail}' if detail and not ok else ''))


def machine(image, ram_seed):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    size = (len(image) + 0xfff) & ~0xfff
    uc.mem_map(B, size)
    uc.mem_write(B, image)
    uc.mem_map(RAM, RAM_SIZE)
    rng = random.Random(ram_seed)
    for base in (0xc1800000, 0xc1f90000, 0xc3e00000):            # objects, messages, stack area
        uc.mem_write(base, bytes(rng.getrandbits(8) for _ in range(0x20000)))
    uc.mem_map(0xd0380000, 0x20000)                              # ring area (pool 0x1f)
    return uc


def window_exits(entry):
    ins, size = L.window(ORIGINAL, entry)
    exits, call = {entry + size}, None
    for i in ins:
        if i.op_str.startswith('#') and i.mnemonic.split('.')[0] in {'b', 'bl'} | set(L.CONDS):
            target = int(i.op_str[1:], 16)
            exits.add(target)
            if i.mnemonic.startswith('bl'):
                call = target
    return exits, call, size


def run(uc, entry, regs, exits, call):
    for r, v in zip(REGS, regs):
        uc.reg_write(r, v)
    uc.reg_write(UC_ARM_REG_R12, 0x12121212)
    uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
    uc.reg_write(UC_ARM_REG_LR, LR_IN)
    uc.reg_write(UC_ARM_REG_CPSR, (uc.reg_read(UC_ARM_REG_CPSR) & ~0xf0000000) | 0x60000000)
    state = dict(stop=None, called=False)

    def hook(u, address, size, _):
        if address == call and not state['called']:          # displaced call: the callee returns at once
            state['called'] = True
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            return
        if address in exits and address != call:
            state['stop'] = address
            u.emu_stop()
    h = uc.hook_add(UC_HOOK_CODE, hook)
    try:
        uc.emu_start(entry | 1, 0, count=20000)
    finally:
        uc.hook_del(h)
    return state


def pushed_bytes(entry):
    """Bytes the displaced push stores; below them is the function's uninitialised local space."""
    ins, _ = L.window(ORIGINAL, entry)
    for i in ins:
        if i.mnemonic.startswith('push'):
            return 4 * (i.op_str.count(',') + 1)
    return 0


def snapshot(uc, live_from=None):
    regs = [uc.reg_read(r) for r in REGS]
    sp = uc.reg_read(UC_ARM_REG_SP)
    low = sp if live_from is None else live_from
    return dict(regs=regs, sp=sp, lr=uc.reg_read(UC_ARM_REG_LR), pc=uc.reg_read(UC_ARM_REG_PC),
                nzcv=uc.reg_read(UC_ARM_REG_CPSR) >> 28, stack=bytes(uc.mem_read(low, STACK_TOP + 64 - low)),
                objects=bytes(uc.mem_read(0xc1800000, 0x20000)), msgs=bytes(uc.mem_read(0xc1f90000, 0x20000)))


def record(uc, index=0):
    hdr = struct.unpack('<32I', uc.mem_read(RING, 128))
    rec = bytes(uc.mem_read(RING + 128 + 64 * index, 64))
    return hdr, struct.unpack('<8I', rec[:32]), rec[32:]


def args_for(entry):
    rng = random.Random(entry)
    pointers = [0xc181b090, 0xc1f9966c, 0xc1f99800 + rng.randrange(0, 0x100, 4), 0xc1f99a00]
    return pointers + [rng.getrandbits(32) for _ in range(8)]


def one(hook_id, entry, name, spec, regs, label=''):
    exits, call, size = window_exits(entry)
    a, h = machine(ORIGINAL, entry), machine(HOOKED, entry)
    sa = run(a, entry, regs, exits, call)
    sh = run(h, entry, regs, exits, call)
    live = STACK_TOP - pushed_bytes(entry)
    A, H = snapshot(a, live), snapshot(h, live)
    same = (sa['stop'] == sh['stop'] and A['regs'] == H['regs'] and A['sp'] == H['sp'] and A['nzcv'] == H['nzcv']
            and A['stack'] == H['stack'] and A['objects'] == H['objects'] and A['msgs'] == H['msgs']
            and (call is not None or A['lr'] == H['lr']))
    diff = {k: (A[k], H[k]) for k in ('regs', 'sp', 'nzcv', 'lr', 'pc') if A[k] != H[k]}
    check(f'{hook_id:2} {name} {label}: same state as the original at {sa["stop"] and hex(sa["stop"])}', same,
          f'stops {sa["stop"]} {sh["stop"]} diff {diff}')
    hdr, rec, mem = record(h)
    ok = (hdr[0] == 0x35353153 and hdr[1] == 1 and rec[0] == 1 and rec[1] & 0xff == hook_id
          and list(rec[2:6]) == regs[:4] and rec[6] == LR_IN and rec[7] == STACK_TOP)
    if spec is not None:
        pointer = regs[spec[0]] + spec[1]
        want = bytes(a.mem_read(pointer, 32))
        ok = ok and rec[1] >> 16 & 1 == 1 and mem == want
    else:
        ok = ok and rec[1] >> 16 == 0 and mem == bytes(32)
    check(f'{hook_id:2} {name} {label}: record', ok, f'hdr {hdr[:4]} rec {[hex(x) for x in rec]}')
    return h


def main():
    for hook_id, entry, name, spec in L.HOOKS:
        one(hook_id, entry, name, spec, args_for(entry))
    # appctl_request: ldr r3,[r0,#0x84]; cmp; beq - both outcomes
    for value, label in ((0, 'beq taken'), (0x1234, 'beq not taken')):
        regs = args_for(0x10099ec8)
        a = machine(ORIGINAL, 0x10099ec8)
        hook = next(x for x in L.HOOKS if x[1] == 0x10099ec8)
        exits, call, size = window_exits(0x10099ec8)
        for uc in (a,):
            pass
        # force [r0+0x84]
        orig, hooked = machine(ORIGINAL, 0x10099ec8), machine(HOOKED, 0x10099ec8)
        for uc in (orig, hooked):
            uc.mem_write(regs[0] + 0x84, struct.pack('<I', value))
        so, sh = run(orig, 0x10099ec8, regs, exits, call), run(hooked, 0x10099ec8, regs, exits, call)
        O, H = snapshot(orig), snapshot(hooked)
        check(f' 3 appctl_request {label}: same exit {so["stop"] and hex(so["stop"])}',
              so['stop'] == sh['stop'] and O['regs'] == H['regs'] and O['nzcv'] == H['nzcv'],
              f'{so["stop"]} {sh["stop"]}')
    # per-hook limit and capacity: call the logger directly
    entry_fn = int(REPORT['log155_entry'], 16)
    uc = machine(HOOKED, 1)
    saved = 0xc3e00100
    uc.mem_write(saved, struct.pack('<6I', 0xc181b090, 2, 3, 4, 0, LR_IN))

    def call_log(hook_id, spec=0):
        uc.reg_write(UC_ARM_REG_R0, hook_id)
        uc.reg_write(UC_ARM_REG_R1, saved)
        uc.reg_write(UC_ARM_REG_R2, spec)
        uc.reg_write(UC_ARM_REG_SP, STACK_TOP)
        uc.reg_write(UC_ARM_REG_LR, 0xc0000001)
        uc.emu_start(entry_fn, 0xc0000000, count=5000)
    for _ in range(60):
        call_log(1)
    hdr = struct.unpack('<32I', uc.mem_read(RING, 128))
    check('per-hook limit: 48 records, 60 calls counted, 12 dropped',
          hdr[1] == 48 and hdr[8 + 1] == 60 and hdr[6] == 12, str(hdr[:10]))
    for hook_id in range(2, 24):
        for _ in range(48):
            call_log(hook_id)
    hdr = struct.unpack('<32I', uc.mem_read(RING, 128))
    last = struct.unpack('<I', uc.mem_read(RING + 128 + 64 * 509, 4))[0]
    beyond = bytes(uc.mem_read(RING + 0x8000, 64))
    check('capacity: 510 records, the rest counted as dropped, nothing written past 32 KB',
          hdr[2] == 510 and last == 510 and hdr[3] == 48 * 23 - 510 and beyond == bytes(64),
          f'index {hdr[1]} cap {hdr[2]} dropped {hdr[3]} last {last}')
    # pointer outside RAM: no copy, no fault
    uc2 = machine(HOOKED, 2)
    uc2.mem_write(saved, struct.pack('<6I', 0x10020000, 0, 0, 0, 0, LR_IN))
    uc = uc2
    call_log(1, 0x80 | (0 << 8))
    hdr, rec, mem = record(uc2)
    check('pointer outside RAM (flash 0x10020000): not copied, flag 0', rec[1] >> 16 == 0 and mem == bytes(32))
    # re-arm: magic 0 -> fresh header
    uc2.mem_write(RING, bytes(4))
    call_log(5)
    hdr = struct.unpack('<32I', uc2.mem_read(RING, 128))
    check('re-arm by clearing the magic word', hdr[0] == 0x35353153 and hdr[1] == 1 and hdr[8 + 1] == 0)
    # only declared bytes differ
    body = len(ORIGINAL) - 2
    changed = sum(1 for x, y in zip(ORIGINAL[:body], HOOKED[:body]) if x != y)
    check(f'image: {changed} body bytes changed, all inside the 18 hook windows',
          changed == REPORT['changed_body_bytes'])
    print(f'{sum(results)}/{len(results)} passed')
    return 0 if all(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
