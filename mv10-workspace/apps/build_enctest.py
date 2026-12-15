"""Build ENCTEST (encoder frame-size ladder through the PRM1 block) with the project's NKA builder (read-only use of Z:/proshivka/emulator/tools/build_nka.py).
Usage: python build_enctest.py [output]   (default: apps/out/enctest/SNAKE.NKA, the name the camera loader wants)"""
import hashlib, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, 'Z:/proshivka/emulator/tools')
import build_nka
build_nka.APPS['enctest'] = ([HERE/'enctest/enctest.c'], 'enctest_main', 'ENCTEST')
data, info = build_nka.build_app('enctest')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/'out/enctest/SNAKE.NKA'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(data)
print(json.dumps(dict(file=str(out), bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), **info)))
