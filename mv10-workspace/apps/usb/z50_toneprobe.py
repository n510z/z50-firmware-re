# SPDX-License-Identifier: GPL-3.0-or-later
"""Tone-module probe: does calculation module 0 (id 0x43100002) run in movie mode? READ-ONLY.

Reads RAM through the S70R debugger already on the camera (FEE2 words via emulator/tools/z50_usb
DebugClient). Nothing is written to the camera, no recording is started, no property is set.

What is read (docs/11-LUT-LOG-PLUGINS-RU.md, section 2):
  work      0xc1f22d54..0xc1f23c00  work tables of the tone module (bss)
  registry  0xc18115c0, 27 words    module getter table
  objects   27 x 9 words            module objects (found through the image, checked against RAM)
  matrices  0xc180f30c, 0xa0 bytes  RGB->YCbCr rows with saturation steps
  queue     0xc1f527d8, 0x60 bytes  dispatcher queue / worker state
  srctab    0x10643820, 0x40 bytes  first words of the tone source tables (RAM copy of the image)

Procedure (camera in MOVIE mode, USB = MTP, live view on):
  python -B z50_toneprobe.py snap std1      # Picture Control = Standard
  python -B z50_toneprobe.py snap std2      # nothing changed: baseline noise
  ... set Picture Control = Flat on the camera ...
  python -B z50_toneprobe.py snap flat
  ... set Picture Control = Monochrome ...
  python -B z50_toneprobe.py snap mono
  python -B z50_toneprobe.py diff std1 std2 flat mono

Verdict printed by diff: work tables that differ between settings but not inside the baseline pair
mean the tone module recalculates in movie mode. `--fake` runs everything against the firmware image
instead of a camera (script self-test only, proves nothing about the camera).
"""
import argparse
import json
import struct
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
USB_TOOLS = Path('Z:/proshivka/emulator/tools/z50_usb')
IMAGE = Path('Z:/proshivka/emulator/firmware/extracted/z50-eg-stock.bin')
OUT = Path(__file__).resolve().parents[2] / 'evidence' / 'camera' / 'toneprobe'

IMAGE_BASE = 0x10020000
DATA_DELTA = 0xAFAF29EC                  # RAM address of .data = image address + delta
DATA_RAM = (0xC1800000, 0xC1901A00)
REGISTRY, MODULES = 0xC18115C0, 27
TONE_OBJECT = 0xC180F2A4
REGIONS = [('work', 0xC1F22D50, 0xEB0), ('registry', REGISTRY, MODULES * 4), ('matrices', 0xC180F300, 0xB0),
           ('queue', 0xC1F527D0, 0x70), ('srctab', 0x10643820, 0x40)]


class ImageMemory:
    """The stock image as if it were camera memory: code and .data initial values, zeros elsewhere."""

    def __init__(self):
        self.image = IMAGE.read_bytes()

    def read(self, address, length):
        if DATA_RAM[0] <= address < DATA_RAM[1]:
            address -= DATA_DELTA
        offset = address - IMAGE_BASE
        if 0 <= offset and offset + length <= len(self.image):
            return self.image[offset:offset + length]
        return bytes(length)


FLOW = Path('Z:/proshivka/emulator/reports/server-research/mmio_flow.jsonl')
WIDE_BLOCKS = (0x2006, 0x2038, 0x203c, 0x2020, 0x2402)   # 0x2016/0x2017/0x202c dropped USB on camera: never read
WIDE_RAM = ('ispctl', 0xC261D000, 0x2000)                # state of the ISP control module 0x100c7000..0x100cb400


def wide_groups():
    """16-byte groups the firmware itself writes with constant addresses (same rule as z50_mmio_scan.py)."""
    seen = set()
    for line in FLOW.open(encoding='utf-8'):
        a = json.loads(line).get('addr_const')
        if a and (int(a, 16) >> 16) in WIDE_BLOCKS and not 0x20068000 <= int(a, 16) < 0x2006C000:
            seen.add(int(a, 16) & ~15)
    return sorted(seen)


ISP_REGION = ('isp', 0x20068000, 0x4000)   # capture/ISP registers, inside the debugger's default word whitelist


class CameraMemory:
    def __init__(self, client):
        self.client = client

    def read(self, address, length):
        if address >> 28 == 2:              # registers: four-word FEE2 reads only
            from z50_debug import MMIO_SCAN_RANGES
            self.client.extra_ranges = MMIO_SCAN_RANGES
            return b''.join(self.client.words(a) for a in range(address, address + length, 16))[:length]
        return self.client.ram(address, length)


def words(data):
    return list(struct.unpack('<%dI' % (len(data) // 4), data[:len(data) & ~3]))


def module_objects(memory, registry_words, image):
    """Each getter is `ldr r0, [pc, #imm]; bx lr`: take the object address from the image literal."""
    objects = []
    for index, getter in enumerate(registry_words):
        entry = dict(index=index, getter=hex(getter))
        code_at = (getter & ~1) - IMAGE_BASE
        if not (getter & 1) or not 0 <= code_at < len(image.image) - 8:
            entry['error'] = 'getter is not a Thumb address inside the image'
            objects.append(entry)
            continue
        ins, ret = struct.unpack_from('<HH', image.image, code_at)
        if ins >> 11 != 0b01001 or ret != 0x4770:
            entry['error'] = f'unexpected getter code {ins:04x} {ret:04x}'
            objects.append(entry)
            continue
        literal = (((getter & ~1) + 4) & ~3) + (ins & 0xFF) * 4
        address = struct.unpack_from('<I', image.image, literal - IMAGE_BASE)[0]
        live = memory.read(address, 0x24)
        stock = image.read(address, 0x24)
        entry.update(object=hex(address), hex=live.hex(), id=hex(words(live)[8]), exec=hex(words(live)[5]),
                     sync=hex(words(live)[7]), equals_image=live == stock)
        objects.append(entry)
    return objects


def cmd_snap(a):
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f'{a.label}.json'
    if target.exists() and not a.force:
        raise SystemExit(f'{target} exists; pick another label or add --force')
    image = ImageMemory()
    report = dict(kind='tone_module_probe', label=a.label, read_only=True, fake=a.fake,
                  local_time=time.strftime('%Y-%m-%d %H:%M:%S'), regions={})

    def take(memory):
        t0 = time.monotonic()
        for name, address, length in REGIONS + ([ISP_REGION] if a.isp else []):
            data = memory.read(address, length)
            report['regions'][name] = dict(address=hex(address), length=length, hex=data.hex())
            print(f'  {name:9s} {address:#010x} +{length:#x} read', flush=True)
        if a.wide:
            name, address, length = WIDE_RAM
            report['regions'][name] = dict(address=hex(address), length=length, hex=memory.read(address, length).hex())
            print(f'  {name:9s} {address:#010x} +{length:#x} read', flush=True)
            groups, refused = {}, {}
            for g in wide_groups():
                if (g >> 16) in refused:
                    continue
                try:
                    groups[hex(g)] = memory.read(g, 16).hex()
                except Exception as error:               # block not whitelisted by this firmware: skip it whole
                    refused[g >> 16] = repr(error)[:160]
            report['groups'], report['refused_blocks'] = groups, {hex(k): v for k, v in refused.items()}
            print(f'  wide      {len(groups)} register groups read, refused blocks: {sorted(report["refused_blocks"])}', flush=True)
        registry = words(bytes.fromhex(report['regions']['registry']['hex']))
        report['registry_equals_image'] = registry == words(image.read(REGISTRY, MODULES * 4))
        report['objects'] = module_objects(memory, registry, image)
        report['seconds'] = round(time.monotonic() - t0, 2)

    if a.fake:
        take(image)
    else:
        sys.path.insert(0, str(USB_TOOLS))
        from z50_ptp import WpdCamera
        from z50_debug import DebugClient
        with WpdCamera(require_vid='vid_04b0&pid_0444') as camera:
            client = DebugClient(camera)
            client.ram_via_words = True
            report['identify'] = client.probe()
            report['props'] = {hex(c): client.property(c) for c in (0xd1a6, 0xd0a0)}
            print('identify', report['identify'], 'props', report['props'], flush=True)
            take(CameraMemory(client))
    target.write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8')
    tone = next((o for o in report['objects'] if o.get('object') == hex(TONE_OBJECT)), None)
    print(f'saved {target} in {report["seconds"]} s')
    print('registry equals image:', report['registry_equals_image'])
    print('objects equal image:', sum(1 for o in report['objects'] if o.get('equals_image')), 'of', MODULES)
    print('tone object:', tone and {k: tone[k] for k in ('id', 'exec', 'sync', 'equals_image')})
    work = bytes.fromhex(report['regions']['work']['hex'])
    print('work tables non-zero bytes:', sum(1 for b in work if b), 'of', len(work))


def changed_ranges(a, b, base):
    """Word-level difference as merged address ranges."""
    wa, wb = words(a), words(b)
    out, start = [], None
    for i in range(len(wa) + 1):
        differ = i < len(wa) and wa[i] != wb[i]
        if differ and start is None:
            start = i
        elif not differ and start is not None:
            out.append((base + 4 * start, base + 4 * i))
            start = None
    return out


def cmd_diff(a):
    snaps = {}
    for label in a.labels:
        path = OUT / f'{label}.json'
        if not path.exists():
            raise SystemExit(f'no snapshot {path}')
        snaps[label] = json.loads(path.read_text(encoding='utf-8'))
    labels = a.labels
    totals = {}
    noisy = {}                               # region -> addresses that differ inside the first (baseline) pair
    for pair, (first, second) in enumerate(zip(labels, labels[1:])):
        print(f'== {first} -> {second}' + (' (baseline: words that move here are treated as noise below)' if not pair else ''))
        for name, address, length in REGIONS + [ISP_REGION, WIDE_RAM]:
            if name not in snaps[first]['regions'] or name not in snaps[second]['regions']:
                continue
            da = bytes.fromhex(snaps[first]['regions'][name]['hex'])
            db = bytes.fromhex(snaps[second]['regions'][name]['hex'])
            ranges = changed_ranges(da, db, address)
            moved_words = {x for lo, hi in ranges for x in range(lo, hi, 4)}
            if not pair:
                noisy[name] = moved_words
            quiet = sorted(moved_words - noisy.get(name, set()))
            count = len(moved_words)
            totals[(first, second, name)] = count
            shown = ', '.join(f'{lo:#x}..{hi:#x}' for lo, hi in ranges[:8]) + (' ...' if len(ranges) > 8 else '')
            print(f'  {name:9s} {count:4d} of {length // 4} words differ  {shown}')
            if pair and quiet:
                wa, wb = words(da), words(db)
                print(f'            {len(quiet)} outside baseline noise:')
                for x in quiet[:a.show]:
                    i = (x - address) // 4
                    print(f'              {x:#010x}: {wa[i]:08x} -> {wb[i]:08x}')
                if len(quiet) > a.show:
                    print(f'              ... {len(quiet) - a.show} more')
        ga, gb = snaps[first].get('groups'), snaps[second].get('groups')
        if ga and gb:
            moved_words = set()
            for key in ga.keys() & gb.keys():
                for i, (x, y) in enumerate(zip(words(bytes.fromhex(ga[key])), words(bytes.fromhex(gb[key])))):
                    if x != y:
                        moved_words.add((int(key, 16) + 4 * i, x, y))
            addresses = {m[0] for m in moved_words}
            if not pair:
                noisy['groups'] = addresses
            quiet = sorted(m for m in moved_words if m[0] not in noisy.get('groups', set()))
            print(f'  wide      {len(addresses):4d} of {4 * len(ga.keys() & gb.keys())} words differ')
            if pair and quiet:
                print(f'            {len(quiet)} outside baseline noise:')
                for x, old, new in quiet[:a.show]:
                    print(f'              {x:#010x}: {old:08x} -> {new:08x}')
                if len(quiet) > a.show:
                    print(f'              ... {len(quiet) - a.show} more')
    for label in labels:
        s = snaps[label]
        bad = [o['index'] for o in s['objects'] if not o.get('equals_image')]
        work = bytes.fromhex(s['regions']['work']['hex'])
        print(f'{label}: registry==image {s["registry_equals_image"]}, objects differing from image {bad}, '
              f'work non-zero {sum(1 for b in work if b)}')
    if len(labels) >= 3:
        baseline = totals[(labels[0], labels[1], 'work')]
        moved = [totals[(x, y, 'work')] for x, y in zip(labels[1:], labels[2:])]
        print(f'work tables: baseline pair {baseline} words, after setting changes {moved}')
        if all(snaps[x]['fake'] for x in labels):
            print('VERDICT: none (fake snapshots from the image)')
        elif max(moved) > max(8, 4 * baseline):
            print('VERDICT: the tone module recalculates when Picture Control changes in this mode')
        elif max(moved) == 0 and baseline == 0:
            print('VERDICT: work tables did not move; the tone module is not used by this mode '
                  '(or only at power-on / in photo mode)')
        else:
            print('VERDICT: unclear, compare the ranges above by hand')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('snap')
    s.add_argument('label')
    s.add_argument('--fake', action='store_true', help='read the firmware image instead of a camera')
    s.add_argument('--force', action='store_true', help='overwrite an existing snapshot')
    s.add_argument('--isp', action='store_true', help='also read registers 0x20068000..0x2006bfff (about 1000 requests)')
    s.add_argument('--wide', action='store_true', help='also read ISP control RAM and firmware-written register groups '
                   'in blocks 0x2006/0x2038/0x203c/0x2020/0x2402')
    s.set_defaults(fn=cmd_snap)
    d = sub.add_parser('diff')
    d.add_argument('labels', nargs='+')
    d.add_argument('--show', type=int, default=40, help='changed words listed per region')
    d.set_defaults(fn=cmd_diff)
    a = p.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()
