"""Read-only comparison; validates legacy payloads before extracting modules."""
import hashlib, json, re, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent
sys.path.insert(0, str(BASE/'z50-work/nikon-fw-key-tool'))
import decrypt_firmware as fw

def sha(data): return hashlib.sha256(data).hexdigest()

def known_pair_tables():
    raw = (BASE/'z50-work/Z_50_0260.bin').read_bytes()
    plain = (BASE/'emulator/firmware/extracted/Z_50_0260.decrypted').read_bytes()
    fw.validate_firmware(plain[32:])
    assert len(raw) == len(plain)
    stream = np.bitwise_xor(np.frombuffer(raw[32:],dtype=np.uint8), np.frombuffer(plain[32:],dtype=np.uint8))
    t1 = stream[256:512] ^ stream[256]
    t2 = np.array([stream[a*256] if a else stream[32]^t1[32] for a in range(256)], dtype=np.uint8)
    t3 = np.array([stream[b*65536+256]^t2[1] for b in range(256)],dtype=np.uint8)
    assert fw.decrypt(raw,t1,t2,t3) == plain
    print('Z50 known-pair transform verified byte-for-byte',flush=True)
    return t1,t2,t3

PATTERN = re.compile(rb'[ -~]{6,}')
TERM = re.compile(r'hevc|h[._ -]?26[45]|10.?bit|bit.?depth|n.?log|prores|main10|yuv|ycbcr|venc|videoenc', re.I)

def strings(data):
    return [dict(offset=hex(m.start()),text=m.group().decode('ascii')[:400]) for m in PATTERN.finditer(data) if TERM.search(m.group().decode('ascii'))]

def main():
    tables = known_pair_tables()
    output = []
    inputs = [BASE/'z50-work/Z_50_0260.bin'] + sorted(ROOT.glob('Z*.bin'))
    for path in inputs:
        raw = path.read_bytes()
        row = dict(file=path.name,bytes=len(raw),sha256=sha(raw))
        if raw[32:64] == b' '*32:
            plain = fw.decrypt(raw,*tables)
            modules = fw.validate_firmware(plain[32:])
            row.update(scheme='legacy',validation='directory + all module CRCs + package CRC OK',modules=[])
            dest = ROOT/path.stem
            dest.mkdir(exist_ok=True)
            for name,offset,length in modules:
                data = plain[32+offset:32+offset+length-2]
                hits = strings(data)
                (dest/(name+'.strings.json')).write_text(json.dumps(hits,ensure_ascii=False,indent=2),encoding='utf-8')
                (dest/(name+'.payload')).write_bytes(data)
                row['modules'].append(dict(name=name,body_offset=hex(offset),bytes=len(data),sha256=sha(data),string_hits=len(hits)))
        elif raw[0x260:0x280] == b' '*32:
            row.update(scheme='new-label-at-0x260',validation='not decoded; no module analysis possible')
        else:
            row.update(scheme='unknown',validation='not decoded')
        output.append(row)
        print(json.dumps(row),flush=True)
    (ROOT/'analysis.json').write_text(json.dumps(output,indent=2),encoding='utf-8')

if __name__ == '__main__': main()
