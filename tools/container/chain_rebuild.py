# Rebuild the S78..S101 EG chain from the project's own builders.
# Run: python -I chain_rebuild.py [--root <emulator-workspace>]   (cwd-independent)
# The workspace is the emulator tree that holds tools/build_open_gate_s*.py and output/.
# It is taken from --root, else from the environment variable Z50_EMULATOR_ROOT, else from the
# current directory. Nothing is hard-coded: the script runs unchanged on any machine.
import argparse, os, subprocess, sys
from pathlib import Path

PY = sys.executable

# (builder module, extra args, output image path)
STEPS = [
    ('build_open_gate_s78', [], 'output/open-gate-s78/EG1630UK.BIN'),
    ('build_open_gate_s79', [], 'output/open-gate-s79/EG1630UL.BIN'),
    ('build_open_gate_s80', [], 'output/open-gate-s80/EG1630UM.BIN'),
    ('build_open_gate_s81', [], 'output/open-gate-s81/EG1630UN.BIN'),
    ('build_open_gate_s82', ['--variant', 's82c'], 'output/open-gate-s82c/EG1630UP.BIN'),
    ('build_open_gate_s83', [], 'output/open-gate-s83/EG1630UQ.BIN'),
    ('build_open_gate_s84', [], 'output/open-gate-s84/EG1630UR.BIN'),
    ('build_open_gate_s85', [], 'output/open-gate-s85/EG1630US.BIN'),
    ('build_open_gate_s86', [], 'output/open-gate-s86/EG1630UT.BIN'),
    ('build_open_gate_s87', [], 'output/open-gate-s87/EG1630UU.BIN'),
    ('build_open_gate_s88', [], 'output/open-gate-s88/EG1630UV.BIN'),
    ('build_open_gate_s89', [], 'output/open-gate-s89/EG1630UW.BIN'),
    ('build_open_gate_s90', [], 'output/open-gate-s90/EG1630UX.BIN'),
    ('build_open_gate_s90r1', [], 'output/open-gate-s90-r1/EG1630UX.BIN'),
    ('build_open_gate_s91', ['--revision'], 'output/open-gate-s91-r1/EG1630UZ.BIN'),
    ('build_open_gate_s92', [], 'output/open-gate-s92/EG1630V0.BIN'),
    ('build_open_gate_s93', [], 'output/open-gate-s93/EG1630V1.BIN'),
    ('build_open_gate_s94', [], 'output/open-gate-s94/EG1630V2.BIN'),
    ('build_open_gate_s95', [], 'output/open-gate-s95/EG1630V3.BIN'),
    ('build_open_gate_s96', [], 'output/open-gate-s96/EG1630V4.BIN'),
    ('build_open_gate_s97', [], 'output/open-gate-s97/EG1630V5.BIN'),
    ('build_open_gate_s98', [], 'output/open-gate-s98/EG1630V6.BIN'),
    ('build_open_gate_s99', [], 'output/open-gate-s99/EG1630V7.BIN'),
    ('build_open_gate_s100', [], 'output/open-gate-s100/EG1630V8.BIN'),
    ('build_open_gate_s101', [], 'output/open-gate-s101/EG1630V9.BIN'),
]

def main():
    parser = argparse.ArgumentParser(description='Rebuild the S78..S101 EG chain from the project builders.')
    parser.add_argument('--root', type=Path,
                        help='emulator workspace holding tools/ and output/ '
                             '(default: $Z50_EMULATOR_ROOT, else the current directory)')
    args = parser.parse_args()
    root = Path(args.root or os.environ.get('Z50_EMULATOR_ROOT') or Path.cwd())
    tools = root / 'tools'
    if not tools.is_dir():
        parser.error(f'builders folder not found: {tools} (pass --root <emulator-workspace> or set Z50_EMULATOR_ROOT)')
    ok, fail = [], []
    for mod, extra, out in STEPS:
        outp = root / out
        if outp.exists():
            ok.append((mod, 'already exists'))
            continue
        cmd = [PY, str(tools / (mod + '.py')), '--output', str(outp), *extra]
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(tools))
        if r.returncode == 0 and outp.exists():
            ok.append((mod, 'built'))
            print(f'OK   {mod} -> {out}')
        else:
            fail.append((mod, r.stderr.strip()[-400:]))
            print(f'FAIL {mod}: {r.stderr.strip()[-400:]}')
            break  # chain is sequential; stop at first failure
    print(f'\nbuilt {len([m for m,_ in ok if _=="built"])}, pre-existing {len([m for m,_ in ok if _=="already exists"])}}, failed {len(fail)}')
    return 1 if fail else 0

if __name__ == '__main__':
    raise SystemExit(main())
