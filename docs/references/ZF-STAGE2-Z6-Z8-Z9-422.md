# Z6 / Z8 / Z9: 10 bit and 8-bit 4:2:2 for the Z50

[Русская версия](ZF-STAGE2-Z6-Z8-Z9-422.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE2-Z6-Z8-Z9-422-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE2-Z6-Z8-Z9-422-RU.md), 2026-11-12.

Date: 2026-11-12. A supplement to REPORT-RU.md. Static analysis of the original images; no camera
patch was created.

## The result

8-bit 4:2:2 is worth researching separately from H.265. It does not require a new codec in principle,
but it requires 4:2:2 support from the H.264 encoder itself, consistent input buffers and a correct
SPS. The support of these capabilities by the hardware encoder of the Z50 is not established yet. The
found profile setting byte is a candidate for study, not a ready unlock.

The Z6 is indeed useful as a donor of EXPEED 6 knowledge: exact matches of the H.264 setup code and of
the input plane calculation with the Z50 were found. However, the studied internal encoding path of
the Z6 keeps the same profile setting of 100. A ready internal 10-bit mode was not extracted from the
Z6.

The Z8/Z9 are useful for the new container path of HEVC: concrete hvc1/hvcC templates were found. They
need to be filled with the parameters of a real HEVC stream. They do not replace the video encoder and
do not allow recording 10 bit from an already quantized 8-bit frame.

## 1. The Z6 firmware

The official Z6 C3.80 was downloaded:

- Page: https://downloadcenter.nikonimglib.com/en/download/fw/557.html
- File: `Z_6_0380.bin`, 34923366 bytes.
- SHA-256: `ff978ffdf77c58c0b861a06e16d432d5886969f3cdd05d62f6c8e82e8a4cea54`.
- The catalog, the CRC of the four modules and the CRC of the package verified successfully.
- ex1620, _tpj01, eg1620, vr1620 extracted; details in `z6-analysis.json`.
- EG without the two-byte CRC: 33502840 bytes, SHA-256
  `2953fe932d00d160d9794d8dea0625aeaadf9e0cb82aebca37fe4a79e860ec35`.

The Nikon manual states separately: with 10-bit HDMI and 3840x2160, video is not recorded to the card.
N-Log is also recorded to an external device. This is a limitation of the stock implementation, not
proof of the physical impossibility of any other mode.
Source: https://onlinemanual.nikonimglib.com/z7_z6/en-nsg/10_connections_04.html

## 2. Byte-by-byte comparison of the Z6 and the Z50

For the Z6 the base 0x10020000 is also stated in the available
`emulator/upstream/z6-qemu/docs/firmware.md`; the size there includes the CRC. The addresses below here
are obtained by adding this base to the EG offset.

| Area | Z50 C2.60 | Z6 C3.80 | Evidence |
|---|---|---|---|
| Start of the studied H.264 parameter constructor | 0x102aa8b2 | 0x1029515e | A consistent disassembled sequence and a match of the body below |
| The parameter initialization block | 0x102aa8d2 | 0x1029517e | 86 bytes match completely |
| Load of the value 100 | 0x102aa8da | 0x10295186 | `mov.w r3, #0x64` |
| Store of this value | 0x102aa8ec | 0x10295198 | `strb.w r3, [r4, #0x60]` |
| Calculation of the input frame plane addresses | 0x10127252 | 0x10128f58 | 36 bytes match completely |

Next to the +0x60 field, +0x61 is filled with the values 41/42/50/51 depending on the mode. Together
with the call context this is a strong candidate for profile_idc and level_idc. But the exact passing
of the +0x60 field into the SPS is not traced yet; the semantics cannot be declared finally proven on
the strength of a constant alone.

`z6-z50-exact-matches.json` and the disassembler listings in the Z6 and Z50 directories are saved. The
match of the 32-byte prologue of the two mux functions is separately noted by the script: it only
gives candidates, since an identical prologue does not identify a function unambiguously.

In the Z6 EG were found `H264EV1` at the file offset 0x288ff0, `AH264Driver` at 0x1f720f7,
`CMovieFileService` at 0x1f724b7, `HDMISRV` at 0x1f73088. `A:\HDMIRAW.KEY` is the string of a separate
RAW/HDMI mechanism; it does not prove the presence of 10-bit internal encoding.

## 3. How the Z50 file is formed now

In the available decompiled code a connected area was checked:

1. `0x10276bec encoder_parameters` collects the parameters from the mode table, including the
   bitrates.
2. `0x10276b42 encoder_buffer_layout` sets the fixed memory areas.
3. `0x10276caa encoder_setup` passes the parameters to the encoding service.
4. `0x10292d32 encoder_service_submit` copies 0x14 bytes of parameters and 0x20 bytes of the buffer
   description, signals the service and waits for an event.
5. `0x102aa8b2` forms a more detailed H.264 block, including the studied +0x60/+0x61.
6. `0x10277d18 mux_setup` sets up the multiplexer buffers, the geometry, the time scale, the audio
   parameters and the start via the service.
7. `0x102c23c4 mux_avc1_write1` and `0x102c2506 mux_avc1_write2` build the AVC sample entry and avcC,
   appending the passed SPS/PPS. The first function takes the profile/compatibility/level bytes from
   the passed SPS, it does not create new encoding capabilities.

This is a list of verified nodes and contracts, not a complete proven graph of all the calls. The
names are taken from the project annotations; the directory categories are inaccurate in places (for
example, the H.264 constructor lies in lib/efiutils).

The last point is essential: changing the container bytes so that a player shows 4:2:2 or 10 bit is
pointless without the corresponding stream from the encoder.

## 4. What the Z8/Z9 add for HEVC recording

Not only the textual names but also the surroundings of the binary templates were checked:

| Object | Z8: offset in EG | Z9: offset in EG |
|---|---|---|
| hvc1, the first template | 0x2952064 | 0x1e2e564 |
| hvcC after it | 0x29520ba | 0x1e2e5ba |
| hvc1, the template with HEVC Coding | 0x29520d9 | 0x1e2e5d9 |
| hvcC after it | 0x295212f | 0x1e2e62f |

Before the hvc1 there is a length of 0x56 (86), before the hvcC — 0x24 (36). These are templates with
unfilled parameters, not the final boxes of a recorded movie. In particular, the zero profile/depth
fields extracted from the template must not be taken for the parameters of a working camera mode.
Nearby there is a ProRes template `apch`.

The scan of the Z6/Z50 found avc1/avcC but not hvc1/hvcC. The absence of matches of four bytes is
limited evidence, not proof of the absence of any other mechanism.

For a real HEVC implementation in the Z50 one would need: an encoder producing correct frames;
obtaining the VPS/SPS/PPS; building the hvcC and the sample entry; agreeing on the NAL packaging, the
time stamps, the sample sizes, the key frames and the finalization of the file. Transplanting the hvcC
template solves only a small part.

Additionally the AArch64 code of the boot start of the Z8 EG was checked (`msr daifset`,
`mrs currentel`, `mrs mpidr_el1`); the Z50 uses ARM/Thumb in the studied main path. This is direct
evidence of an architectural difference of the boot components. It does **not** mean that the
architecture of every section and every driver of the Z8 is automatically determined.

The automatic searches for direct pointers and ADRP+ADD over a simple linear map did not establish
references to the HEVC strings. For further decompilation the mapping of the sections into memory must
be recovered; empty results do not mean the absence of calls. In this work the HEVC function addresses
were not invented from the file offsets of strings.

Artifacts: `mux-template-inspection.json`, `Z_8_0312/boot-a64.disasm.txt`, `pointer-candidates.json`,
`a64-adrp-candidates.json`, `a64-scatter-candidates.json` in the donor directories.

## 5. Is even 8-bit 4:2:2 possible?

The status so far: **the capability is not established**. This is a separate, reasonable research
priority, but not a confirmed simpler unlock.

The checks must be done separately:

- What format arrives from the ISP: a true 4:2:2 or an already vertically decimated 4:2:0.
- Whether the encoder accepts 4:2:2 without an internal conversion to 4:2:0.
- Whether it can encode the additional chroma information and form the corresponding SPS.
- Whether the UV buffer sizes, the stride, the DMA descriptors and the memory bandwidth suffice.
- Whether the multiplexer stores correct SPS/PPS and finalizes the file.

In H.264 the High 4:2:2 profile has profile_idc=122; for an actual 4:2:2 a chroma_format_idc=2 is
needed. For 8 bits both bit_depth_*_minus8 are 0. The profile 122 by itself does not guarantee 4:2:2:
it also allows a smaller subsampling. Substituting 100 with 122 without changing the encoding and the
SPS is not an implementation.

Source of the requirements: ITU-T H.264, Annex A.2.6 and the SPS syntax/semantics:
https://www.itu.int/rec/dologin_pub.asp?id=T-REC-H.264-202408-I%21%21PDF-E&lang=e&type=items

4:2:2 keeps twice as many chroma samples as 4:2:0 with the same luma plane. Therefore the total packed
uncompressed 8-bit buffer grows from 1.5 to 2 bytes/pixel (+33.3%, not twice). Examples, without
alignment and repeated memory accesses:

| Format | Bytes per frame | Stream at 30 frames/s |
|---|---:|---:|
| 1920x1080, 8-bit 4:2:0 | 3110400 | 93.312 MB/s |
| 1920x1080, 8-bit 4:2:2 | 4147200 | 124.416 MB/s |
| 3840x2160, 8-bit 4:2:0 | 12441600 | 373.248 MB/s |
| 3840x2160, 8-bit 4:2:2 | 16588800 | 497.664 MB/s |

This is the stream of frames before encoding, not the required bitrate of the compressed video to the
card. Uncompressed recording bypassing the encoder would require an SD and file path speed separately
confirmed; it must not be counted as a free alternative to H.264.

The verification of a future result must include the SPS, the decoding of the movie and a test for
real vertical chroma detail: an upsampled 4:2:0 can also be packed into a declared 4:2:2. Similarly, a
10-bit file can contain merely extended 8-bit values.

## 6. What remains unknown

The chain of the 10-bit HDMI selection of the Z6 down to concrete ISP/HDMI registers is not recovered.
The bit-depth drop point in the Z50 is not proven. The hardware H.264 capabilities for High
4:2:2/High 10 are not identified. The graph and ABI of the Z8/Z9 HEVC with a section map are not
established. There is no real Z50 recording with the new formats.

The next concrete milestone for the Z50: trace the studied H.264 block from the constructor to the
consumers and to the SPS generator/hardware registers. The scan of the LDRB +0x60/+0x61 is already
saved in `z50-profile-reader-candidates.json`, but it contains many foreign structures: a field offset
match by itself does not confirm a connection. For the Z8/Z9 first a section load map is needed, then
xrefs to the HEVC and the muxer.

## Reproduction

Python: `%USERPROFILE%/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe`.
Capstone is installed only in `zf-research/python-libs`; the global environment was not changed.

```text
python zf-research/stage2_scan.py
python zf-research/stage2_match.py
python zf-research/stage2_profile_readers.py
python zf-research/stage2_mux_templates.py
```

The scripts work with local files, do not connect to the camera and do not create an installable
firmware.
