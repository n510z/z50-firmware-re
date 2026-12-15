"""Read-only static evidence: Z50 encoder registers and matching Z6 code."""
import json, re, sys, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python-libs'))
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
base = 0x10020000
paths = {m: next((ROOT / m).glob('eg*.payload')) for m in ['Z_50_0260', 'Z_6_0380']}
data = {m: p.read_bytes() for m, p in paths.items()}
d = data['Z_50_0260']
out = {'inputs': {m: {'path': str(paths[m]), 'sha256': hashlib.sha256(b).hexdigest()} for m,b in data.items()}}
def disasm(b, addr):
    return list(cs.disasm(b, addr))
def norm(ins, start, size):
    result=[]
    for i in ins:
        if 0x2e <= i.address-start < 0x38:
            continue  # Branch-skipped alignment and literal pool, not instructions.
        operand=i.op_str
        if i.mnemonic in ('bl','blx'):
            operand='<call>'
        elif i.mnemonic.startswith('b') or i.mnemonic in ('cbz','cbnz'):
            def target(m):
                addr=int(m.group(1),16)
                return '#rel:'+hex(addr-start) if start<=addr<start+size else '#external'
            operand=re.sub(r'#0x([0-9a-f]+)', target, operand)
        result.append((i.mnemonic,operand))
    return result
off, size = 0x28ac10, 0x6ea
ins = disasm(d[off:off+size], base+off)
(ROOT / 'z50-register-writer.disasm.txt').write_text('\n'.join(f'{i.address:08x} {i.bytes.hex():10s} {i.mnemonic:8s} {i.op_str}' for i in ins))
# Find a call-free prefix, then compare the whole function with call targets normalized.
first_call = next(i for i in ins if i.mnemonic in ('bl', 'blx'))
prefix = d[off:first_call.address-base]
hits = [m.start() for m in re.finditer(re.escape(prefix), data['Z_6_0380'])]
matches = []
for h in hits:
    other = disasm(data['Z_6_0380'][h:h+size],base+h)
    a,b = norm(ins,base+off,size),norm(other,base+h,size)
    differences = [{'index':n, 'z50':x, 'z6':y} for n,(x,y) in enumerate(zip(a,b)) if x!=y]
    matches.append({'offset':hex(h),'address':hex(base+h),'instructions':len(other),'differences':differences, 'same_instruction_count':len(a)==len(b)})
    (ROOT / f'z6-register-writer-{h:x}.disasm.txt').write_text('\n'.join(f'{i.address:08x} {i.bytes.hex():10s} {i.mnemonic:8s} {i.op_str}' for i in other))
out['writer_comparison']={'z50_address':hex(base+off),'size':size,'prefix_bytes':len(prefix),'linear_decode_count_including_literal_pool':len(ins),'normalization':'Call/external branch targets ignored; internal branches relative; skipped literal pool +0x2e..+0x37 excluded. This does not prove equivalence of callees.','z6_candidates':matches}
out['mmio']={'thunk_bytes':d[0x29f612:0x29f616].hex(),'writer_bytes':d[0x29ed04:0x29ed0a].hex(),'literal_address':'0x102bee28','literal_value':hex(int.from_bytes(d[0x29ee28:0x29ee2c],'little'))}
source = (ROOT.parent/'firewere/firmware/auto/lib/efiutils/102aac10_FUN_102aac10.c').read_text()
calls = re.findall(r'FUN_102bf612\((0x[0-9a-f]+),(.*?)\);',source,re.S)
out['register_expressions']=[{'offset':o,'address':hex(0x24070000+int(o,16)),'expression':' '.join(e.split())} for o,e in calls]
(ROOT/'stage3-register-trace.json').write_text(json.dumps(out,indent=2))
print(json.dumps({k:v for k,v in out.items() if k!='register_expressions'},indent=2))
print('Literal register writes:',len(calls))
