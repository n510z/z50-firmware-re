"""Offline decode of saved B300 snapshots. Does not contact the camera.

Bit layouts follow stock C2.60 instructions at 10116376..101163c6 and
1011651a..1011652e, not patent-based guesses about register semantics.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def packed_grid(word):
    return dict(bits_28_31=word >> 28, bits_21_25=(word >> 21) & 31,
                bits_16_20=(word >> 16) & 31, bits_5_9=(word >> 5) & 31,
                bits_0_4=word & 31)


def decode(path):
    data = path.read_bytes()
    snapshot = json.loads(data)
    result = dict(source=str(path), sha256=hashlib.sha256(data).hexdigest(), phases={})
    for phase, body in snapshot.items():
        if not isinstance(body, dict) or 'pdaf_b300' not in body:
            continue
        words = [int(v, 0) for v in body['pdaf_b300']['words']]
        regs = {0x2006B300 + 4 * k: v for k, v in enumerate(words)}
        value = regs[0x2006B3A0]
        result['phases'][phase] = dict(
            registers={f'{a:#010x}': f'{v:#x}' for a, v in regs.items()},
            b32c_fields=packed_grid(regs[0x2006B32C]),
            b330_fields=packed_grid(regs[0x2006B330]),
            b398_fields=dict(lo=regs[0x2006B398] & 0x7FF, hi=(regs[0x2006B398] >> 11) & 0x7FF),
            b3a0_fields=dict(offset_4d=value >> 6, offset_4e=(value >> 3) & 7, offset_4f=value & 7),
            # Function 100c725a constructs these as byte strides/offsets.
            buffer_layout=dict(stride=regs[0x2006B3CC], offset0=regs[0x2006B3D0],
                               offset1=regs[0x2006B3D4], stride_copy=regs[0x2006B3D8]))
    if not result['phases']:
        raise ValueError(f'{path}: no saved B300 snapshots')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = dict(evidence='saved camera snapshots + static instruction decoding; no new camera test',
                  stock=decode(HERE / 'reports/pdaf-range-stock4k-pdaf-155636.json'),
                  og=decode(HERE / 'reports/pdaf-range-og-pdaf-155810.json'))
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(args.output)


if __name__ == '__main__':
    main()
