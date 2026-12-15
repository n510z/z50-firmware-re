#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Make the curves of LUTLAB 2 for the Nikon Z50 C2.60 (docs/11-LUT-LOG-PLUGINS-RU.md, sections 10-12).

A camera tone table is 205 values of 16 bits: the output at the 205 knots of the input grid, the input being the
LINEAR signal (15 bits). There is one table per colour channel. The stock maximum 29271 is code 255 of the file
(DSC_0242.MOV, shot with the reversed table, is full range and has 64 % of its pixels at 255).

Output:
  lut_builtin.h            the curves built into LUTLAB 2 (next to this script)
  LUT/NAME.NKC             the same curves as files (not needed on the card: LUTLAB 2 hides names it has built in)
  LUT/NAME.cube            our own sample looks, real 3D LUTs: for the editor and for the converter in the camera
  LUT/PC/NAME-TO-STD*.cube for the editor: footage shot with a Log curve back to the stock look
  LUT/INDEX.TXT            what each file is

The stock curve is the one captured on the camera (evidence/camera/lutlab/LUTLAB.BIN).
"""
import argparse
import math
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[1] / 'evidence' / 'camera' / 'lutlab' / 'LUTLAB.BIN'
FULL = 32767.0
KNOTS = 205
GRAY = 6144.0 / FULL                      # mid grey on the linear input: 2.4 stops below clipping


def grid():
    """The input grid of the firmware (table 0x10643840): fine in the shadows, step 256 from 4096 up."""
    out, x = [0], 0
    for step, count in ((1, 8), (2, 4), (4, 4), (8, 12), (16, 8), (32, 24), (64, 16), (128, 16), (256, 112)):
        for _ in range(count):
            x += step
            out.append(x)
    out[-1] = 32767
    assert len(out) == KNOTS, len(out)
    return out


def stock_curve():
    data = CAPTURE.read_bytes()
    return list(struct.unpack('<205H', data[0x140:0x140 + 410]))


GRID = grid()
STOCK = stock_curve()
TOP = float(STOCK[-1])                    # 29271 = code 255 of the file; larger values are not tested on the camera


def clamp(v, lo=0.0, hi=1.0):
    return min(max(v, lo), hi)


def stock(x):
    """Stock curve at linear input x (0..1), result 0..1 (1 = code 255), linear interpolation between knots."""
    v = clamp(x) * FULL
    for i in range(1, KNOTS):
        if v <= GRID[i]:
            t = (v - GRID[i - 1]) / (GRID[i] - GRID[i - 1])
            return (STOCK[i - 1] + t * (STOCK[i] - STOCK[i - 1])) / TOP
    return 1.0


def stock_inverse(y):
    """Linear input (0..1) that the stock curve turns into code y (0..1)."""
    v = clamp(y) * TOP
    for i in range(1, KNOTS):
        if v <= STOCK[i]:
            if STOCK[i] == STOCK[i - 1]:
                return GRID[i - 1] / FULL
            return (GRID[i - 1] + (v - STOCK[i - 1]) / (STOCK[i] - STOCK[i - 1]) * (GRID[i] - GRID[i - 1])) / FULL
    return 1.0


def log_curve(stops):
    """Pure log curve that spreads `stops` stops below clipping evenly over the code range (linear toe below)."""
    b = 2.0 ** -stops
    lo, hi = math.log2(b), math.log2(1.0 + b)
    return (lambda x: (math.log2(x + b) - lo) / (hi - lo)), (lambda y: 2.0 ** (lo + y * (hi - lo)) - b)


def nlog(x):
    """Nikon N-Log (published formula, 10-bit code / 1023); mid grey of the table is taken as 18 % reflectance."""
    r = x * 0.18 / GRAY
    return (650.0 * (r + 0.0075) ** (1.0 / 3.0) if r < 0.328 else 150.0 * math.log(r) + 619.0) / 1023.0


def nlog_inverse(y):
    code = y * 1023.0
    r = (code / 650.0) ** 3 - 0.0075 if code < 150.0 * math.log(0.328) + 619.0 else math.exp((code - 619.0) / 150.0)
    return r * GRAY / 0.18


def contrast(y, amount):
    """S-curve around the middle: amount > 1 more contrast, < 1 flatter."""
    y = clamp(y)
    if y < 0.5:
        return 0.5 * (2.0 * y) ** amount
    return 1.0 - 0.5 * (2.0 * (1.0 - y)) ** amount


def smooth(y):
    y = clamp(y)
    return y * y * (3.0 - 2.0 * y)


def looks():
    """name -> (description, function(x linear 0..1) -> (r, g, b) 0..1, inverse for Log curves or None).
    The order is the order of the menu of LUTLAB 2."""
    out = {}

    def same(f):
        return lambda x: (f(x),) * 3

    f, inverse = log_curve(10)
    out['LOG10'] = ('Log, 10 стопов ниже клиппинга равномерно по кодам. Основной вариант для 8 бит', same(f), inverse)
    f, inverse = log_curve(8)
    out['LOG8'] = ('Log, 8 стопов: меньше полос, меньше запас в тенях', same(f), inverse)
    f, inverse = log_curve(12)
    out['LOG12'] = ('Log, 12 стопов: самый полный диапазон; в 8 бит после грейдинга заметны полосы', same(f), inverse)
    out['NLOG'] = ('кривая Nikon N-Log (по опубликованной формуле): подходят готовые N-Log LUT; занимает коды 32..152',
                   same(nlog), nlog_inverse)
    out['FLAT'] = ('штатная с пониженным контрастом', same(lambda x: contrast(stock(x), 0.7)), None)
    out['PUNCH'] = ('штатная с повышенным контрастом', same(lambda x: contrast(stock(x), 1.35)), None)
    out['FADE'] = ('поднятый чёрный, мягкий белый (плёночная выцветшая)', same(lambda x: 0.07 + 0.88 * stock(x)), None)
    out['CINE'] = ('мягкое плечо в светах и чуть поднятые тени',
                   same(lambda x: 0.03 + 0.94 * (0.6 * contrast(stock(x), 0.85) + 0.4 * smooth(stock(x)))), None)
    out['WARM'] = ('тёплая: красный выше, синий ниже', lambda x: (stock(x) ** 0.92, stock(x), stock(x) ** 1.10), None)
    out['COOL'] = ('холодная: синий выше, красный ниже', lambda x: (stock(x) ** 1.10, stock(x), stock(x) ** 0.92), None)

    def teal_orange(x):
        y = stock(x)
        w = smooth(y)                                     # 0 in shadows, 1 in highlights
        k = 0.06 * (2.0 * w - 1.0) * (1.0 - abs(2.0 * y - 1.0) * 0.3)
        return (y + k, y + 0.01 * (1.0 - w), y - k)
    out['TEALORNG'] = ('бирюзовые тени, оранжевые света', teal_orange, None)
    out['MATRIX'] = ('зелёные тени, как в фильме', lambda x: (stock(x) ** 1.12, stock(x) ** 0.95, stock(x) ** 1.15), None)

    def golden(x):
        y = contrast(stock(x), 1.1)
        w = smooth(y)
        return (y + 0.05 * w, y + 0.02 * w, y - 0.07 * w + 0.02 * (1.0 - w))
    out['GOLDEN'] = ('золотой час: тёплые света, прохладные тени, чуть больше контраста', golden, None)
    out['GAMMA22'] = ('чистая гамма 2,2 без плеча', same(lambda x: x ** (1 / 2.2)), None)
    out['LINEAR'] = ('линейный сигнал без кривой (тёмная; для проверок)', same(lambda x: x), None)
    out['NEGATIVE'] = ('негатив', same(lambda x: 1.0 - stock(x)), None)
    return out


def table(f, channel):
    return [int(round(clamp(f(g / FULL)[channel]) * TOP)) for g in GRID]


def write_nkc(path, name, tables):
    body = b''.join(struct.pack('<205H', *t) + b'\0\0' for t in tables)
    path.write_bytes(b'NKC1' + name.encode('ascii')[:11].ljust(12, b'\0') + body)


def write_cube3(path, title, f, size=33):
    """3D .cube from f(r, g, b) -> (r, g, b), all 0..1 codes of the picture."""
    lines = ['TITLE "%s"' % title, 'LUT_3D_SIZE %d' % size, 'DOMAIN_MIN 0.0 0.0 0.0', 'DOMAIN_MAX 1.0 1.0 1.0', '']
    n = size - 1
    for b in range(size):
        for g in range(size):
            for r in range(size):
                lines.append('%.6f %.6f %.6f' % tuple(clamp(v) for v in f(r / n, g / n, b / n)))
    path.write_text('\n'.join(lines) + '\n', encoding='ascii', newline='\n')


def write_cube1(path, title, f, size=4096):
    """1D .cube from f(code) -> code, the same for the three channels."""
    lines = ['TITLE "%s"' % title, 'LUT_1D_SIZE %d' % size, '']
    for i in range(size):
        v = clamp(f(i / (size - 1)))
        lines.append('%.6f %.6f %.6f' % (v, v, v))
    path.write_text('\n'.join(lines) + '\n', encoding='ascii', newline='\n')


# ---------------------------------------------------------------- our own sample looks (3D, display codes)
def luma(r, g, b):
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def saturate(rgb, amount):
    y = luma(*rgb)
    return tuple(y + (c - y) * amount for c in rgb)


def samples():
    """file name -> (description, f(r, g, b) -> (r, g, b)) or (description, f(code) -> code, '1D')."""
    out = {}

    def sunset(r, g, b):
        r, g, b = saturate((contrast(r, 1.12), contrast(g, 1.12), contrast(b, 1.12)), 1.12)
        w = smooth(luma(r, g, b))
        return (r + 0.07 * w + 0.02 * (1 - w), g + 0.015 * w - 0.01 * (1 - w), b - 0.09 * w + 0.03 * (1 - w))
    out['SUNSET'] = ('закат: тёплые света, пурпурные тени, насыщенность +12 %', sunset)

    def arctic(r, g, b):
        r, g, b = saturate((r, g, b), 0.85)
        return (0.04 + 0.93 * r ** 1.08, 0.045 + 0.94 * g, 0.06 + 0.94 * b ** 0.93)
    out['ARCTIC'] = ('холодная с поднятым чёрным, насыщенность -15 %', arctic)

    def vintage(r, g, b):
        r, g, b = saturate((r, g, b), 0.78)
        w = smooth(luma(r, g, b))
        return (0.06 + 0.88 * r + 0.03 * w, 0.065 + 0.87 * g + 0.012 * (1 - w), 0.05 + 0.83 * b)
    out['VINTAGE'] = ('выцветшая плёнка: тёплые света, зеленоватые тени, насыщенность -22 %', vintage)

    def bleach(r, g, b):
        return tuple(contrast(c, 1.4) for c in saturate((r, g, b), 0.45))
    out['BLEACH'] = ('bleach bypass: насыщенность -55 %, сильный контраст', bleach)

    def cross(r, g, b):
        return (contrast(r, 1.35), g ** 0.9, 0.14 + 0.70 * b)
    out['CROSS'] = ('кросс-процесс: S-кривая в красном, поднятый зелёный, сжатый синий', cross)

    def noir(r, g, b):
        y = contrast(luma(r, g, b), 1.3)
        return (y, y, y)
    out['NOIR'] = ('чёрно-белая контрастная (в камере от неё останется только контраст)', noir)
    out['CONTR1D'] = ('одномерный LUT: S-кривая контраста', lambda c: contrast(c, 1.25), '1D')
    return out


def cube_to_tables(path, stock_tables):
    """Reference of what LUTLAB 2 does with a .cube in the camera: the grey axis of the LUT put on top of the
    stock curve. -> three tables of 205 values."""
    size3 = size1 = 0
    lo, hi, rows = [0.0] * 3, [1.0] * 3, []
    for line in path.read_text(encoding='ascii', errors='replace').splitlines():
        word = line.split()
        if not word or word[0].startswith('#'):
            continue
        if word[0] == 'LUT_3D_SIZE':
            size3 = int(word[1])
        elif word[0] == 'LUT_1D_SIZE':
            size1 = int(word[1])
        elif word[0] == 'DOMAIN_MIN':
            lo = [float(v) for v in word[1:4]]
        elif word[0] == 'DOMAIN_MAX':
            hi = [float(v) for v in word[1:4]]
        elif word[0][0] in '+-.0123456789':
            rows.append([float(v) for v in word[:3]])
    if size3:
        axis = [rows[i * (size3 * size3 + size3 + 1)] for i in range(size3)]
    else:
        axis = rows[:size1]
    top = max(t[-1] for t in stock_tables)
    out = []
    for c in range(3):
        values = []
        for y in stock_tables[c]:
            u = clamp((y / top - lo[c]) / (hi[c] - lo[c])) * (len(axis) - 1)
            i = min(int(u), len(axis) - 2)
            v = axis[i][c] + (axis[i + 1][c] - axis[i][c]) * (u - i)
            values.append(int(round(clamp(v) * top)))
        out.append(values)
    return out


def c_array(values, per_line=16):
    rows = [', '.join('%5d' % v for v in values[i:i + per_line]) for i in range(0, len(values), per_line)]
    return ',\n     '.join(rows)


def write_header(path, entries, curves):
    text = ['/* SPDX-License-Identifier: GPL-3.0-or-later',
            ' * Curves built into LUTLAB 2. Made by make_luts.py, do not edit. */',
            '#ifndef LUT_BUILTIN_H', '#define LUT_BUILTIN_H', '#include <stdint.h>', '',
            '#define BUILTIN_COUNT %du' % len(entries),
            '#define BUILTIN_LOGS %du                 /* the first entries are the Log curves */'
            % sum(1 for e in entries if e[2]),
            'static const char BUILTIN_NAME[BUILTIN_COUNT][12] = {',
            '    ' + ', '.join('"%s"' % e[0] for e in entries) + ' };',
            '/* rows of BUILTIN_CURVE for the R, G, B tables */',
            'static const uint8_t BUILTIN_ROW[BUILTIN_COUNT][3] = {',
            '    ' + ', '.join('{%d, %d, %d}' % tuple(e[1]) for e in entries) + ' };',
            '/* row 0 is the stock curve of the capture */',
            'static const uint16_t BUILTIN_CURVE[%d][205] = {' % len(curves)]
    for curve in curves:
        text.append('    {' + c_array(curve) + '},')
    text += ['};', '#endif', '']
    path.write_text('\n'.join(text), encoding='ascii', newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--out', type=Path, default=HERE / 'LUT')
    parser.add_argument('--header', type=Path, default=HERE / 'lut_builtin.h')
    args = parser.parse_args()
    assert GRID[1] == 1 and GRID[100] == 6144 and GRID[150] == 18944, 'grid differs from the firmware table'
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'PC').mkdir(exist_ok=True)
    index = ['LUTLAB 2, кривые видео Nikon Z50 (прошивка C2.60). Папку LUT положить в корень карты.', '',
             'ВСТРОЕНЫ В LUTLAB 2 (файлы .NKC с этими именами на карте не нужны, в меню они скрыты):']
    curves, entries = [STOCK], []
    for name, (text, f, inverse) in looks().items():
        tables = [table(f, c) for c in range(3)]
        rows = []
        for t in tables:
            if t not in curves:
                curves.append(t)
            rows.append(curves.index(t))
        entries.append((name, rows, inverse is not None))
        write_nkc(args.out / (name + '.NKC'), name, tables)
        index.append('  %-9s %s' % (name, text))
        if inverse:
            back = lambda c, inverse=inverse: stock(clamp(inverse(clamp(c))))
            write_cube3(args.out / 'PC' / (name + '-TO-STD.cube'), name + ' to stock look',
                        lambda r, g, b, back=back: (back(r), back(g), back(b)))
            write_cube1(args.out / 'PC' / (name + '-TO-STD-1D.cube'), name + ' to stock look, 1D', back)
        r = tables[0]
        print('%-9s R: %5d %5d %5d %5d .. %5d %5d' % (name, r[0], r[1], r[20], r[100], r[150], r[204]))
    assert [e[2] for e in entries] == sorted((e[2] for e in entries), reverse=True), 'Log curves must come first'
    write_nkc(args.out / 'STOCK.NKC', 'STOCK', [STOCK] * 3)
    write_header(args.header, entries, curves)
    index += ['  STOCK.NKC штатная кривая из захвата (в меню это пункт OFF)', '',
              'ДЛЯ МОНТАЖКИ, папка PC (камере не нужна):',
              '  NAME-TO-STD.cube     3D 33: снятое с Log-кривой NAME обратно к штатному виду',
              '  NAME-TO-STD-1D.cube  то же одномерным LUT на 4096 точек: точнее в тенях, если монтажка читает 1D',
              '  Материал NLOG можно красить и готовыми LUT для N-Log.', '',
              'НАШИ ОБРАЗЦЫ .cube (настоящие 3D LUT 33x33x33; годятся и для монтажки, и для камеры):']
    for name, sample in samples().items():
        path = args.out / (name + '.cube')
        if len(sample) == 3:
            write_cube1(path, name, sample[1], 256)
        else:
            write_cube3(path, name, sample[1])
        index.append('  %-13s %s' % (name + '.cube', sample[0]))
        made = cube_to_tables(path, [STOCK] * 3)
        print('%-9s cube -> R %5d %5d  G %5d %5d  B %5d %5d' % (name, made[0][100], made[0][204], made[1][100],
                                                                 made[1][204], made[2][100], made[2][204]))
    index += ['',
              'СВОИ LUT: положите любой .cube (1D или 3D, до 256 в стороне) в эту папку. В меню камеры он виден под',
              'коротким именем (SUNSET~1.CUB). При выборе LUTLAB 2 сам пересчитает его в кривые и сохранит рядом',
              'файл .NKC; в следующий раз берётся готовый. Пункт CONVERT ALL .CUBE пересчитывает все заново.',
              'Из 3D LUT в камеру попадает серая ось: тон и окраска теней/светов. Насыщенность и повороты',
              'оттенков тремя кривыми не передаются.', '',
              'Формат .NKC, 1252 байта: "NKC1", имя 12 байт, таблицы R, G, B по 206 чисел u16',
              '(205 значений выхода 0..29271 по сетке входа прошивки и ноль).']
    (args.out / 'INDEX.TXT').write_text('\r\n'.join(index) + '\r\n', encoding='utf-8-sig', newline='')
    # self-checks: the STOCK file equals the capture; every Log curve and its inverse cancel out
    data = (args.out / 'STOCK.NKC').read_bytes()
    assert list(struct.unpack('<205H', data[16:16 + 410])) == STOCK
    for name, (_, f, inverse) in looks().items():
        if inverse:
            for x in (0.001, 0.01, GRAY, 0.5, 0.9, 1.0):
                assert abs(inverse(f(x)[0]) - x) < 1e-9, name
    for y in (0.0, 0.1, 0.5, 0.9, 1.0):
        assert abs(stock(stock_inverse(y)) - y) < 1e-6
    print('grey codes (of 255): ' + ', '.join('%s %d' % (n, round(f(GRAY)[0] * 255)) for n, (_, f, i) in looks().items() if i))
    print('OK', args.out, args.header, '%d curves, %d rows' % (len(entries), len(curves)))


if __name__ == '__main__':
    main()
