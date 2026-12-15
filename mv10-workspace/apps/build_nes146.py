"""Build NES S151 (NES emulator + Bluetooth gamepad) from mv10/apps/nes146 with the project's NKA builder
(read-only use of Z:/proshivka/emulator/tools/build_nka.py; its include folder tools/nka gives z50.h and friends,
the copies in nes146/nes and nes146/nes/bt are found first because they sit next to the including file).
Usage: python build_nes146.py [output]   (default: apps/out/nes151/SNAKE.NKA - the name the camera loader wants)"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_nka
SRC = HERE/'nes146/nes'
build_nka.APPS['nes146'] = ([SRC/'nes_main.c', SRC/'nes_core.c'], 'nes_main', 'NES', ['-O2'])
data, info = build_nka.build_app('nes146')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/'out/nes151/SNAKE.NKA'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
print(json.dumps(dict(file=str(out), bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **info)))
