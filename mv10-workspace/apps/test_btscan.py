"""Unicorn test of BTSCAN.NKA against the REAL stock EG code of the Bluetooth API layer.

Real (executed from the stock image): event registration 0x102fa2ca, CAM_Inquiry 0x102fa50a, CAM_GetRemoteName
0x102fa544, the command wrappers 0x1030c0b8 / 0x1030c0e0 / 0x1030cc1c and the event dispatcher 0x102fa2dc.
Model (this script): the IPCU send 0x1030b402 (returns 2 = accepted), the mutex calls, the loader API table,
and the ARM926 side: it "finds" two devices and answers the name request by calling the stock dispatcher.

Not covered: the real IPCU transport, the ARM926 stack, the radio. Usage:
  python -I test_btscan.py <z50-eg-stock.bin> <BTSCAN.NKA> <out.png> <out.json>
"""
import json, struct, sys
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_UNMAPPED, UcError
from unicorn.arm_const import *

EG_BASE = 0x10020000
APP, API, STUBS, HEAP, RECORDS = 0xC8000000, 0xC7000000, 0xC7100000, 0xCA000000, 0xC1300000
COLOR, ALPHA, LCD, KEYS, TOUCH, STOP = 0xC9000000, 0xC9200000, 0x20144000, 0xC25565E8, 0xC18171A4, 0xC7000800
DLY, EXIT = 0xC7100E00, 0xC7100F80
SEND, MUTEX_LOCK, MUTEX_UNLOCK, DISPATCH, GET_OTM = 0x1030B402, 0x101F3DC2, 0x101F3DAE, 0x102FA2DD, 0x10036174
SVC_MODE = 0x102E762C
SVC_START, SVC_STOP = 0x102E77B0, 0x102E77F8      # BluetoothService requests: modelled (the service task is not run)
FIELDS = ['version', 'size', 'malloc', 'free', 'memcpy', 'bzero', 'cache_clean_inval', 'cache_clean', 'cache_inval',
          'tk_cre_tsk', 'tk_sta_tsk', 'tk_dly_tsk', 'tk_ext_tsk', 'tk_exd_tsk', 'file_path', 'file_open', 'file_read',
          'file_write', 'file_close', 'settings_get', 'buttons', 'disp_lcd', 'keymap', 'keymap_count', 'log',
          'stop_request', 'touch']


def record(addr, cod, rssi, name):
    r = bytearray(0x110)
    r[0] = 1 if name else 0
    r[1:7] = addr
    struct.pack_into('<Ii', r, 8, cod, rssi)
    r[0x10:0x10 + len(name)] = name.encode()
    return bytes(r)


DEVPTR = 0xC1300A00


def words_hex(words):
    return [hex(w) for w in words]


def main():
    eg = open(sys.argv[1], 'rb').read()
    nka = open(sys.argv[2], 'rb').read()
    magic, hdr, ver, image_size, bss, entry, reloc_off, reloc_count = struct.unpack_from('<IHHIIIII', nka, 0)
    assert magic == 0x31414B4E and hdr in (44, 52)
    image = bytearray(nka[hdr:hdr + image_size])
    for i in range(reloc_count):
        site, = struct.unpack_from('<I', image, reloc_off + 4 * i)
        struct.pack_into('<I', image, site, struct.unpack_from('<I', image, site)[0] + APP)

    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    mu.mem_map(EG_BASE & ~0xFFF, (len(eg) + 0x1FFF) & ~0xFFF)
    mu.mem_write(EG_BASE, eg)
    mu.mem_map(0xC0000000, 0x10000000)
    mu.mem_map(0x20144000, 0x4000)
    mu.mem_write(APP, bytes(image))
    for at, v in ((0x2110, 1), (0x2200, 0x30006), (0x2204, 480 << 16 | 720), (0x2440, COLOR), (0x24C0, ALPHA),
                  (0x2500, 1440), (0x2540, 720)):
        mu.mem_write(LCD + at, struct.pack('<I', v))
    mu.mem_write(0xC1241104, struct.pack('<I', 0))            # ARM926 stack flag: Bluetooth is OFF in the menu
    mu.mem_write(0xC180E824, struct.pack('<H', 0xFFFF))       # no ACCEPT pending
    stub = {}
    table = b''
    for k, name in enumerate(FIELDS):
        value = {'version': 1, 'size': 4 * len(FIELDS), 'buttons': KEYS, 'disp_lcd': LCD, 'keymap': 0, 'keymap_count': 0,
                 'stop_request': STOP, 'touch': TOUCH}.get(name)
        if value is None:
            value = STUBS + 0x10 * k
            stub[value] = name
            mu.mem_write(value, struct.pack('<I', 0xE12FFF1E))   # bx lr
        table += struct.pack('<I', value)
    mu.mem_write(API, table)

    R = lambda r: mu.reg_read(r)
    st = dict(time=1000, heap=HEAP, dly=0, sends=[], files={}, queue=[], resume=0, screen=None, log=[], phase='scan',
              phase_at=0, registered=[], timeline=[], completes=0, named=0, starts=[], stops=[], modes=[])
    devices = [record(bytes.fromhex('E417D8112233'), 0x002508, -48, '8BitDo Pro 2'),
               record(bytes.fromhex('A0B1C2D3E4F5'), 0x5A020C, -71, '')]

    def ret(value=0):
        mu.reg_write(UC_ARM_REG_R0, value & 0xFFFFFFFF)       # the patched 'bx lr' at the address does the return

    def keys(word0=0, word1=0):
        mu.mem_write(KEYS, struct.pack('<3I', word0, word1, 0))

    def scenario():
        """Called on every tk_dly_tsk: plays the ARM926 side (timeline filled by the commands) and the user."""
        due = [e for t, e in st['timeline'] if t <= st['dly']]
        st['timeline'] = [(t, e) for t, e in st['timeline'] if t > st['dly']]
        st['queue'] += due
        inquiries = sum(1 for x in st['sends'] if x['cmd'] == 14)
        n = st['dly'] - st['phase_at']
        if st['phase'] == 'scan' and st['named'] and inquiries >= 7:   # no key: pairing must start by itself
            st['phase'], st['phase_at'] = 'name', st['dly']
        elif st['phase'] == 'name' and n == 2:
            keys(word1=1)                                     # OK: pair again (logged as a key, starts attempt 1 again)
        elif st['phase'] == 'name' and n == 4:
            keys()
        elif st['phase'] == 'name' and n >= 30:
            st['screen'] = bytes(mu.mem_read(COLOR, 1440 * 480))
            st['inquiries_at_menu'] = inquiries
            keys(word1=1 << 15)                               # MENU: exit
            st['phase'], st['phase_at'] = 'exit', st['dly']
        elif st['phase'] == 'exit' and n == 3:
            keys()

    def arm926(cmd, words):
        """Model of the ARM926 answers. Inquiry 1: refused (0x16, stack not ready). Inquiry 2+: runs and finds devices."""
        now = st['dly']
        if cmd == 14:
            k = sum(1 for x in st['sends'] if x['cmd'] == 14)
            if k == 1:
                st['timeline'].append((now + 1, (0x100E, 0x16, 0)))
            else:
                for i, r in enumerate(devices):
                    mu.mem_write(RECORDS + 0x200 * i, r)
                st['timeline'] += [(now + 1, (0x100E, 2, 0)), (now + 3, (0x4006, RECORDS, 0)),
                                   (now + 3, (0x4006, RECORDS + 0x200, 0)), (now + 5, (0x4007, 0, 0))]
                st['completes_due'] = now + 5
        elif cmd == 15:
            st['timeline'] = [(t, e) for t, e in st['timeline'] if e[0] not in (0x4006, 0x4007)]
            st['timeline'].append((now + 1, (0x100F, 2, 0)))
        elif cmd == 8:
            st['timeline'].append((now + 1, (0x1008, 2, 0)))
        elif cmd == 19:
            k = sum(1 for x in st['sends'] if x['cmd'] == 19)
            st['timeline'].append((now + 1, (0x1013, 2, 0)))
            if k == 1:                                        # plain query: link opens, no pairing, SDP fails
                st['timeline'].append((now + 4, (0x400A, 0x13, 0)))
            else:                                             # after SETSECURITY: the stack asks to confirm
                st['timeline'].append((now + 2, (0x4002, DEVPTR, 123456)))
        elif cmd == 11:
            st['confirm_args'] = [int(x, 16) for x in words_hex(words)[:2]]
            st['timeline'] += [(now + 1, (0x100B, 2, 0)), (now + 3, (0x4005, DEVPTR, 0)), (now + 3, (0x400B, DEVPTR, 0)),
                               (now + 5, (0x400A, 0, 1))]
            st['named'] = now + 5

    def on_code(mu_, addr, size, ud):
        if addr == DLY:                                       # entry of the delay routine: time and the scenario
            st['time'] += R(UC_ARM_REG_R0); st['dly'] += 1
            if st['dly'] > 1500:
                st['log'].append('too many delays'); mu.emu_stop(); return
            scenario()
            return
        if addr == DLY + 4:                                   # loop head: next queued event -> blx to the stock dispatcher
            if st['queue']:
                code, p1, p2, *fn = st['queue'].pop(0)
                st['log'].append(f'event {code:#x} p1={p1:#x} p2={p2:#x}' + (f' -> callback {fn[0]:#x}' if fn else ''))
                st['completes'] += code == 0x4007
                for reg, v in ((UC_ARM_REG_R0, code), (UC_ARM_REG_R1, p1), (UC_ARM_REG_R2, p2), (UC_ARM_REG_R12, fn[0] if fn else DISPATCH)):
                    mu.reg_write(reg, v)
            else:
                mu.reg_write(UC_ARM_REG_R12, 0)
            return
        if addr == EXIT:
            mu.emu_stop(); return
        a = addr | 1
        if a == SEND | 1:
            ch, cmd, args = R(UC_ARM_REG_R0), R(UC_ARM_REG_R1), R(UC_ARM_REG_R2)
            words = struct.unpack('<4I', bytes(mu.mem_read(args, 16)))
            st['sends'].append(dict(channel=ch, cmd=cmd, args=[hex(w) for w in words], wait=R(UC_ARM_REG_R3),
                                    pending=hex(struct.unpack('<H', bytes(mu.mem_read(0xC180E824, 2)))[0])))
            if cmd == 19:
                st['sdp_addr'] = bytes(mu.mem_read(words[0], 6)).hex()
            arm926(cmd, words)
            return ret(2)
        if a == SVC_MODE | 1:
            st['modes'].append(dict(mode=bytes(mu.mem_read(R(UC_ARM_REG_R0), 1))[0], starts_before=len(st['starts'])))
            mu.mem_write(0xC1300940, struct.pack('<I', 1))
            mu.mem_write(0xC1817214, struct.pack('<II', 0, st['time']))
            st['timeline'].append((st['dly'] + 2, (0x040B0001, 0xC1300940, 0, R(UC_ARM_REG_R1))))
            return ret(1)
        if a == SVC_START | 1:
            req = struct.unpack('<6I', bytes(mu.mem_read(R(UC_ARM_REG_R0), 24)))
            k = len(st['starts'])
            st['starts'].append(dict(request=list(req), callback=R(UC_ARM_REG_R1) != 0, sends_before=len(st['sends'])))
            ok = 1 if st['modes'] else 0                 # model: a start works only after the module was brought up
            mu.mem_write(0xC1300910 + 4 * k, struct.pack('<I', ok))
            mu.mem_write(0xC1F96B8C, struct.pack('<3I', 0x1000, 0 if ok else 0x10, 0))
            st['timeline'].append((st['dly'] + 3, (0x040B0002, 0xC1300910 + 4 * k, 0, R(UC_ARM_REG_R1))))
            return ret(1)
        if a == SVC_STOP | 1:
            req = struct.unpack('<2I', bytes(mu.mem_read(R(UC_ARM_REG_R0), 8)))
            st['stop'] = dict(request=list(req), handlers=[hex(x) for x in struct.unpack('<15I', bytes(mu.mem_read(0xC1D89270, 60)))],
                              pending=hex(struct.unpack('<H', bytes(mu.mem_read(0xC180E824, 2)))[0]))
            st['stops'].append(list(req))
            st['queue'].append((0x040B0002, 0xC1300900, 0, R(UC_ARM_REG_R1)))
            return ret(1)
        if a in (MUTEX_LOCK | 1, MUTEX_UNLOCK | 1):
            st['log'].append('mutex ' + ('lock' if a == MUTEX_LOCK | 1 else 'unlock'))
            return ret(0)
        if addr == GET_OTM:
            mu.mem_write(R(UC_ARM_REG_R0), struct.pack('<II', 0, st['time']))
            return ret(0)
        name = stub.get(addr)
        if name is None:
            return
        r0, r1, r2, r3 = (R(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        if name == 'malloc':
            p = st['heap']; st['heap'] += (r0 + 0xFFF) & ~0xFFF
            return ret(p)
        if name == 'memcpy':
            mu.mem_write(r0, bytes(mu.mem_read(r1, r2))); return ret(r0)
        if name == 'bzero':
            mu.mem_write(r0, bytes(r1)); return ret(0)
        if name == 'file_path':
            mu.mem_write(r0, struct.pack('<I', r1)); return ret(0)
        if name == 'file_open':
            path = bytes(mu.mem_read(struct.unpack('<I', bytes(mu.mem_read(r0, 4)))[0], 64)).split(b'\0')[0].decode()
            st['open'] = path
            mu.mem_write(r0 + 8, struct.pack('<I', 7)); return ret(0x04390080)
        if name == 'file_write':
            st['files'][st['open']] = bytes(mu.mem_read(r1, r2))
            mu.mem_write(r3, struct.pack('<I', r2)); return ret(0x04390080)
        if name == 'log':
            st['log'].append('app log: ' + bytes(mu.mem_read(r0, 80)).split(b'\0')[0].decode()); return ret(0)
        return ret(0)

    def on_intr(mu_, intno, ud):
        st['log'].append(f'exception {intno} at {R(UC_ARM_REG_PC):#x}')
        mu.emu_stop()

    def on_unmapped(mu_, access, addr, size, value, ud):
        st['log'].append(f'UNMAPPED access {access} at {addr:#x}, pc {R(UC_ARM_REG_PC):#x}')
        return False

    mu.hook_add(UC_HOOK_CODE, on_code)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)
    # delay routine: push {r4,lr}; L: cmp r12,#0; beq done; blx r12; b L; done: mov r0,#0; pop {r4,pc}
    mu.mem_write(DLY, struct.pack('<7I', 0xE92D4010, 0xE35C0000, 0x0A000001, 0xE12FFF3C, 0xEAFFFFFB, 0xE3A00000, 0xE8BD8010))
    mu.mem_write(API + 4 * FIELDS.index('tk_dly_tsk'), struct.pack('<I', DLY))
    for thumb in (SEND, MUTEX_LOCK, MUTEX_UNLOCK, SVC_START, SVC_STOP, SVC_MODE):
        mu.mem_write(thumb & ~1, b'pG')                 # model: bx lr, the hook sets r0
    mu.mem_write(GET_OTM, struct.pack('<I', 0xE12FFF1E))
    mu.mem_write(EXIT, struct.pack('<I', 0xE1A00000) * 2)
    mu.reg_write(UC_ARM_REG_SP, 0xCF000000)
    mu.reg_write(UC_ARM_REG_R0, API)
    mu.reg_write(UC_ARM_REG_LR, EXIT)
    error = None
    try:
        mu.emu_start(APP + entry, 0, count=400_000_000)      # entry carries the Thumb bit
    except UcError as e:
        error = str(e)

    table_at = 0xC1D89270
    slots = struct.unpack('<3I', bytes(mu.mem_read(table_at + 4 * 6, 12)))
    text = st['files'].get('A:\\BTSCAN.TXT', b'').decode('latin1')
    result = dict(modes=st['modes'], starts=st['starts'], stops=st['stops'], stop=st.get('stop'), error=error, final_pc=hex(R(UC_ARM_REG_PC)), exit_code=R(UC_ARM_REG_R0), delays=st['dly'],
                  phase=st['phase'], sends=st['sends'], sdp_addr=st.get('sdp_addr'), confirm_args=st.get('confirm_args'),
                  handler_slots_after_exit=[hex(x) for x in slots], log=st['log'], file=text.splitlines())
    inq = [x for x in st['sends'] if x['cmd'] == 14]
    order = [x['cmd'] for x in st['sends']]
    checks = dict(finished=error is None and R(UC_ARM_REG_PC) in (EXIT, EXIT + 4) and st['phase'] == 'exit',
                  prepared_before_start=st['modes'] == [dict(mode=0, starts_before=0)],
                  started_classic_once=[x['request'][:2] for x in st['starts']] == [[1, 0]]
                  and all(x['callback'] and x['sends_before'] == 0 for x in st['starts']),
                  real_results_logged=text.count('callback=1 ok=00000001') == 2 and 'last init answer=1000 p1=00000000' in text,
                  stops_match_starts=st['stops'] == [[1, 0]],
                  inquiry_args=all(x['channel'] == 2 and x['args'][:2] == ['0x8', '0x14'] and x['pending'] == '0x100e' for x in inq),
                  refused_inquiry_repeated='msg 100E p1=00000016' in text and len(inq) >= 2,
                  scanning_never_stops=st.get('inquiries_at_menu', 0) >= 7,
                  devices_merged_not_duplicated=R(UC_ARM_REG_R0) == 2,
                  sdp_after_inquiry_ended=19 in order and order[order.index(19) - 1] in (14, 15) and 'msg 4007' in text[:text.find('connect attempt 1')],
                  sdp_address=st.get('sdp_addr') == 'e417d8112233',
                  auto_pair_without_key='auto pair: gamepad found' in text and text.index('auto pair') < text.find('key=0x'),
                  ok_key_starts_pairing_again='key=0x00000010' in text and text.count('connect attempt 1') == 2,
                  security_only_after_plain_try=[x['cmd'] for x in st['sends'] if x['cmd'] in (8, 19)][:3] == [19, 8, 19]
                  and [x['args'][:2] for x in st['sends'] if x['cmd'] == 8][:1] == [['0x1', '0x1']],
                  confirm_answered_yes=st.get('confirm_args') == [DEVPTR, 1],
                  scan_resumes_after_pairing=19 in order and 14 in order[len(order) - 1 - order[::-1].index(19):],
                  no_answer_pending_at_stop=st.get('stop', {}).get('pending') == '0xffff',
                  handlers_restored_before_stop=st.get('stop', {}).get('handlers') ==
                  [hex(0x102E6A8B) if i in (2, 5, 10, 11) else '0x0' for i in range(15)],
                  stop_callback_seen='stop done=0x00000001' in text,
                  file_has_devices='dev0 raw: 01 E4 17 D8 11 22 33' in text and 'dev1 raw: 00 A0 B1 C2 D3 E4 F5' in text,
                  file_has_pairing='SSPCONFIRM(yes) ret=2 answer=100B:2' in text and 'paired=1 pair status=00000000' in text
                  and 'CONFIRM_REQ dev=C1300A00 number=123456' in text and text.rstrip().endswith('exit'))
    result['checks'] = checks
    result['pass'] = all(checks.values())
    json.dump(result, open(sys.argv[4], 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    if st['screen']:
        from PIL import Image
        img = Image.new('L', (720, 480))
        ys = bytearray(720 * 480)
        s = st['screen']
        for y in range(480):
            row = s[y * 1440:(y + 1) * 1440]
            ys[y * 720:(y + 1) * 720:2] = row[0::4]
            ys[y * 720 + 1:(y + 1) * 720:2] = row[1::4]
        img.frombytes(bytes(ys))
        img.save(sys.argv[3])
    print(json.dumps(dict(checks=checks, passed=result['pass'], error=error, phase=st['phase'], delays=st['dly'],
                          log_tail=st['log'][-8:]), indent=1))


if __name__ == '__main__':
    main()
