# EXPEED 6 firmware container format

[Русская версия](container-format.ru.md)

The layout of a Nikon package like `Z_50_0260.bin` (Z50 C2.60), verified by decryption
and CRC checks across several cameras. Tooling: `tools/container/` here plus
`nikon-fw-key-tool` (WonderLantern; verbatim copies of five files in `tools/nikon-fw-key-tool/`, GPL-3.0).

## 1. The legacy scheme (Z5/Z6/Z6II/Z7/Z7II/Z30/Z50/Zfc/Z8/Z9)

Packaging is not determined by EXPEED generation: the Z8/Z9 are EXPEED 7 yet use the same
legacy scheme. The new scheme (§3) is used by Z5II/Z50II/Z6III/ZR/Zf.

```text
File 0x00:  [20-byte SHA-1 digest][12 unidentified bytes]      ← plaintext
File 0x20:  body begins
Body 0x00:  [32 ASCII spaces]                                   ← plaintext label
Body 0x20:  [BE32 module count][BE32 directory size][8 zero bytes]
Body 0x30:  count × [16-byte name][BE32 offset][BE32 length][8 zero bytes]
            [modules, each ending in a BE16 CRC]
            [BE16 package CRC][14 zero bytes]                    ← 16-byte trailer
```

- All integers are big-endian. Module names are up to 16 bytes, NUL-padded; long names
  may lose their extension.
- `offset` is body-relative; `length` includes the module's two-byte CRC.
- `directory size = 48 + 32 × count`.
- Modules start immediately after the directory, chain without gaps, and end immediately
  before the 16-byte trailer. Reserved bytes and trailer padding must be zero.
- The body is encrypted with the T1/T2/T3 XOR scheme (except the file header and the 32
  spaces) — see [xor-and-keys.md](xor-and-keys.md).

### Validation steps on decryption (what actually checks)

1. Directory structure: names per regex, extents chained from `48+32*count` to the trailer.
2. The CRC16 of **every module**.
3. The CRC16 of the **package** (trailer).
4. The 20-byte SHA-1 in the header is the **container digest**; a repacker recomputes it,
   but hardware-proven community experiments (11ly322/nextz5-fw, Z5) show the camera does
   **not** verify it — a module is accepted on module-CRC16 alone. CRC confirms structural
   integrity, not a signature and not install security.

### Module name prefixes

| Prefix | Component |
|---|---|
| `ex` | external body-control microcontroller (ExMCU; on the Z50 an STM32F4-compatible part, 512 KiB image) |
| `_tpj01` | second microcontroller |
| `eg` | main application (Engine; on the Z50 — EG1630, base 0x10020000) |
| `vr` | vibration-reduction / IBIS unit (`NikonBVR`) |
| `li` | Linux image for the second core (`NISI`), where present |

Names carry model IDs and component versions: `2070` = Z8, `1990` = Z9, `1985` = Zfc.
Z6II/Z7II images include two EG modules: `eg…_mas_…` and `eg…_sla_…`. Component versions
may differ from the package release, so filename-version matching is advisory.

### Reference parses (2026-11-12)

| Image | Size, bytes | Result |
|---|---:|---|
| Z_50_0260.bin | 31,972,272 | directory, 3 module CRCs and package CRC verified |
| Z_8_0312.bin | 99,051,117 | decrypted; directory, 5 module CRCs and package CRC verified |
| Z_9_0533.bin | 101,846,611 | decrypted; directory, 6 module CRCs and package CRC verified |
| Z_f_0301.bin | 107,820,261 | marker at 0x260 — new scheme, not decrypted |
| Z50_2_0111.bin | 107,828,357 | marker at 0x260 — new scheme, not decrypted |

SHA-256 of all images and extracted modules: `tools/container/analysis.json`.
`Z_6_0380/`, `Z_8_0312/`, `Z_9_0533/`, `Z_50_0260/` are unpacked donor directories in the
workspace `zf-research/` (not copied into this repo).

## 2. Firmware version = filename

The camera looks for the vendor filename pattern (`Z_50_0260.bin`); files named outside
the pattern may be ignored. Keep the vendor pattern when repacking and bump the version in
the name (`Z_8_0312.bin` from `Z_8_0311.bin`). Internal module versions are secondary.

## 3. The new scheme (Z5II/Z50II/Z6III/ZR/Zf) — what is known

- The "32 ASCII spaces" marker sits at body offset **0x260** (not 0x20). The header is
  plaintext; the payload cipher is not broken.
- The public probe tonyisgd/nikon-zf-firmware-probe likewise produced no plaintext modules.
- Our structural observations (STAGE6,
  [ZF-STAGE6-CAPABILITIES-ISP-HDMI.md](references/ZF-STAGE6-CAPABILITIES-ISP-HDMI.md)):
  XOR-ing two new packages at
  identical offsets yields "module count: XOR=1", "directory size: XOR=0x60" with matching
  zero fields; a 1..64 count sweep under the hypothesis of an identical byte-wise XOR
  stream with legacy directory layout leaves only the pairs (4,5) and (5,4). These are
  necessary conditions of the hypothesis, not recovered fields. High entropy does not
  automatically mean AES.
- Direct search for repeated normalized 256-byte sectors (the legacy pad-recovery
  signature): 421,170 Zf sectors and 842,372 Zf+Z50II sectors — 0 repeats across
  different offsets. That is the absence of one specific signature, not proof of AES.

## 4. Modules inside the container (Z50 C2.60)

The decrypted body is a concatenation of modules; each module = payload + BE16 CRC16
(see [module-pipeline.md](module-pipeline.md) for patching). The notable Z50 ones:

- `eg1630_026000` — the main engine; the payload has a fixed size; our rebuild matched
  the independent Origami-Forever/nikon-z50-3x3-grid patch byte-for-byte in size;
- `ex1630_021000` — the EX MCU (512 KiB = 524,288 bytes payload);
- a second ARM926 image lives **inside** the EG module at 0x119ec030…0x11c32ef0 and is
  copied by the main CPU to 0xc1000000 (task 0x102f9874).

## 5. Verifying it yourself

```bash
# recover the tables (once; see xor-and-keys)
python3 extract_key.py --firmware-dir firmware/ --out key.json
# decrypt and validate
python3 decrypt_firmware.py --key key.json --firmware Z_50_0260.bin --out Z_50_0260.dec
```

`decrypt_firmware.py` prints the module directory and verifies structure + all CRCs
before writing the output. Our donor-analysis scripts (`tools/container/analyze_donors.py`,
`compare_codec_markers.py`) need NumPy and the Z50 control pair.

## Related documents

[xor-and-keys.md](xor-and-keys.md) · [module-pipeline.md](module-pipeline.md) ·
[how-it-was-found.md — in z50-ghidra](../z50-ghidra/docs/how-it-was-found.md)
