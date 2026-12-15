# A4: сборка LINUXAPP — NKA-приложение «запустить Linux из работающего стока» и его DTB.
#
#   python -I -B build_linuxapp.py --kit Z:\proshivka\линукс\out\linux-r48 --out ..\out
#
# Что делает (и почему):
#   1. DTB: берёт board.dts комплекта r48 и меняет только то, что зависит от пути загрузки:
#      bootargs (выключить диагностику, которая сбрасывает дисплей и перекладывает такты) и размер memory
#      (Linux не должен видеть память, в которую сток и ARM926 ещё пишут). initrd-end — по реальному файлу.
#   2. CRC32 трёх образов (ZIMAGE, новый DTB, INITRD.GZ) — в приложение через -DLZ_REFn_*.
#      Так приложение с карты не примет комплект, с которым оно не было собрано.
#   3. NKA через проектный build_nka.py (arm-none-eabi-gcc, релокации слов, CRC-16 заголовка).
# Ничего вне папки --out не пишет (промежуточные файлы линковки — во временной папке ОС).
import argparse
import hashlib
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, r'Z:\proshivka\emulator\tools')
import build_nka as nka  # noqa: E402  (запускать с -B: не писать __pycache__ в чужую папку)

DTC = Path(r'Z:\proshivka\линукс\buildenv\temp-tools\z50-dtc-181\mingw64\bin\dtc.exe')
BOOTARGS = ('rdinit=/init loglevel=7 printk.devkmsg=on z50led=0x04282020 z50.testcpus=2 '
            'z50_stages.pgdump=0 z50_stages.rampd=0 z50_stages.lcd_mode=0 z50_stages.pll_fix=0 '
            'z50_stages.r44=0 z50_stages.scan042=0')
INITRD_AT = 0xa8100000


def make_dts(r48_dts, initrd_len, mem_size):
    text = r48_dts
    a, b = text.index('chosen {'), text.index('};', text.index('chosen {')) + 2
    text = text[:a] + ('chosen { linux,initrd-start=<0x%08x>; linux,initrd-end=<0x%08x>; bootargs = "%s"; };'
                       % (INITRD_AT, INITRD_AT + initrd_len, BOOTARGS)) + text[b:]
    a, b = text.index('memory@a0000000'), text.index('};', text.index('memory@a0000000')) + 2
    text = text[:a] + 'memory@a0000000 { device_type = "memory"; reg = <0xa0000000 0x%08x>; };' % mem_size + text[b:]
    text = text.replace('"Nikon Z50 bring-up (sapp2)"', '"Nikon Z50 (linuxapp: entered from the running stock)"')
    return text


def compile_dtb(dts, out_dtb):
    r = subprocess.run([str(DTC), '-I', 'dts', '-O', 'dtb', '-o', str(out_dtb), str(dts)], capture_output=True, text=True)
    if r.returncode or not out_dtb.exists():
        raise RuntimeError('dtc failed: %s%s' % (r.stdout, r.stderr))
    return r.stderr


def build(out, kit, r48_dts, mem_size, fb_switch, reference, extra_flags=()):
    out.mkdir(parents=True, exist_ok=True)
    initrd = (kit / 'INITRD.GZ').read_bytes()
    zimage = (kit / 'ZIMAGE').read_bytes()
    dts_text = make_dts(r48_dts, len(initrd), mem_size)
    (out / 'linuxapp.dts').write_text(dts_text, encoding='utf-8', newline='\n')
    dtb = out / 'Z50.DTB'
    dtc_log = compile_dtb(out / 'linuxapp.dts', dtb)
    blobs = (zimage, dtb.read_bytes(), initrd)
    if blobs[0][36:40] != bytes.fromhex('18286f01'):
        raise ValueError('kit ZIMAGE is not an ARM zImage')
    sums = [(zlib.crc32(b) & 0xffffffff, len(b)) for b in blobs]
    lines = ['# crc32 size: ZIMAGE Z50.DTB INITRD.GZ of this folder (read by LINUXAPP when it has no built-in values)', '']
    lines += ['%08x %d' % s for s in sums]
    (out / 'LNXCRC.TXT').write_text('\r\n'.join(lines) + '\r\n', encoding='ascii')
    flags = ['-DLZ_FB_SWITCH=%d' % fb_switch, *extra_flags]
    if reference:
        for i, (crc, size) in enumerate(sums):
            flags += ['-DLZ_REF%d_CRC=0x%08xu' % (i, crc), '-DLZ_REF%d_SIZE=%du' % (i, size)]
    nka.APPS['linuxapp'] = ([HERE / 'linuxapp.c'], 'linuxapp_main', 'LINUXAPP', tuple(flags))
    app, info = nka.build_app('linuxapp')
    (out / 'SNAKE.NKA').write_bytes(app)
    header = struct.unpack_from(nka.HEADER, app)
    manifest = dict(
        app='linuxapp', app_bytes=len(app), app_sha256=hashlib.sha256(app).hexdigest(), image=info['image'],
        bss=info['bss'], entry=info['entry'], reference_built_in=bool(reference), fb_switch=fb_switch,
        memory_size='0x%08x' % mem_size, bootargs=BOOTARGS, initrd_end='0x%08x' % (INITRD_AT + len(initrd)),
        magic=dict(nka=hex(header[0]), api_version=header[2], stack_size=header[8], priority=hex(header[9]),
                   crc16=hex(header[10]), task=header[11].rstrip(b'\0').decode('ascii')),
        files={n: dict(bytes=len(b), crc32='0x%08x' % s[0], sha256=hashlib.sha256(b).hexdigest())
               for n, b, s in zip(('ZIMAGE', 'Z50.DTB', 'INITRD.GZ'), blobs, sums)},
        kit_zimage_sha256=hashlib.sha256(zimage).hexdigest(),
        hardware_validation='not run: nothing of this was executed on the camera',
        dtc_warnings=dtc_log.strip().splitlines()[:6])
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--kit', type=Path, required=True, help='folder with ZIMAGE and INITRD.GZ (e.g. линукс\\out\\linux-r48)')
    p.add_argument('--dts', type=Path, default=Path(r'Z:\proshivka\линукс\out\release-sapp2-r48\board.dts'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--mem-size', type=lambda x: int(x, 0), default=0x21000000)
    p.add_argument('--fb-switch', type=int, choices=(0, 1, 2), default=0)
    p.add_argument('--no-reference', action='store_true', help='do not build the CRC values into the application')
    a = p.parse_args()
    m = build(a.out, a.kit, a.dts.read_text(encoding='utf-8'), a.mem_size, a.fb_switch, not a.no_reference)
    print(json.dumps(m, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
