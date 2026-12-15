"""Build the ARM926 HID host from mv10/apps/nes146/nes/bt/hidh926.c into nes146/nes/bt/hidh926_blob.h with the
project's builder (read-only use of Z:/proshivka/emulator/tools/build_hidh926.py: its source folder is pointed here).
Usage: python build_hidh148.py"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_hidh926 as hb

BT = HERE/'nes146/nes/bt'


def use_here():
    """Point the builder at the mv10 copy (also for the bench: the ARM926 model calls hb.build)."""
    hb.CFLAGS = [f'-I{BT}' if c == f'-I{hb.BT}' else c for c in hb.CFLAGS]
    hb.BT = BT


if __name__ == '__main__':
    use_here()
    image, info = hb.build(hb.ROOT/'firmware/extracted/z50-eg-stock.bin')
    (BT/'hidh926_blob.h').write_text(hb.header(image, info).replace('tools/nka/bt/hidh926.c', 'mv10/apps/nes146/nes/bt/hidh926.c'), encoding='utf8')
    print(json.dumps(dict(image=len(image), sha256=hashlib.sha256(image).hexdigest(), command=hex(info['command']),
                          log=hex(info['log']), sites=len(info['sites']))))
