"""Build LUTLAB 2 (video tone curves: Log, looks, .cube) with the project's NKA builder (read-only use of
Z:/proshivka/emulator/tools/build_nka.py). Run lutlab/make_luts.py first: it makes lutlab/lut_builtin.h.
Usage: python build_lutlab2.py [output]   (default: apps/out/lutlab2/SNAKE.NKA, the name the camera loader wants)"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_nka
build_nka.APPS['lutlab2'] = ([HERE/'lutlab/lutlab2.c'], 'lutlab_main', 'LUTLAB')
data, info = build_nka.build_app('lutlab2')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/'out/lutlab2/SNAKE.NKA'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
print(json.dumps(dict(file=str(out), bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **info)))
