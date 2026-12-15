# Stage 6: the source of the VPU flags, Z50 buffers, Z6 HDMI, Zf/Z50II packages

[Русская версия](ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE6-CAPABILITIES-ISP-HDMI-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE6-CAPABILITIES-ISP-HDMI-RU.md), 2026-11-12.

The research continued on 12–13 November 2026. Only reading binaries and creating
research files; the camera and the firmware were not modified. The full request is not
closed yet: the source of the flags is established, the Z50 binding advanced to a
specific handler, but all MMIO/DMA and the 10-bit HDMI are not recovered, and the new
packages are not decrypted.

## 1. Z8/Z9: the source of the flags is established

In the Z8, the function `40C54690` performs the VPU query:

- writes 0 to register 0x104;
- writes 1 to the busy register 0x70;
- writes the command 0x4000 to 0x100 and 1 to 0x38;
- waits for completion, checking the result at 0x108;
- reads the core properties from registers 0x118..0x140.

`40C547C4..40C547D4` reads **0x12C** via the previously installed MMIO read function
`40C3EF58` and stores the word into `capability+0x80`.

`40C54810..40C5484C` extracts bits 11 and 3 from that word. The `capability+0x68` field
receives bit 3. `capability+0x64` receives bit 11 if the value from register 0x134 is
greater than 0x28E1F, otherwise bit 3. The latter is a real compatibility branch; it
must not be omitted with the claim that +0x64 always corresponds to bit 11.

The base of the Z8 capability array is `0xA02D419D8`, stride 0xAC, indexed by core
number. This is **the same object** the validator `40C41A4C` reads: the chain VPU
response → capability → depth check at codec open is closed statically. The analogous
Z9 area was verified directly, code +0x6C, a different array base (`0xA02D5FA58`).

The bit assignments agree with the [Linux Wave5
source](https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/wave5/wave5-hw.c):
HEVC 10-bit encode — bit 3, AVC 10-bit encode — bit 11. This confirms the
interpretation but does not allow transferring Wave5 capabilities to the completely
different Z50 block. The actual value of the register of a specific working camera was
not read; the origin of the response inside the microcode/silicon was not researched.

## 2. Z50: the buffer is tied to a pool and the image-processing handler

A link missing from stage 5 was found:

`101271C4` → `101273B4` → `100ABC3E` creates descriptors → `100FE43E` puts them into the
pool `C233401C` → `100FFCC0`/`100FFBF2` pop a descriptor → `100ABF16` stores it in
`context+0xA0` → the callback `100B2354` passes it +0x18 into the video-recording queue.

This is a link through a shared pool and list operations; it does not mean every call
always returns exactly the last created object. `100FE3AE` initializes the pool callback
to zero. The index and the base buffer address are stored in the object together with
the descriptor.

In `100AFD0C` the same `context+0xA0` arrives as field +0x44 (element 0x11) of the
argument structure `100F7B02`. If another valid path is selected, the descriptor is
taken from the same pool. `100F7472` uses it +0x22/+0x24 as the output sizes and sets up
the image-processing structure. This is a concrete link of the recording buffer to
processing preparation; final DMA address programming is not proven by this.

### An indirect call resolved

The scatter table of the stock EG: ROM `11D0D614` → RAM `C1800000`, size 0x101A00.
Checked against this map:

```
100F7B02
  → 100E5344(0xC, params) [size calculation]
  → 100E5320(0xC, params) [result construction]
  → table C18115C0[12] = 1021E86D (Thumb)
  → factory 1021E86C returns C180EDFC
  → vtable +0x18 = 102296E9
  → vtable +0x1C = 1022974D
```

`102296E8` in the needed branch calls `1022932A`, then `10229952`. The latter selects
the handlers `10226E76`, `1022619A`, `10224C58`, `1022413A`, `102230AA`, `10229E28`,
`10220AEA` by mode 0..6. `100F7B02` allocates the result buffer, passes it to the
handler and performs cache maintenance.

**A false color-switch candidate excluded:** parameters +0x30/+0x31 with values 6, 3, 7
turn into `1 << value` in `1022932A`; `1022974C` uses them to split the sizes into tiles
and compute the number of 0x28-byte records. This is tile geometry, not a found
chroma-format selector. Changing 6/3 to other numbers for the sake of 4:2:2 is
unjustified.

For the alternative `context+0x318`, an object acquisition path was found via
`10123248` → buffer_registry_query (class 8 or 0x10) → `10122B76`, which sets two
planes and an alignment. A full binding of all alternative branches to ISP/DMA is not
proven yet.

## 3. Z6: concrete HDMI entries found, the full 10-bit path still open

A comparison of five independent instruction areas (102 bytes total, excluding relative
branches) matched Z50 `1036C04A` with Z6 `1034B748`. The Z6 area was then read in full:
the resource acquisitions 0x142, 0x143, 0x144, 0xE8 match, plus state initialization and
the registration of two callbacks.

| Role | Z50 | Z6 |
|---|---|---|
| High-level HDMI initialization | 1036C04A | 1034B748 |
| Callback 1 registration | 102517E8 | 10246624 |
| Callback 2 registration | 102517EE | 1024662A |
| Resource store | 10251814 | 10246650 |

On the Z6 both callbacks are written through the base `C1809140`, at +0 and +4. This is
RAM state, not an MMIO depth switch.

The address representation of the task strings was also corrected for the scatter: the
Z6 `HDMISRV` is in RAM `C18FE2B4`, `HDMIDETE` — `C18FE2D0`. No direct 32-bit references
to the strings or to the record starts were found. `HDMI_WAKEUP` is in a name table, not
in a function body; disassembling a string's text is not code.

The menu path 8/10-bit → ISP format → HDMI transmitter is not recovered yet. The
presence of EDID and RAW-key handlers does not substitute for such a trace.

## 4. Zf/Z50II: new constraints of the hypothesis, not a decryption

The old tables were recovered from the verified Z50 encrypted/plain pair; the Z50
control decoding matched byte-for-byte. For the Zf/Z50II the stream starts 0, 0x20,
0x240, 0x260, 0x280 were tested with the assumed directory after the 0x260 marker. None
of the variants gives even a valid legacy-directory prefix. No full decryption was
performed for the rejected prefixes and no output `.bin` files were created.

There is a more interesting structural lead. XOR-ing two packages at identical offsets
gives:

- the presumed module-count fields differ by XOR=1;
- the directory sizes — by XOR=0x60;
- the presumed zero header fields and the first four records match.

A 1..64 count sweep under the **hypothesis of an identical byte-wise XOR stream and a
legacy directory layout** leaves only the pairs (4,5) and (5,4). All larger fitting
pairs are rejected by reserved fields starting at file offset 0x328. The direction of
the pair is not determined yet. These are necessary conditions of the hypothesis, not
recovered field values.

An additional check of the first 512 KiB starting at 0x400: 59.44% of bytes match at
identical offsets; shifts ±32/64/96 give about 0.4%. Normalization over 256-byte
sectors found no useful match at those shifts. The cipher, key or decryption method
cannot be determined from this. High entropy does not automatically mean AES.

The public [probe source](https://github.com/tonyisgd/nikon-zf-firmware-probe) also
directly reports it obtained no plaintext modules. The new hypothesis here is separate
from its negative legacy-padding search result.

## Reproducibility and the limits of the result

- `stage6_evidence.py`: four address listings and SHA256s; the Z50 scatter-chain checks
  passed.
- `stage6_scan.py`: capability-record candidates (candidates are not evidence by
  themselves).
- `stage6_ram.py`: RAM reads through verifiable scatter records.
- `stage6_hdmi_match.py`, `stage6_hdmi_refs.py`: HDMI matches and string addresses.
- `stage6_package_test.py`, `stage6_directory_compare.py`, `stage6_xor_alignment.py`:
  packaging checks, results in the same-named JSONs.

There is no working patch. The Z50's ability to record 4:2:2/10-bit/HEVC is not
established. The next exact research boundaries: the handlers behind `10229952` and the
actual DMA descriptors; the Z50 capability query/format; the source of the selected HDMI
bit depth in the Z6; verifiable plaintext or a decompressor for the new packages. Having
a function address does not mean this boundary is already crossed.
