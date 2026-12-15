"""Minimal FAT32 card images for emulator tests of the boot loader's card path.

make_image(path, files, size_mib=64): MBR + one FAT32 partition at LBA 2048 (as on real cards), files
in the root directory as contiguous 8.3 entries. read_file(path, name) reads a root file back,
file_lba(path, name) gives its first absolute sector.
"""
import struct
from pathlib import Path

SECTOR = 512
PART_LBA = 2048
SPC = 1                    # sectors per cluster (512 B clusters keep a 64 MiB card valid FAT32)
RESERVED = 32
NFATS = 2


def _geometry(total_sectors):
    part = total_sectors - PART_LBA
    clusters = part // SPC
    fat_sectors = (clusters * 4 + SECTOR - 1) // SECTOR + 1
    data_start = RESERVED + NFATS * fat_sectors
    return part, fat_sectors, data_start


def _name83(name):
    base, _, ext = name.upper().partition('.')
    assert 1 <= len(base) <= 8 and len(ext) <= 3 and name == name.upper(), name
    return base.ljust(8).encode() + ext.ljust(3).encode()


def make_image(path, files, size_mib=64):
    total = size_mib * 1024 * 1024 // SECTOR
    part, fat_sectors, data_start = _geometry(total)
    img = bytearray(total * SECTOR)
    # MBR: one FAT32 LBA partition
    entry = struct.pack('<B3sB3sII', 0, b'\0\0\0', 0x0C, b'\0\0\0', PART_LBA, part)
    img[0x1BE:0x1BE + 16] = entry
    img[0x1FE:0x200] = b'\x55\xaa'
    base = PART_LBA * SECTOR
    bs = bytearray(SECTOR)
    bs[0:3] = b'\xEB\x58\x90'
    bs[3:11] = b'MSWIN4.1'
    struct.pack_into('<HBHBHHBHHHII', bs, 11, SECTOR, SPC, RESERVED, NFATS, 0, 0, 0xF8, 0, 63, 255, PART_LBA, part)
    struct.pack_into('<IHHIHH', bs, 36, fat_sectors, 0, 0, 2, 1, 6)
    bs[64] = 0x80; bs[66] = 0x29
    struct.pack_into('<I', bs, 67, 0x5A500001)
    bs[71:82] = b'NIKON Z 50 '
    bs[82:90] = b'FAT32   '
    bs[510:512] = b'\x55\xaa'
    img[base:base + SECTOR] = bs
    img[base + 6 * SECTOR:base + 7 * SECTOR] = bs           # backup boot sector
    fsinfo = bytearray(SECTOR)
    struct.pack_into('<I', fsinfo, 0, 0x41615252); struct.pack_into('<I', fsinfo, 484, 0x61417272)
    struct.pack_into('<II', fsinfo, 488, 0xFFFFFFFF, 0xFFFFFFFF); fsinfo[510:512] = b'\x55\xaa'
    img[base + SECTOR:base + 2 * SECTOR] = fsinfo
    fat = [0x0FFFFFF8, 0x0FFFFFFF, 0x0FFFFFFF]              # cluster 2 = root directory (one cluster)
    root = bytearray(SPC * SECTOR * 8)                     # root gets 8 clusters
    for i in range(7):
        fat[-1] = len(fat)
        fat.append(0x0FFFFFFF)
    root_clusters = 8
    dirent = 0
    root[0:11] = b'NIKON Z 50 '; root[11] = 0x08; dirent = 1
    for name, data in files:
        n = max(1, (len(data) + SPC * SECTOR - 1) // (SPC * SECTOR))
        first = len(fat)
        for i in range(n):
            fat.append(first + i + 1 if i < n - 1 else 0x0FFFFFFF)
        off = base + (data_start + (first - 2) * SPC) * SECTOR
        img[off:off + len(data)] = data
        e = bytearray(32)
        e[0:11] = _name83(name); e[11] = 0x20
        struct.pack_into('<HHI', e, 20, first >> 16, 0, 0)
        struct.pack_into('<HI', e, 26, first & 0xFFFF, len(data))
        root[dirent * 32:dirent * 32 + 32] = e
        dirent += 1
    rootoff = base + data_start * SECTOR
    img[rootoff:rootoff + len(root)] = root
    fatbytes = b''.join(struct.pack('<I', v) for v in fat)
    for k in range(NFATS):
        o = base + (RESERVED + k * fat_sectors) * SECTOR
        img[o:o + len(fatbytes)] = fatbytes
    Path(path).write_bytes(img)


def _open(path):
    img = Path(path).read_bytes()
    plba = struct.unpack_from('<I', img, 0x1BE + 8)[0]
    b = plba * SECTOR
    spc = img[b + 13]; res = struct.unpack_from('<H', img, b + 14)[0]; nf = img[b + 16]
    fsz = struct.unpack_from('<I', img, b + 36)[0]; rootc = struct.unpack_from('<I', img, b + 44)[0]
    return img, plba, spc, res, nf, fsz, rootc


def _entry(path, name):
    img, plba, spc, res, nf, fsz, rootc = _open(path)
    data_lba = plba + res + nf * fsz
    root = img[(data_lba + (rootc - 2) * spc) * SECTOR:][:spc * SECTOR * 8]
    key = _name83(name)
    for i in range(0, len(root), 32):
        if root[i:i + 11] == key:
            cl = struct.unpack_from('<H', root, i + 20)[0] << 16 | struct.unpack_from('<H', root, i + 26)[0]
            size = struct.unpack_from('<I', root, i + 28)[0]
            return img, data_lba + (cl - 2) * spc, size
    raise FileNotFoundError(name)


def file_lba(path, name):
    return _entry(path, name)[1]


def read_file(path, name):
    img, lba, size = _entry(path, name)
    return img[lba * SECTOR:lba * SECTOR + size]
