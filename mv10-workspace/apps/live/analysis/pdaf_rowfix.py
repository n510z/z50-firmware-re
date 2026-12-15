"""Remove the fixed PDAF-row stripe from Z50 Open Gate movies (post-processing, no camera access).

Background (mv10 docs/12 §12.2, §12.10-12.12, docs/24): with the sensor window started at row 2 the ISP leaves
the last two phase-detect rows of the sensor (~3458 and ~3470) uncorrected. In the file they are two groups of
luma rows (3216x2160: 1984-1986 and 1990-1993; 3840x2560: 2364-2367 and 2372-2375). The error is
  * static: the same in every frame, including the first;
  * smooth along x: mostly Cb, +27 at the left edge, 0 in the centre, -52 at the right edge, plus a luma
    row alternation of +-10..18 near the edges.
So it is a fixed pattern. Pass 1 estimates it per bad row as the temporal mean of
    row - linear interpolation from the nearest clean rows above and below,
smoothed along x (the scene's own detail averages out; the PDAF error does not). Pass 2 subtracts it from every
frame and re-encodes. Real image detail in those rows is kept (unlike replacing the rows by interpolation).

Usage:
  python pdaf_rowfix.py IN.MOV OUT.MOV                 # rows measured on the camera for this size, x264 CRF 12
  python pdaf_rowfix.py IN.MOV OUT.MOV --rows 1984-1986,1990-1993
  python pdaf_rowfix.py IN.MOV --analyze               # only report the stripe size, no output
  python pdaf_rowfix.py IN.MOV --analyze --detect      # look for the rows by their signature (advisory)
Options: --codec libx264|libx265|prores_ks, --crf N, --frames N (frames used to estimate, default 96),
         --smooth N (luma smoothing width in px, default 49), --report out.json.
"""
import argparse
import json
import sys
from fractions import Fraction

import av
import numpy as np

# Known stripe rows per encoded size (luma rows). Used when auto-detection is not trusted (--known).
KNOWN = {(3216, 2160): [(1984, 1986), (1990, 1993)], (3840, 2560): [(2364, 2367), (2372, 2375)]}


def planes(frame):
    """Y, U, V as float32 arrays (4:2:0)."""
    out = []
    for p in frame.planes:
        a = np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)[:, :p.width]
        out.append(a.astype(np.float32))
    return out


def box(a, width):
    """Moving average along the last axis, edge-padded, odd width."""
    width |= 1
    k = np.ones(width, np.float32) / width
    pad = width // 2
    if a.ndim == 1:
        return np.convolve(np.pad(a, pad, mode='edge'), k, mode='valid')
    return np.stack([np.convolve(np.pad(r, pad, mode='edge'), k, mode='valid') for r in a])


def mean_frames(path, n):
    c = av.open(path)
    acc, count = None, 0
    for f in c.decode(c.streams.video[0]):
        P = planes(f)
        acc = P if acc is None else [a + b for a, b in zip(acc, P)]
        count += 1
        if count >= n:
            break
    c.close()
    return [a / count for a in acc], count


def row_signature(Y, U):
    """Per luma row: left/right antisymmetric alternation (seam5.py); per chroma row: U left-right minus trend."""
    yq = Y.shape[1] // 6
    ya = Y[:, :yq].mean(axis=1) - Y[:, -yq:].mean(axis=1)
    alt = np.zeros_like(ya)
    alt[1:-1] = ya[1:-1] - (ya[:-2] + ya[2:]) / 2
    q = U.shape[1] // 6
    asym = U[:, :q].mean(axis=1) - U[:, -q:].mean(axis=1)
    d = asym - box(asym, 17)
    return alt, d


def groups_from_rows(rows):
    rows = sorted(set(rows))
    out = []
    for r in rows:
        if out and r <= out[-1][1] + 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return [tuple(g) for g in out]


def detect(Y, U, k=6.0):
    """Rows whose signature stands out by k robust sigmas. Chroma hits are mapped to luma rows 2c, 2c+1."""
    alt, d = row_signature(Y, U)
    def outliers(x):
        med = np.median(x)
        mad = np.median(np.abs(x - med)) * 1.4826 + 1e-6
        return np.nonzero(np.abs(x - med) > k * mad)[0], mad
    ly, ys = outliers(alt[2:-2])
    lc, cs = outliers(d[2:-2])
    luma = {int(r) + 2 for r in ly}
    chroma = {int(r) + 2 for r in lc}
    rows = set()
    # require agreement: a luma row counts if its chroma row (or a neighbour) is also flagged
    for r in luma:
        if {r // 2 - 1, r // 2, r // 2 + 1} & chroma:
            rows.add(r)
    for c in chroma:
        if {2 * c - 1, 2 * c, 2 * c + 1, 2 * c + 2} & luma:
            rows.update((2 * c, 2 * c + 1))
    return groups_from_rows(rows), dict(luma_sigma=float(ys), chroma_sigma=float(cs),
                                        luma_flagged=sorted(luma), chroma_flagged=sorted(chroma))


def chroma_groups(groups):
    return groups_from_rows([r // 2 for a, b in groups for r in range(a, b + 1)])


def clean_neighbours(group, bad, limit):
    a, b = group
    lo = a - 1
    while lo in bad:
        lo -= 1
    hi = b + 1
    while hi in bad:
        hi += 1
    return max(lo, 0), min(hi, limit - 1)


def estimate(path, groups, n, smooth):
    """Fixed-pattern error per bad row of each plane: temporal mean of (row - interpolation), smoothed in x."""
    cgroups = chroma_groups(groups)
    spec = [(0, groups, smooth), (1, cgroups, max(smooth // 2, 9)), (2, cgroups, max(smooth // 2, 9))]
    err = {0: {}, 1: {}, 2: {}}
    c = av.open(path)
    count = 0
    for f in c.decode(c.streams.video[0]):
        P = planes(f)
        for pi, grs, _ in spec:
            bad = {r for a, b in grs for r in range(a, b + 1)}
            for g in grs:
                lo, hi = clean_neighbours(g, bad, P[pi].shape[0])
                for r in range(g[0], g[1] + 1):
                    w = (r - lo) / (hi - lo)
                    res = P[pi][r] - ((1 - w) * P[pi][lo] + w * P[pi][hi])
                    err[pi][r] = err[pi].get(r, 0) + res
        count += 1
        if count >= n:
            break
    c.close()
    for pi, _, sm in spec:
        for r in err[pi]:
            err[pi][r] = box(err[pi][r] / count, sm)
    return err, count


def residual_stats(path, groups, n):
    """RMS of (row - interpolation) on bad rows vs. clean control rows, temporal mean, smoothed - the stripe size."""
    (Y, U, V), _ = mean_frames(path, n)
    out = {}
    for name, P, grs in (('Y', Y, groups), ('U', U, chroma_groups(groups)), ('V', V, chroma_groups(groups))):
        bad = {r for a, b in grs for r in range(a, b + 1)}
        vals = []
        for g in grs:
            lo, hi = clean_neighbours(g, bad, P.shape[0])
            for r in range(g[0], g[1] + 1):
                w = (r - lo) / (hi - lo)
                res = box(P[r] - ((1 - w) * P[lo] + w * P[hi]), 33)
                vals.append(float(np.sqrt(np.mean(res ** 2))))
        # control: same measure on clean rows 40 rows above the first group
        ctrl = []
        base = grs[0][0] - 40 if grs else P.shape[0] // 2
        for r in range(base, base + 6):
            res = box(P[r] - 0.5 * (P[r - 1] + P[r + 1]), 33)
            ctrl.append(float(np.sqrt(np.mean(res ** 2))))
        out[name] = dict(bad_rows_rms=[round(v, 2) for v in vals], bad_max=round(max(vals), 2) if vals else 0,
                         control_rms_max=round(max(ctrl), 2))
    return out


def apply(path, out_path, err, codec, crf):
    src = av.open(path)
    vin = src.streams.video[0]
    ains = [s for s in src.streams if s.type == 'audio']
    dst = av.open(out_path, 'w')
    rate = vin.average_rate or Fraction(25, 1)
    vout = dst.add_stream(codec, rate=rate)
    vout.width, vout.height = vin.width, vin.height
    pix = 'yuvj420p' if (vin.format and vin.format.name == 'yuvj420p') else 'yuv420p'
    if codec == 'prores_ks':
        vout.pix_fmt = 'yuv422p10le'
        vout.options = {'profile': '3'}
    else:
        vout.pix_fmt = pix if codec == 'libx264' else 'yuv420p'
        vout.options = {'crf': str(crf), 'preset': 'slow'}
        if codec == 'libx264':
            vout.options['x264-params'] = 'colorprim=bt709:transfer=bt709:colormatrix=bt709'
    if pix == 'yuvj420p':
        vout.codec_context.color_range = 2  # full range, as the camera writes
    vout.codec_context.time_base = vin.time_base
    aouts = {s.index: dst.add_stream_from_template(s) for s in ains}
    frames = 0
    for packet in src.demux(vin, *ains):
        if packet.stream.type == 'audio':
            if packet.dts is None:
                continue
            packet.stream = aouts[packet.stream.index]
            dst.mux(packet)
            continue
        for f in packet.decode():
            P = planes(f)
            for pi in (0, 1, 2):
                for r, e in err[pi].items():
                    P[pi][r] = P[pi][r] - e
            nf = av.VideoFrame(f.width, f.height, f.format.name)
            for pi, p in enumerate(nf.planes):
                buf = np.frombuffer(p, np.uint8).reshape(p.height, p.line_size)
                buf[:, :p.width] = np.clip(np.rint(P[pi]), 0, 255).astype(np.uint8)
            nf.pts, nf.time_base = f.pts, f.time_base
            if codec == 'prores_ks':
                nf = nf.reformat(format='yuv422p10le')
            for pk in vout.encode(nf):
                dst.mux(pk)
            frames += 1
    for pk in vout.encode():
        dst.mux(pk)
    dst.close()
    src.close()
    return frames


def parse_rows(spec):
    groups = []
    for part in spec.split(','):
        a, _, b = part.partition('-')
        groups.append((int(a), int(b or a)))
    return groups


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('input')
    ap.add_argument('output', nargs='?')
    ap.add_argument('--rows', help='luma row groups, e.g. 1984-1986,1990-1993 (default: detect)')
    ap.add_argument('--detect', action='store_true',
                    help='search the rows by their signature (advisory: scene edges give false hits)')
    ap.add_argument('--analyze', action='store_true')
    ap.add_argument('--frames', type=int, default=96)
    ap.add_argument('--smooth', type=int, default=49)
    ap.add_argument('--codec', default='libx264', choices=['libx264', 'libx265', 'prores_ks'])
    ap.add_argument('--crf', type=int, default=12)
    ap.add_argument('--report')
    a = ap.parse_args()

    (Y, U, V), n = mean_frames(a.input, a.frames)
    size = (Y.shape[1], Y.shape[0])
    report = dict(input=a.input, size=f'{size[0]}x{size[1]}', frames_for_estimate=n)
    if a.rows:
        groups = parse_rows(a.rows)
        report['rows_from'] = 'argument'
    elif a.detect:
        # Scene edges also trip the row signature, so only look near the measured rows when they are known.
        groups, det = detect(Y, U)
        if size in KNOWN:
            lo, hi = KNOWN[size][0][0] - 24, KNOWN[size][-1][1] + 24
            groups = [g for g in groups if g[1] >= lo and g[0] <= hi]
        report['rows_from'] = 'detected (advisory)'
        report['detection'] = det
    elif size in KNOWN:
        groups = KNOWN[size]
        report['rows_from'] = 'known table (camera measurement, docs/12)'
    else:
        print(f'{size[0]}x{size[1]}: no measured stripe rows for this size; pass --rows or --detect')
        return 2
    report['groups'] = groups
    print(f'{a.input}: {size[0]}x{size[1]}, rows {groups or "none"} ({report["rows_from"]})')
    if not groups:
        print('no stripe rows: nothing to do')
        if a.report:
            json.dump(report, open(a.report, 'w'), indent=2)
        return 0
    report['before'] = residual_stats(a.input, groups, a.frames)
    print('before:', json.dumps(report['before']))
    if a.analyze or not a.output:
        if a.report:
            json.dump(report, open(a.report, 'w'), indent=2)
        return 0
    err, used = estimate(a.input, groups, a.frames, a.smooth)
    report['pattern_peak'] = {k: round(float(max(np.abs(e).max() for e in err[i].values())), 1)
                              for i, k in enumerate('YUV') if err[i]}
    frames = apply(a.input, a.output, err, a.codec, a.crf)
    report.update(output=a.output, frames_written=frames, codec=a.codec, crf=a.crf)
    report['after'] = residual_stats(a.output, groups, a.frames)
    print('pattern peak:', report['pattern_peak'])
    print('after: ', json.dumps(report['after']))
    if a.report:
        json.dump(report, open(a.report, 'w'), indent=2)
    return 0


if __name__ == '__main__':
    sys.exit(main())
