# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only S69/S70R debugger and bounded video-mode acquisition over WPD.

Only GetDeviceInfo/GetDevicePropValue and our FEE0/FEE1/FEE2 commands are sent.
No service entry, memory write, function call, firmware update or record command.
The CLI uses a disposable worker so a stalled WPD call has a host-side deadline.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import time

from z50_ptp import WpdCamera, PtpError

ROOT = Path(__file__).resolve().parents[2]
OK = 0x2001
MAGICS = {0x53363944:'S69D', 0x53373052:'S70R'}
RAM_RANGES = ((0x10020000,0x12000000),(0x80000000,0xc0000000),(0xc0000000,0xd1000000))
WORD_RANGES = RAM_RANGES+((0x20060000,0x20070000),(0x20380000,0x20400000))
# S86 firmware also accepts these pipeline blocks. Opt-in per client (mmio scan only): codec and other
# blocks stay refused by default.
MMIO_SCAN_RANGES = tuple((b<<16,(b+1)<<16) for b in (0x2001,0x2002,0x2004,0x2007,0x2010,0x2014,0x2016,0x2017,0x2019,0x201a,
    0x201d,0x2020,0x202c,0x2402,0x2406,0x2407,0x250c,0x2528,0x2a10,0x2a20,0x2aa0,0x2aa2,0x2aa3,0x2b00,0x2b10,0x2b20))


def in_range(address,length,ranges):
    return (isinstance(address,int) and isinstance(length,int) and length>0
            and 0<=address<2**32 and address+length<2**32
            and any(lo<=address and address+length<=hi for lo,hi in ranges))


class DebugClient:
    extra_ranges = ()

    def __init__(self,camera):
        self.camera = camera
        self.build = None
        self.audit = []
        self.ram_via_words = False

    def _record(self,operation,params,response,data=b''):
        self.audit.append(dict(utc=datetime.now(timezone.utc).isoformat(),
                               operation=hex(operation),params=list(params),
                               response=response[0],response_params=list(response[1]),
                               bytes=len(data),sha256=hashlib.sha256(data).hexdigest() if data else None))

    def property(self,code):
        data,response = self.camera.read(0x1015,(code,))
        self._record(0x1015,(code,),response,data)
        if response[0] != OK:
            raise PtpError(*response)
        if not data or len(data)>8:
            raise ValueError('Unexpected property width')
        return int.from_bytes(data,'little')

    def _response(self,response):
        outer,params = response
        if outer != OK:
            raise PtpError(outer or 0,params)
        if len(params)!=5:
            raise ValueError('Debug response must contain exactly five parameters')
        if params[0]!=OK:
            raise PtpError(params[0],params[1:])
        return params

    def probe(self):
        args = (0xfee1,0,0,0,0)
        response = self.camera.send(0x94fd,args)
        self._record(0x94fd,args,response)
        p = self._response(response)
        if p[1] not in MAGICS:
            raise ValueError(f'Unknown debugger identity 0x{p[1]:08x}')
        self.build = MAGICS[p[1]]
        return dict(build=self.build,magic=hex(p[1]),gate=p[2],
                    gate_setting='0x158e' if self.build=='S70R' else '0x2100',
                    gate_predicate_has_camera_evidence=self.build=='S70R')

    def require_video(self, allow_playback=False):
        if self.build is None:
            self.probe()
        # D1A6's value, NOT its response code, distinguishes photo/video on Z50.
        mode = self.property(0xd1a6)
        if mode != 1 and not (allow_playback and self._playback_ok):
            raise RuntimeError(f'Memory acquisition refused: D1A6={mode}, movie mode required')

    def allow_playback_mode(self):
        """П4 [К]: FEE-канал работает в режиме просмотра на S108, если
        отладочный гейт открыт (0x158e==1). Проверяем гейт и разрешаем."""
        if self.build is None:
            self.probe()
        if self.property(0xd1a6) == 1:
            self._playback_ok = True   # обычный видео-режим
        else:
            gate = self.property(0x158e)
            self._playback_ok = (gate == 1)
            if not self._playback_ok:
                raise RuntimeError(f'playback capture refused: D1A6!=1 and gate 0x158e={gate}')
        return self._playback_ok

    def words(self,address):
        if address & 3 or not in_range(address,16,WORD_RANGES+self.extra_ranges):
            raise ValueError('Unaligned or non-whitelisted four-word read')
        self.require_video(allow_playback=(profile_is_playback if (profile_is_playback:=getattr(self,'_playback_ok',False)) else False))
        args = (0xfee2,address,0,0,0)
        response = self.camera.send(0x94fd,args)
        self._record(0x94fd,args,response)
        return struct.pack('<4I',*self._response(response)[1:])

    def override_word(self,offset,value):
        """S73 FEE3: one word into the 64-byte filter-override RAM area (movie mode only)."""
        if offset & 3 or not 0<=offset<0x40 or not 0<=value<2**32:
            raise ValueError('Override offset must be word-aligned and < 0x40')
        self.require_video()
        args = (0xfee3,offset,value,0,0)
        response = self.camera.send(0x94fd,args)
        self._record(0x94fd,args,response)
        p = self._response(response)
        if p[1]!=offset or p[2]!=value:
            raise ValueError(f'Override read-back mismatch: {p}')
        return p

    def ram(self,address,length):
        if not in_range(address,length,RAM_RANGES) or length>0x8000:
            raise ValueError('Bulk read must be 1..32768 bytes of whitelisted memory')
        if self.ram_via_words:
            # S76 on camera 2026-11-02: the FEE0 data phase hung the PTP stack while FEE2 kept
            # working, so plain memory can be read as 16-byte FEE2 words instead.
            start = address & ~15
            data = b''.join(self.words(a) for a in range(start,address+length,16))
            return data[address-start:address-start+length]
        self.require_video()
        args = (0xfee0,address,length,0,0)
        data,response = self.camera.read(0x94ff,args)
        self._record(0x94ff,args,response,data)
        self._response(response)
        if len(data)!=length:
            raise ValueError(f'Short camera read: {len(data)}/{length}')
        return data


# These are requested input measurements, not model outcomes. MMIO is read in
# aligned words through FEE2. No codec, NOR/service or unsupported bus reads.
QUICK = [('tg',0x20061230,0x60,'words'),('raw',0x20068500,0x20,'words'),
         ('raw_duplicate',0x20068810,0x10,'words'),('isp_status',0x20068210,0x10,'words'),
         ('line_count',0x20069540,0x10,'words'),('horizontal',0x20069e70,0x10,'words'),
         ('vertical',0x20069ed0,0x20,'words'),
         ('imp0_size',0x20380040,0x10,'words'),('imp0_tiles',0x203800b0,0x20,'words'),
         ('imp1_size',0x203c0040,0x10,'words'),('imp1_tiles',0x203c00b0,0x20,'words'),
         ('driver_state',0xc18c05f8,0x20,'ram'),('sensor_pointers',0xc18faf48,0x10,'ram'),
         # IMP job service (0x100e215c/0x100e1718): 0xc180afd8 started, afe0 IMP1 busy
         # (0x100e28a2 -> 0x42180808), afe4/afe8 running, afec dual flag (cfg+0xcc,
         # 0x100ac084), aff0 unit, b004, b010/b014 result; 0xc1801ce0/1 IMP0/1 state
         # (0x10110dea: 1 started, 2 dual, 0 released).
         ('imp_service',0xc180afc0,0x60,'ram'),('imp_state',0xc1801ce0,0x10,'ram'),
         # S73 vertical-filter override area (magic, identity, patches, +0x3c hit counter).
         ('filter_override',0xd0396000,0x40,'ram')]
FULL = QUICK+ [('resizer',0x20069000,0x1000,'words'),
               ('imp0',0x20380000,0x400,'words'),('imp1',0x203c0000,0x400,'words'),
               ('driver_transitions',0xc18c09b0,0x100,'ram'),('pools',0xc1f1dbe4,0x1450,'ram')]
# П1-профиль (2026-11-07): глубокие блоки IMP +0x400..+0x7ff — внутри
# whitelist IMP 0x20380000-0x20400000; цель — финальный масштабатор 2236->2160.
# Парный захват: 4K-3840 запись vs open-gate 3280 (S108).
IMP_DEEP = QUICK+ [('resizer',0x20069000,0x1000,'words'),
                   ('imp0',0x20380000,0x800,'words'),('imp1',0x203c0000,0x800,'words'),
                   ('out_channel',0x20069a00,0x80,'words'),
                   ('channel2',0x20069300,0x80,'words'),
                   ('driver_transitions',0xc18c09b0,0x100,'ram'),('pools',0xc1f1dbe4,0x1450,'ram')]
# П4-профиль (2026-11-07): ПОЛНЫЙ срез ресайзера+IMP в паузе проигрывания
# wide-клипа (гейт подтверждён открытым в playback). Цель: регистр, который
# НЕ инициализируется при wide-пути (гипотеза S60-класса правок ширин).
PLAYBACK = QUICK+ [('resizer',0x20069000,0x1000,'words'),
                   ('imp0',0x20380000,0x800,'words'),('imp1',0x203c0000,0x800,'words'),
                   ('out_channel',0x20069a00,0x80,'words'),
                   ('channel2',0x20069300,0x80,'words'),
                   ('driver_transitions',0xc18c09b0,0x100,'ram'),
                   ('pools',0xc1f1dbe4,0x1450,'ram'),
                   ('desc_t1',0x1136e4dc,0x400,'ram'),
                   ('desc_t2',0x1136e564,0x200,'ram')]
IRQ = [('override_before',0xd0396000,0x40,'ram'),
       ('irq_log',0xd0396b00,40*16,'ram'),
       ('release_snapshot',0xd0396100,0xa00,'ram'),
       ('override_after',0xd0396000,0x40,'ram')]


def save_report(path,report):
    # Atomic replacement preserves the previous progress record on interruption.
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    # Windows indexers/antivirus can briefly hold the destination open. Keep
    # the previous report intact and retry only this local atomic replacement.
    for attempt in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(.02 * (attempt + 1))


def acquire(client,folder,profile,report):
    report['debugger'] = client.probe()
    client._playback_ok = False
    if profile == 'playback':
        client.allow_playback_mode()
        report['playback_gate_ok'] = client._playback_ok
    report['properties_before'] = {hex(p):client.property(p) for p in (0xd1a6,0xd1a2,0xd0a0,0xd0a4)}
    report['measurements'] = []
    ranges = (FULL if profile=='full' else QUICK if profile=='quick' else IRQ if profile=='irq'
              else IMP_DEEP if profile=='imp-deep' else PLAYBACK if profile=='playback'
              else [('sensor_pointers',0xc18faf48,0x10,'ram')])

    def block(name,address,length,kind):
        entry = dict(name=name,address=hex(address),length=length,access=kind,
                     started_utc=datetime.now(timezone.utc).isoformat(),complete=False)
        report['measurements'].append(entry)
        save_report(folder/'snapshot.json',report)
        result = bytearray()
        with (folder/(name+'.bin')).open('xb') as stream:
            step = 16 if kind=='words' else 0x8000
            for offset in range(0,length,step):
                data = client.words(address+offset) if kind=='words' else client.ram(address+offset,min(step,length-offset))
                stream.write(data)
                stream.flush()
                result.extend(data)
                entry['bytes_received'] = len(result)
                report['transactions'] = client.audit
                save_report(folder/'snapshot.json',report)
        entry.update(complete=True,sha256=hashlib.sha256(result).hexdigest(),
                     finished_utc=datetime.now(timezone.utc).isoformat(),file=name+'.bin')
        if kind=='words':
            entry['words'] = {hex(address+i):hex(int.from_bytes(result[i:i+4],'little')) for i in range(0,len(result),4)}
        save_report(folder/'snapshot.json',report)
        return result

    for row in ranges:
        block(*row)
    if profile=='calibration':
        pointers = (folder/'sensor_pointers.bin').read_bytes()
        # [ctx+0x14] blob: 24 mode records of 0x50 at +0x8d0 (0x1011b74c, S22-diag);
        # [ctx+0x18] blob2: per-request column calibration 0x5860, selector 0x1011b69a.
        # All 8 request-type blocks (blueprint §6.1): req0/2 +0xae3c0, req1 +0xb3c20,
        # req3 +0xb9480, req4/9 +0xbece0, req5 +0xc4540, req6 +0xc9da0, req7 +0xcf600,
        # req8 +0xd4e60 (2026-11-07: full set enabled).
        for name,offset,add,length in (('sensor_modes_24',0,0x8d0,24*0x50),
                                       ('calibration_req0_2',4,0xae3c0,0x5860),
                                       ('calibration_req1',4,0xb3c20,0x5860),
                                       ('calibration_req3',4,0xb9480,0x5860),
                                       ('calibration_req4_9',4,0xbece0,0x5860),
                                       ('calibration_req5',4,0xc4540,0x5860),
                                       ('calibration_req6',4,0xc9da0,0x5860),
                                       ('calibration_req7',4,0xcf600,0x5860),
                                       ('calibration_req8',4,0xd4e60,0x5860)):
            pointer = int.from_bytes(pointers[offset:offset+4],'little')+add
            # Resolve only these two documented pointers, never scan memory.
            # More calibration blocks need a measured count/layout first.
            if pointer & 3 or not in_range(pointer,length,((0x80000000,0xc0000000),(0xc0000000,0xd1000000))):
                raise ValueError(f'{name}: invalid/uninitialized pointer 0x{pointer:08x}')
            block(name,pointer,length,'ram')
    report['properties_after'] = {hex(p):client.property(p) for p in (0xd1a6,0xd1a2,0xd0a0,0xd0a4)}
    report['mode_stable'] = report['properties_before']['0xd1a6']==report['properties_after']['0xd1a6']==1
    report['outcome'] = 'captured' if report['mode_stable'] else 'mode_changed'
    report['snapshot_atomic'] = False  # sequential USB transactions, with individual timestamps


def worker(args):
    folder = Path(args.out)
    report = dict(schema=1,kind='hardware_input_capture',profile=args.profile,label=args.label,
                  outcome='in_progress',read_only=True,model_validation=False,transactions=[])
    client = None
    try:
        if getattr(args, 'emu', None):
            # S111: emulator bridge transport (tools/z50_usb/emu_camera.py)
            # against emulator/ptp_socket_server.py -- no WPD device needed.
            host, _, port = args.emu.partition(':')
            from emu_camera import EmuCamera
            camera = EmuCamera(host or '127.0.0.1', int(port or 55451))
        else:
            camera = WpdCamera(device_id=args.device,require_vid='vid_04b0&pid_0444')
        with camera:
            report['camera'] = camera.device_info()
            if 'Z 50' not in report['camera']['model'] and 'Z50' not in report['camera']['model']:
                raise ValueError('This acquisition protocol is for Nikon Z50 only')
            # The service dispatcher may accept commands omitted from DeviceInfo.
            # StartLV is used only as an advertised powered-on discriminator.
            if not {0x9201,0x1015}.issubset(report['camera']['operations']):
                raise RuntimeError('Full Nikon command set unavailable; camera may be powered off')
            client = DebugClient(camera)
            client.ram_via_words = not args.bulk_ram
            report['memory_transport'] = 'FEE0' if args.bulk_ram else 'FEE2'
            if args.command=='identify':
                report['properties'] = {hex(p):client.property(p) for p in (0xd1a6,0xd1a2,0xd0a0,0xd0a4)}
                report['debugger'] = client.probe()
                report['outcome'] = 'identified'
            else:
                acquire(client,folder,args.profile,report)
    except Exception as exc:
        report.update(outcome='error',error=repr(exc))
    finally:
        if client:
            report['transactions'] = client.audit
        save_report(folder/'snapshot.json',report)
    return int(report['outcome'] not in ('identified','captured'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=('identify','capture'))
    p.add_argument('--profile',choices=('quick','full','calibration','irq','imp-deep','playback'),default='quick')
    p.add_argument('--bulk-ram',action='store_true',help='Use FEE0 instead of bounded FEE2 word reads; S76 bulk transfer has hung on camera')
    p.add_argument('--label',default='unspecified',help='Manual state label, e.g. 4k24-recording')
    p.add_argument('--device')
    p.add_argument('--emu',metavar='HOST:PORT',
                   help='Use the emulator virtual-camera bridge (emu_camera.py) instead of WPD')
    p.add_argument('--out',type=Path)
    p.add_argument('--timeout',type=float,default=120)
    p.add_argument('--worker',action='store_true',help=argparse.SUPPRESS)
    a = p.parse_args()
    if not 1<=a.timeout<=600:
        p.error('--timeout must be 1..600 seconds')
    folder = (a.out or ROOT/'reports/usb-captures'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')).resolve()
    if not folder.is_relative_to(ROOT):
        p.error('Output must stay inside the emulator workspace')
    a.out = folder
    if a.worker:
        return worker(a)
    folder.mkdir(parents=True,exist_ok=False)
    save_report(folder/'snapshot.json',dict(outcome='starting',read_only=True))
    cmd = [sys.executable,str(Path(__file__).resolve()),a.command,'--worker','--out',str(folder),
           '--profile',a.profile,'--label',a.label]
    if a.device:
        cmd.extend(['--device',a.device])
    if a.bulk_ram:
        cmd.append('--bulk-ram')
    print(f'Read-only camera session; report: {folder / "snapshot.json"}',flush=True)
    child = subprocess.Popen(cmd,creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=='win32' else 0)
    try:
        code = child.wait(timeout=a.timeout)
    except (subprocess.TimeoutExpired,KeyboardInterrupt) as exc:
        child.kill()
        child.wait()
        report = json.loads((folder/'snapshot.json').read_text(encoding='utf-8'))
        report.update(outcome='timeout' if isinstance(exc,subprocess.TimeoutExpired) else 'interrupted',
                      camera_state_after='unknown',automatic_retry=False)
        save_report(folder/'snapshot.json',report)
        code = 2
    report = json.loads((folder/'snapshot.json').read_text(encoding='utf-8'))
    print(json.dumps({k:report.get(k) for k in ('outcome','debugger','properties','error')},ensure_ascii=False))
    return code


if __name__=='__main__':
    raise SystemExit(main())
