"""Bounded inputs for the existing S101/S144 PdAf structure-copy hook.

These are ABI mappings, NOT established meanings such as 'vertical range'.
No addresses, DMA strides or persistent calibration settings are accepted.
"""
import struct

COUNT, ENTRIES, HITS, COPY = 0xA10, 0xA14, 0xA0C, 0xB00
FIELDS = {
    0x04: (2, 0xFFFF, 0x2006B34C),
    0x0B: (1, 0xFF, 0x2006B364),
    0x0C: (2, 0xFFFF, 0x2006B364),
    0x1A: (2, 0xFFFF, 0x2006B370),
    0x2C: (2, 0xFFFF, 0x2006B384),
    **{o: (2, 0x3FF, 0x2006B388 + ((o - 0x2E) // 4) * 4)
       for o in range(0x2E, 0x3A, 2)},
    0x44: (2, 0x7FF, 0x2006B398),
    0x46: (2, 0x7FF, 0x2006B398),
}


def parse_field(text):
    try:
        offset, size, value = (int(x, 0) for x in text.split(':'))
    except ValueError as exc:
        raise ValueError('PdAf field must be OFFSET:SIZE:VALUE (decimal or 0xhex)') from exc
    if offset not in FIELDS:
        raise ValueError(f'PdAf offset {offset:#x} is not in the verified scalar field map')
    width, maximum, _ = FIELDS[offset]
    if size != width or not 0 <= value <= maximum:
        raise ValueError(f'PdAf {offset:#x}: size must be {width}, value 0..{maximum:#x}')
    return offset, size, value


def operations(fields):
    if not fields:
        return []
    if len(fields) > 8 or len({f[0] for f in fields}) != len(fields):
        raise ValueError('PdAf: 1..8 distinct fields required')
    for offset, size, value in fields:
        parse_field(f'{offset}:{size}:{value}')
    entries = b''.join(struct.pack('<HHI', *f) for f in fields)
    return [('prm', ENTRIES, entries, None),
            ('prm', COUNT, struct.pack('<I', len(fields)), None)]
