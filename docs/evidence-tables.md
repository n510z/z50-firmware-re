# The evidence tables: what is recorded in them and what follows

[Русская версия](evidence-tables.ru.md)

A reader's guide to the [`evidence/`](../evidence/README.md) folder — the small text
tables that back the claims of this repository. Every table is the output of one of
our scripts over a decrypted firmware image (or a log of code execution in Unicorn);
this document explains what each table family shows, with short excerpts, and which
repository documents they support. Firmware images are not part of the repository, so
every address below is an address from the bytes of the Z50 C2.60 EG image (or the
secondary ARM926 image inside it), not a link to a file.

Tags used in this document and in [`evidence/`](../evidence/README.md):
**[STATIC]** — derived from image bytes / disassembly, not executed; **[UNI]** — the
code was executed in Unicorn; **[SDK]** — the second side of the comparison, the
public Socionext m10v SDK sources. The full repository legend is in the
[root README](../README.md).

## 1. Interrupt name tables (IRQ)

Files: `irq-name-table-z50-z6-z30.txt`, `irq-name-table-z8-expeed7.txt`.

Inside the firmware payloads there is a table mapping GIC interrupt numbers to SoC
node names. We extracted it from three EXPEED 6 images (Z50, Z6, Z30) and one
EXPEED 7 image (Z8). Excerpt (all three EXPEED 6 tables match line by line):

```text
8:A926_COM_RX
9:A926_COM_TX
17:IPCU_0
...
78:H264
97:GEVG_GP
```

What follows from this [STATIC]:

- the EXPEED 6 interrupt map is identical across the Z50/Z6/Z30 — one SoC generation;
- the table contains the `A926` core (the secondary one, see §3), IPCU
  (inter-processor interrupts), `H264`, `GEVG_*` (graphics), `JPEG_*`, USB, SD, HDMI —
  the full peripheral list consistent with the drivers known from
  [tkernel-os.md](tkernel-os.md) (`tk_def_int` registrations);
- the Z8 table is different: `W521C` (codec), `PRORES`, `PERSUIT_*`, `XM6_*` — an
  incompatible generation, so porting code "Z8 → Z50" by interrupt numbers is
  impossible (see [container-format.md](container-format.md) §3 on the new packaging).

The script [`compare_irq_mb86s7x.py`](../tools/evidence-tools/README.md) checks these
numbers against the public DTS of the MB86S70/73 family (LKML): the numbering scheme
"SPI N → GIC 32+N" matches. That is a comparison with an external public source, not
with Nikon documentation.

## 2. Main CPU startup: CP15 and the boot sequence

Files: `cp15-register-reads.txt`, `z50-cp15-boot-disasm.txt`, `z50-boot-sequence.txt`.

A static scan finds dozens of CP15 system-register reads before the OS kernel:

```text
ARM-mode MRC p15: MPIDR(0, 0, 0, 5):745, SCTLR(0, 1, 0, 0):6, ACTLR(0, 1, 0, 1):1,
CPACR(0, 1, 0, 2):2, TTBR0(0, 2, 0, 0):1, CNTFRQ(0, 14, 0, 0):1, ...
```

And the walkthrough of the entry `0x10020000` shows a classic loader-less ARM start:

```text
1002bc88 mov r0, #0            ; zeroing the registers
1002bcc4 mrc p15, #0, r0, c1, c0, #0   ; SCTLR: disable MMU/caches
1002bd20 ldr r0, [pc, #0x2a0]
1002bd24 mcr p15, #0, r0, c12, c0, #0  ; VBAR
1002bd2c mrc p15, #0, r0, c0, c0, #5   ; MPIDR → core number
1002bf98 wfe                    ; non-primary cores wait
```

What follows from this [STATIC]: the details and conclusions (per-core stacks, WFE,
CNTFRQ=48 MHz, CBAR) are laid out in [tkernel-os.md](tkernel-os.md) §4 and
[ZF-STAGE8-CPU-ASICS-DRIVER.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.md); the tables
here are the primary byte-level evidence behind those claims. The `dump_sysconf.py`
script additionally prints the text SYSCONF table of T-Kernel (`TSysPrNum`/`TKerPrNum`
— the processor counts) at 0x10552080.

## 3. The secondary ARM926 core: IPCU and the Bluetooth stack

Files: `arm926-ipcu-handlers.txt`, `arm926-ipcu-command-map.txt`,
`z50-arm926-cam-codes.txt`, `z50-arm926-bt-adr-xrefs.txt`,
`z50-arm926-bt-string-xrefs.txt`.

A second image lives inside the EG module — the ARM926 core (where it is copied from
and to — [container-format.md](container-format.md) §4). Its code is a complete
Bluetooth stack: the strings `SPP_Open`, `Pairing OK`, `PSM Registered %04x.` and the
chip version

```text
BCM4345C0_003.001.025.0187.0364   str 0xc110cf94  literal@ 0xc10d8d1c
```

point to a pairing with a Broadcom/Cypress BT/Wi-Fi chip of the BCM4345C0 family
[STATIC].

Communication with the main CPU goes through the IPCU (mailboxes). The command
dispatcher is `0xc1018db8`, the table of 115 handlers is `0xc123fdb4`. We executed
every handler in Unicorn and recorded what it posts [UNI]:

```text
[  0] c1018e46 grp=1 code=0x02 ... | CAM_INIT_ACCEPT
[ 10] c1018eb2 grp=1 code=0x0c ... | CAM_SETPIN_ACCEPT
[ 85] c1019306 no post (n=20000 pc=00009af0 )
```

61 of the 115 handlers returned an "accept" reply in the harness; the rest are
recorded as "no post" (with the executed instruction count and the final pc; some are
`UC_ERR_EXCEPTION` crashes — the limits of the harness, not of the firmware). The full
decoding of the command names is the function `0xc1091508` (executed in Unicorn):

```text
0x1000  CAM_INIT_ACCEPT
0x1100  CAM_SPPOPEN_ACCEPT
0x2100  CAM_GATTCCONNECT_ACCEPT
0x4005  CAM_PAIRING_COMPLETE
```

The meaning of the families: `0x1xxx` — classic BT (SPP, FTP), `0x2xxx` — BLE,
`0x4xxx/0x5xxx` — events. The `CAM_*` names are research annotations from the
firmware itself, not Nikon documentation.

## 4. The EG ↔ ARM926 bridge: IPCU channels 2 and 6

Files: `z50-eg-arm926-ch2-callers.txt`, `z50-eg-bt-wrapper-callers.txt`,
`z50-eg-bt-wrappers-ch6.txt`, `z50-eg-bt-event-handlers.txt`.

On the EG side we found the wrappers that send commands to the ARM926. The channel-2
wrapper (`0x1030cc1c` → `0x1030b402`) is called 114 times with the command number in
`r0`; for every command the table gives the wrapper and its caller:

```text
cmd   0 INIT                 wrapper 1030bf3a callers: 102fa35a(in 102fa344)
cmd  14 INQUIRY              wrapper 1030c0b8 callers: 102fa51e(in 102fa4e8)
```

Channel 6 is the second set (22 wrappers, commands 0x00–0x15; the file header calls it
the "Bluetooth CAM API"). The events of the BT stack are registered in EG by the
registrar `0x102fa2ca`:

```text
102e6b66 code=0x4000 CAM_ACCESS_COMPLETE handler=0x102e6a8b
102e6ba2 code=0x4100 CAM_SPP_CONNECT       handler=0x102e6a23
102e4970 code=0x5100 CAM_GATT_CONNECT      handler=0x102e484f
```

What follows from this [STATIC]: the implementation of "remote control over
Bluetooth" lives in two places — the stack in the ARM926 and the handlers in EG; the
channel/command/handler triples give the full map of that path. These tables are not
directly tied to a live camera: the execution is Unicorn, not the camera.

## 5. Graphics: the EGL and OpenVG entry tables

Files: `z50-egl-entry-table.txt`, `z50-openvg-egl-entry-table.txt`.

The EG image contains ready-made name→function tables (41 EGL entries and 111
OpenVG/VGU entries), i.e. the graphics stack is built with full EGL/OpenVG interfaces
and the vendor extensions `DMP`/`DMPX`:

```text
0x11d0e300  0x10510139  eglGetError
0x11d0e340  0x105116b1  eglCreateWindowSurface
0x11d0e440  0x1051422d  eglCreateWindowSurfacePointerDMPX
0x11d0ea60  0x104e32b1  vgImageSubDataYUVsemiplanarDMP
```

What follows from this [STATIC]: an application on the camera can obtain an EGL
surface and draw through OpenVG; the `DMPX` extensions work with buffer pointers
directly (bypassing copies) — consistent with the module pipeline
[module-pipeline.md](module-pipeline.md) (EG functions called directly from T-Kernel
tasks). The exact match of the `DMP` suffix to a specific IP vendor is not claimed
here. The addresses and names can be checked against the decompile index
`index/INDEX.csv` in the sibling repository
[z50-ghidra](../z50-ghidra/README.md); the search methodology is
[how-it-was-found.md](../z50-ghidra/docs/how-it-was-found.md).

## 6. Shared identifiers with the Socionext m10v SDK

File: `m10v-sdk-vs-z50-common-identifiers.txt`.

Strings and names from the Z50 image are matched against the public SDK tree
`target\cpu_tkernel\` (Socionext m10v / MILLBEAGLE):

```text
Copyright        1547  include\mptk_cfg_label.h
TKerPrNum           2  config\kernel_cfg.c
SD0_Card_Init       2  ...\media_driver\include\sd0_driver_info.h
```

What follows from this [STATIC]+[SDK]: hundreds of shared identifiers (the T-Kernel
configuration symbols `TMax*`/`TSys*`, the SD driver names `SD0_*`, the MTP/PictBridge
names) confirm that the base firmware is built from the same family of code as the
public SDK — an independent support for [tkernel-os.md](tkernel-os.md) §1 (T-Kernel
inside EG) and for reading the structures in [usb-debugging.md](usb-debugging.md).
The table is a list of matches, not a statement about licensing.

## What these tables do not prove

- All tables except the IPCU logs are static [STATIC]: they show that code and data
  are present in the image, not that the path runs on the camera.
- The Unicorn logs [UNI] — execution in a model with stub services, not on hardware.
- Not a single line of these tables was obtained from the physical camera; live
  measurements are separate work ([usb-debugging.md](usb-debugging.md),
  [ZF-STAGE10-LIVE-USB.md](references/ZF-STAGE10-LIVE-USB.md)).

## How to reproduce

The scripts and ready-made commands are in
[`tools/evidence-tools/README.md`](../tools/evidence-tools/README.md); you need a
decrypted EG image (how to obtain one — [xor-and-keys.md](xor-and-keys.md)).

## Related documents

[tkernel-os.md](tkernel-os.md) · [container-format.md](container-format.md) ·
[module-pipeline.md](module-pipeline.md) · [usb-debugging.md](usb-debugging.md) ·
[xor-and-keys.md](xor-and-keys.md) ·
[evidence/README.md](../evidence/README.md) ·
[ZF-STAGE8-CPU-ASICS-DRIVER.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.md)

## Provenance

- workspace: [`mv10/evidence`](../mv10-workspace/evidence/) — the originals of the tables
  (November 2026);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — the originals of the scripts;
- workspace: [Socionext documentation index](https://github.com/n510z/z50-open-gate/tree/main/collection/nikon-research-landscape/docs/socionext-docs) — the public PDFs/HTML
  (the MB86S70/73 DTS from LKML, Socionext documents) used for the comparison.
