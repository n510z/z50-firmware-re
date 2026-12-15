"""Build VDLAB (unified video lab: modes + size ladder + NKA launcher + RAM tools) with the project's
NKA builder (read-only use of Z:/proshivka/emulator/tools/build_nka.py).
Usage: python build_vdlab.py [output]   (default: apps/out/vdlab/SNAKE.NKA, the name the camera loader wants)"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_nka
build_nka.APPS['vdlab'] = ([HERE/'vdlab/vdlab.c'], 'vdlab_main', 'VDLAB')
data, info = build_nka.build_app('vdlab')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/'out/vdlab/SNAKE.NKA'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
print(json.dumps(dict(file=str(out), bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **info)))
