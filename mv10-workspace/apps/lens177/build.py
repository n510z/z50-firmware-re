# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'emulator/tools'))
import build_nka


def build():
    os.environ['PATH'] = str(build_nka.GCC_BIN) + os.pathsep + os.environ['PATH']
    build_nka.APPS['lens177'] = ([HERE / 'lens177.c'], 'lens177_main', 'LENS177')
    data, meta = build_nka.build_app('lens177')
    out = HERE / 'out'
    out.mkdir(exist_ok=True)
    (out / 'SNAKE.NKA').write_bytes(data)
    meta.update(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    (out / 'build.json').write_text(json.dumps(meta, indent=2))
    print(meta)
    return data


if __name__ == '__main__':
    build()
