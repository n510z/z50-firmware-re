# Deep dive: Z50 input frames, Z8/Z9 HEVC addresses, Z6 HDMI and the new packages

[Русская версия](ZF-STAGE4-BUFFERS-HEVC-LIMITS.ru.md)

> Archival document. Original: Z:\proshivka\zf-research\STAGE4-BUFFERS-HEVC-LIMITS-RU.md.

The research was performed on previously verified decrypted payloads of Z50 C2.60, Z6 C3.80, Z8 C3.12,
Z9 C5.33 and on the original packages Zf C3.01 / Z50II C1.11. No camera firmware was changed and
nothing was installed.

## The answer to the main question

**It is not yet established whether the H.264 block of the Z50 is capable of encoding 8-bit 4:2:2 in
hardware. There is neither positive nor negative hardware evidence.** The understanding of the stock
path advanced: its frame and working buffer sizes are designed for 1.5 bytes per pixel. Therefore even
if the support exists in the hardware, a change of the agreed set of parameters is required, not of a
single profile byte.

### The newly verified input frame chain

1. `102939A8`: puts a 20-byte record into a ring of 30 slots, base `C1D77264`, indices
   `C1D774BC/C1D774C0`.
2. `10293A48`: takes a record out of this ring.
3. `10293114`: assembles three records, checks the equality of two size/stride fields and computes
   `size = field16_A * field16_B * 3 >> 1`. Together with the size, two plane addresses are stored. The
   exact semantic names of both 16-bit fields still require producer tracing; the 3/2 multiplier is
   verified in machine code.
4. `102AA7D4`: creates a list of three elements `{size, address1, address2}`, stores the count, the
   size and an additional 16-bit field.
5. `104D5EEC → 102AABB2`: attaches the list to the context; checks the consistency of the element
   count with the already installed lists. No separate chroma_format check was found in this function.
6. `102AB2FA`: loads the address pairs via the index port `0x24070438` and the data port
   `0x2407043C`. It uses a bank/slot and an index step of 4 per element. These are established
   hardware interface addresses, not addresses assumed from strings.

In `102935DC` two other addresses of the working set are formed with the stride:

| Mode / geometry | Stock stride | Exactly W×H×1.5 | W×H×2 for 8-bit 4:2:2 |
|---|---:|---:|---:|
| 3840×2160 | 0xBDD800 = 12 441 600 | 12 441 600 | 16 588 800 |
| 1920×1088, height-aligned | 0x2FD000 = 3 133 440 | 3 133 440 | 4 177 920 |

Via `102AAB60` these addresses end up in the context +8, then `102AB3D6` writes them into
`0x24070404/0x24070408`. The role of exactly reference/reconstruction is not proven yet, so we call
them working buffers. When switching to a different format their sizes must not be silently kept.

This is strong evidence of the stock 8-bit 4:2:0 path. It does not distinguish the Cb/Cr order and
does not prove NV12 specifically instead of another two-plane layout. Increasing the capacity also
does not create the missing chroma samples: the format at the ISP output must be determined.

### What prevents finishing the producer tracing

The reconstruction has wrong function boundaries. For example, the graph attributes many calls to
`10292D28`, whereas the real code at this address is only `bx lr`; separate procedures lie further on.
`10292DFE` really passes a record into the queue, but its caller has not been recovered yet. Therefore
simply following the existing callgraph can produce a false "complete chain". No fixes to the original
reconstruction were made in this stage.

The name `encoder_input_select` at `101271C4` does not replace proof of the connection to this H.264
input. Its accesses to the buffer registry have been studied; the end-to-end connection to the
`C1D77264` queue is not confirmed yet.

## Z8 and Z9: access to the executable HEVC code recovered

The open-source project [NikonFirmwarePatch](https://github.com/XinmiaoZhao/NikonFirmwarePatch) was
found and read, a local copy of commit `75d7d094e8d1ad18a71e02f74627f864a623ccba`. Its patches target
C3.11; **they were not applied to our C3.12 or to the Z50**. Useful for the research are
`z8prores/layout.py`, `z8patch/image.py` and `z8h265/src/hooks.S`.

The project gave the base hypothesis `0x40160000`; it was then confirmed by the string addresses
assembled by real instructions of our Z8/Z9 and by the table field at offset `0x8128`.

Why the earlier search did not work: the code assembles absolute addresses in **MOVZ/MOVK** chains,
not only via ADRP/ADD or ready-made pointers in the file. The new scanner found the references, after
which they were verified by disassembly.

| Verified point | Z8 C3.12 | Z9 C5.33 |
|---|---|---|
| Start of the procedure creating the HEVC semaphores | 0x40C32D44 | 0x40C32DB0 |
| Reference to the ENC_SET_PARAM string in the diagnostic switch | 0x40C4E288 | 0x40C4E2F4 |
| The VPU version query procedure, identified by the timeout string and by register accesses | 0x40C54270 | 0x40C542DC |
| VPU register read | 0x40C3EF58 | 0x40C3EFC4 |
| VPU register write | 0x40C3EF90 | 0x40C3EFFC |

In Z8 the read/write load the MMIO base from the +0x58 field of the structure at `0xA02D3D928` and
perform a 32-bit read/write at `base + offset`. **The physical value of this base is not known from
this fragment.** The version query writes the offsets `0x104`, `0x70`, `0x100`, `0x38`, waits for
completion, reads `0x108` and `0x118`.

`ENC_SET_PARAM` is a diagnostic name of the command. The found function is not proof that a 10-bit or
4:2:2 setting has been discovered. But there is now a concrete path to the driver, not only textual
markers.

### The segment map

In both files, at the offsets `0x80A0…0x8158`, a consistent table of addresses and sizes was found:

| Field / offset | Z8 C3.12 | Z9 C5.33 |
|---|---|---|
| ROM base, 0x8128 | 0x40160000 | 0x40160000 |
| Start of the rodata area in the file, 0x80B0 | 0x14E7000 | 0x14A1000 |
| Its VA, 0x80C0 | 0x41647000 | 0x41601000 |
| Start of data in the file, 0x8148 | 0x4B13000 | 0x4AFD000 |
| RAM VA of the initialized data, 0x80D8 | 0xA02808000 | 0xA02808000 |
| Size of this area, 0x80D0 | 0x2AD000 | 0x2C7000 |

For Z8 this matches the layout of the external project. For Z9 the field correspondence is a strong
hypothesis based on the identical table structure; the execution of the copying loader was not traced.
The base ROM addresses of the HEVC were independently verified by MOVZ/MOVK references. This is a
substantial recovery of the map, but not a complete picture of all the physical/virtual mappings and
the BSS.

### Additional progress: the SPS fields and the source format

After the first pass the primary open-source CHIPS&MEDIA material in Linux was used:
[wave5-regdefine.h](https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/wave5/wave5-regdefine.h)
and
[wave5-hw.c](https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/wave5/wave5-hw.c).
They describe the packing of the profile, the level, the tier and internal_bit_depth into the SPS
register. This is a reference for comparison, not proof of the identity of all the revisions of the
Nikon and Linux IP.

488 direct calls of the VPU write function were found in each module. Among them, the writes of the
offsets 0x124 and 0x158 were singled out and studied manually. The registers are reused by different
commands, so the offset alone is not enough.

In Z8 the area `40C58660…40C58710` forms a word from the structure held in x22:

| Field | Packing | Mapping to Wave5 |
|---|---|---|
| +0xA0 | the low bits | profile |
| +0xA8 | shift 3 | level |
| +0xAC | shift 12 in one of the branches | tier |
| +0xB0 | shift 14 | a strong internal_bit_depth candidate |

The word is written by the call at `40C58710` with the offset 0x124. The corresponding Z9 call is
`40C5877C`. The match of several neighboring fields and their shifts is substantially stronger than a
single `10bit` string. But it is not traced yet where the menu sets the value 8 or 10 into +0xB0 and
how the codec is selected in this structure.

In Z8 the area `40C59B38…40C59B94` computes the chroma plane stride, writes the combined strides into
0x154, then the format into 0x158. In Z9 the corresponding calls are shifted by +0x6C. These
operations agree with the source stride/format description in Linux. The enum values of the format and
the origin of the source Nikon buffer are not recovered yet.

**These are new concrete candidates of the 10-bit encoding setting of the Z8/Z9. They do not establish
4:2:2 support in the Z50.** The Z50 E30 register and its +0x44 field are not to be identified with the
Wave5 SPS_PARAM merely because a shift 14 occurs in both places.

`stage4-wave5-format-candidates.json`, `Z_*/wave5-format-candidates.disasm.txt` and local copies of
the open sources in `wave5-reference/` are saved. The disassembled verification windows are added to
`stage4-evidence.disasm.txt`.

## Z6: HDMI studied further, the full 10-bit path not recovered yet

Tables with `HDMISRV` (file +0x1F73088) and `HDMIDETE` (+0x1F730A4) were found and matched against
the Z50. These are names embedded in the records, not direct pointers to functions; searching for the
string address as a ready-made 32-bit pointer gives no result.

A separate procedure `0x1052F032` was also found; it accesses the name `A:\HDMIRAW.KEY` (+0x50F130)
via ADR, checks the existence/opens the file and calls a further check. This belongs to the HDMI RAW
mechanism; **it must not be substituted for the 10-bit YCbCr HDMI or taken for a found internal
recording switch**. No keys were created, the mechanism was not changed.

So the color depth settings of the HDMI transmitter, the format of the buffer before the HDMI and a
possible connection of this buffer to the Z50 H.264 remain open. The match of the H.264 setup
procedures of Z6/Z50 from stage 3 holds only to the extent stated there.

## Zf / Z50II: the package check gave no decryption

Both packages have the same first 32 bytes and a marker of spaces at +0x260. An area of 1 MiB starting
at 1 MiB was checked:

- Zf: entropy 7.999844 bit/byte, all 65 536 aligned 16-byte blocks are distinct.
- Z50II: entropy 7.999799 bit/byte, all 65 536 blocks are distinct.

These properties do not determine the cryptosystem and do not allow telling well-compressed data from
ciphertext. AES, a key length or the possibility of a brute force cannot be declared on their basis.
The previous negative result of the search for a legacy XOR structure remains a negative result, not
proof of the absence of any XOR transform.

The current [nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool) was checked:
Zf/Z50II are still excluded from the supported new scheme. The original
[zf-firmware-probe](https://github.com/tonyisgd/nikon-zf-firmware-probe) directly reports that the
payload was not recovered. No available verified decryptor for these two studied packages was found.

## Where the boundary of the result lies

Closed / substantially refined: the chain of the Z50 H.264 input descriptors, the data volume formula,
the hardware plane address ports, the working buffer sizes, the Z8/Z9 ROM base, the references to the
HEVC code, the VPU MMIO functions and the segment table.

Not closed: the ability of the Z50 H.264 block itself to encode 4:2:2/10 bit; the format and the
capabilities of the ISP output; the semantics of the unknown +0x44/E30 field; the full HDMI10 path of
the Z6; the end-to-end connection of the found bit-depth/source fields of the Z8/Z9 HEVC with the menu
and the real buffer; the protection of Zf/Z50II. **A patch declaring these capabilities working is not
justified at the moment.**

For a final hardware answer one needs either documentation for exactly this block / a verified driver
of the same block with 4:2:2, or a controlled hardware experiment with a known buffer and an analysis
of the real stream. At the moment neither is available. Further static work has the concrete entry
points above, but does not guarantee discovering a capability that is absent from the firmware.

## Artifacts

- `stage4-evidence.json` and `Z_*/stage4-evidence.disasm.txt`: machine code and tables.
- `stage4-movrefs.json`, `Z_8_0312/hevc-movrefs.disasm.txt`, `Z_9_0533/hevc-movrefs.disasm.txt`: the
  found address references; the primary scanner generates candidates, the reliability of the key
  windows was verified manually.
- `stage4-hdmi-package.json`: the HDMI data windows and the statistics of the new packages.
- `stage4-maps.json`: the initial pointer search; the absence of its matches does not mean the absence
  of references — a later MOVZ/MOVK search found them.
- The scripts `stage4_evidence.py`, `stage4_movrefs.py`, `stage4_hdmi_package.py`, `query_local.py`:
  only reading the firmwares and creating research files.
