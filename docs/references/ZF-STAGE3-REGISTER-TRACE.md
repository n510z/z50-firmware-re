# Z50 / Z6: H.264 parameters traced down to hardware registers

[Русская версия](ZF-STAGE3-REGISTER-TRACE.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE3-REGISTER-TRACE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE3-REGISTER-TRACE-RU.md), 2026-11-12.

A continuation of the static research. The camera firmware was not modified; test video
recording and the operation of new formats were not verified.

## What was established

A chain was traced through the reconstructed Ghidra C, and the key memory accesses were
verified against the original decrypted module:

`102935dc → 102aa8b2 (parameters) → 102aab60 (context)`;
`10293a8c → 104d5f92 → 102ab4c0 → 102ab3d6 → 102aac10 (parameter writes)`.

The context stores a pointer to the parameter block in its first word. This is therefore
a link with the right structure, not a search for random accesses to offset +0x60.

In the Z50, the function `102bf612` jumps to `102bed04`. The latter executes
`ldr r2,[pc,#0x120]; str r1,[r0,r2]; bx lr`. The literal at `102bee28` equals `24070000`.
Consequently, the offsets being passed are indeed added to this hardware-register base.

| Parameter-block field | Purpose per static analysis | Write address |
|---|---|---|
| +0x60, initial value 100 | Strong profile_idc candidate; the direct path to the register is confirmed | 0x24070E30, low 8 bits with the usual neighbouring fields |
| +0x61, values 41/42/50/51 | Strong level_idc candidate; also used by the constraint tables | 0x24070E34 |
| +0x44 | Unknown field, stock 0; shift 14 | 0x24070E30 |
| +0x48…+0x5C, step 4 | Six fields, stock 0; shifts 8…13, likely profile-constraint flags | 0x24070E30 |

The E30 formula: `u8[p+44]<<14 | u32[p+5c]<<13 | u32[p+58]<<12 | u32[p+54]<<11 | u32[p+50]<<10 | u32[p+4c]<<9 | u32[p+48]<<8 | u8[p+60]` (offsets here are hexadecimal).

Calling +0x44 a chroma_format_idc switch is not allowed: the semantics are not
established. No direct write of these fields into the bits of a finished SPS has been
traced yet. What is established is control over the hardware block, not its response to
non-standard values.

88 write calls with a literal register offset were extracted from the procedure. That
is the number of calls in the reconstructed text, not the number of unique registers and
not the full list of driver writes. One additional write uses a computed address.

## Comparison with the Z6

The corresponding Z6 procedure was found at `0x102954BC` (file offset `0x2754BC`).
1770 bytes were compared against the Z50 procedure `0x102AAC10`.

After normalizing call addresses, external branches and internal relative branches, no
instruction differences remained. The area +0x2E…+0x37 is excluded: execution jumps over
it; it holds alignment and literals that a linear disassembler mistakenly shows as
instructions. In particular, the literals C1807E78 / C1807FF8 differ, not a color
component load instruction.

This confirms identical formation of this procedure's arguments. The equivalence of all
called functions and of the whole hardware pipeline is NOT established by this
comparison. But no additional 10-bit encoding parameter was found in this Z6 procedure.
The Z6's 10-bit HDMI by itself does not provide a ready in-camera recording mode for the
Z50.

## What is still unknown — in order of usefulness

1. **Does the Z50 hardware H.264 encoder support 4:2:2.** The register semantics are
   needed, including the unknown fields, or a confirmed driver of the same hardware
   block with such a mode. The ability to write the number 122 instead of 100 does not
   prove High 4:2:2 support.
2. **Where chroma_format_idc and bit depth are set.** No reliably identified switches in
   the traced chain. Their absence in this analysis does not prove the hardware absence
   of the mode.
3. **The encoder input buffer format.** `101271c4` sets two addresses with an alignment
   and the second offset computed from the size product. This does not yet prove
   NV12/NV16: the buffer producer, the real stride, the color-plane size and the
   DMA/ISP settings are needed. Changing a file header is not enough.
4. **The boundary between SPS generation and image encoding.** Which fields the hardware
   block uses only for headers and which change pixel processing needs to be
   established. The MOV multiplexer copies SPS/PPS; it does not convert 4:2:0 to 4:2:2.
5. **The Z6 10-bit HDMI.** The full chain from the menu setting to the ISP, buffer
   packing and HDMI has not been found yet; whether such a buffer is available to the
   Z50 encoder is not established.
6. **Z8/Z9.** Porting functions requires recovering the load map and the HEVC driver
   references, separating encoder from decoder, and establishing the hardware interface.
   The strings and hvcC templates found earlier are insufficient. No Z8/Z9 analysis was
   performed in this stage.
7. **Zf/Z50II.** The payload is not decrypted yet; no encoder analysis of those firmware
   packages was performed.
8. **Result verification.** Until there is a modified file, hardware execution and a
   control clip, nothing is proven. Future verification requires SPS, decoding and
   checking the real color information; a profile indication in metadata is not enough.

The next concrete step is recovering the Z50 input DMA/ISP path and identifying the
unknown fields of the E30 register. For 8-bit 4:2:2 this is now closer to the original
research question than porting the Z8/Z9 HEVC code without a memory card and a
compatible hardware interface. This is the research priority, not a promise of
feasibility.

## Reproducibility

Script: `stage3_register_trace.py`; results: `stage3-register-trace.json`,
`z50-register-writer.disasm.txt`, `z6-register-writer-2754bc.disasm.txt`.

SHA-256 of the studied payloads without the trailing CRC:

- Z50: `62c9d9ecd5db187456af72249aeef80b4f5e79e936c836f000d720a8c539efc2`
- Z6: `2953fe932d00d160d9794d8dea0625aeaadf9e0cb82aebca37fe4a79e860ec35`

The script only reads payloads and creates research artifacts. The folder names of the
reconstruction (`efiutils`, `network`) were not used to infer function purpose.
