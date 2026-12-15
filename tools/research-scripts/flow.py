import struct, sys
from capstone import *
from capstone.arm import *

DATA = open(r'Z:/proshivka/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN','rb').read()
BASE = 0
md_arm = Cs(CS_ARCH_ARM, CS_MODE_ARM | CS_MODE_LITTLE_ENDIAN); md_arm.detail=True
md_thumb = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_LITTLE_ENDIAN); md_thumb.detail=True

visited = {}   # addr -> (mode, mnem, bytes)
queue = []     # (addr, mode, origin)
lit_known = {} # addr -> value (literal pool words we identified)

def get_md(mode): return md_arm if mode=='arm' else md_thumb

def enqueue(addr, mode, origin):
    if addr is None: return
    if addr < 0 or addr+4 > len(DATA): return
    if addr in visited and visited[addr][0]==mode: return
    queue.append((addr, mode, origin))

def disasm_one(addr, mode):
    md = get_md(mode)
    size = 4 if mode=='arm' else 2
    # try 4 bytes for arm; thumb 2 then 4
    code = DATA[addr:addr+4]
    if mode=='thumb':
        ins = None
        for try_size in (4,2):
            try:
                i = next(md.disasm(DATA[addr:addr+try_size], addr))
                if i.size==try_size or True:
                    ins = i; break
            except StopIteration:
                continue
        if ins is None: return None
        return ins
    else:
        try:
            ins = next(md.disasm(code, addr))
            return ins
        except StopIteration:
            return None

start = int(sys.argv[1],16) if len(sys.argv)>1 else 0x12650
mode = sys.argv[2] if len(sys.argv)>2 else 'arm'
enqueue(start, mode, 'entry')

funcs = {}  # func start -> set of modes

while queue:
    addr, mode, origin = queue.pop(0)
    # linear sweep within a function until return/branch-away
    n = 0
    while True:
        if addr in visited and visited[addr][0]==mode: break
        ins = disasm_one(addr, mode)
        if ins is None:
            visited[addr]=(mode,'(bad)',DATA[addr:addr+4].hex()); break
        visited[addr]=(mode, ins.mnemonic+' '+ins.op_str, ins.bytes.hex())
        n+=1
        m = ins.mnemonic; ops = ins.op_str
        is_bl = m in ('bl',)
        is_blx = m=='blx'
        is_b  = m.startswith('b') and m not in ('bic','bkpt') and not m.startswith('bx')
        is_bx = m in ('bx','blx') and ops.startswith('r') or m=='bx'
        # unconditional branch targets
        if is_bl or is_blx or is_b:
            # target immediate?
            try:
                tgt = ins.operands[0].type
                if tgt==ARM_OP_IMM:
                    t = ins.operands[0].imm
                    newmode = mode
                    if is_blx: newmode = 'thumb' if mode=='arm' else 'arm'
                    if is_b and newmode==mode:
                        pass
                    enqueue(t, newmode, '%x'%addr)
                    if is_bl or is_blx:
                        funcs.setdefault(t,set()).add(newmode)
                elif tgt==ARM_OP_REG and is_blx:
                    pass # indirect call: unknown
            except Exception as e:
                pass
        if m in ('bx',) or (m=='blx' and not ops.startswith('#')):
            # branch to register: stop flow (unless bx lr with fallthrough? stop anyway)
            break
        if m.startswith('pop') or m in ('ldmdbeq','ldmfd','ldmia'):
            pass
        if m == 'mov' and ops=='pc, lr':
            break
        if ins.group(CS_GRP_RET) or ins.group(CS_GRP_JUMP) and not is_b:
            break
        # conditional branch: fallthrough continues
        if m in ('b',) :
            break  # unconditional b: stop linear (target enqueued)
        if m.startswith('b') and m[1:] in ('eq','ne','cs','hs','cc','lo','mi','pl','vs','vc','hi','ls','ge','lt','gt','le','al'):
            # conditional branch: enqueue target AND continue fallthrough
            pass
        # advance
        addr = addr + ins.size
        if addr >= len(DATA): break
        n += 0
        if n > 4000: break

out = []
for a in sorted(visited):
    mode, txt, bs = visited[a]
    out.append('%06x %-4s %-12s %s' % (a, mode, bs, txt))
open(r'Z:/proshivka/mv10/tmp/flow_out.txt','w').write('\n'.join(out))
print('visited', len(visited), 'functions', len(funcs))
for f in sorted(funcs): print('func %06x modes=%s' % (f, funcs[f]))
