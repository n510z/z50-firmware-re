"""Build BTSCAN.NKA with the project's NKA builder (read-only use of Z:/proshivka/emulator/tools/build_nka.py).
Usage: python build_btscan.py [output]   (default: apps/out/BTSCAN.NKA; the camera loader wants the name SNAKE.NKA)"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_nka
build_nka.APPS['btscan'] = ([HERE/'btscan/btscan.c'], 'btscan_main', 'BTSCAN')
data, info = build_nka.build_app('btscan')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/'out/BTSCAN.NKA'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
print(json.dumps(dict(file=str(out), bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **info)))
