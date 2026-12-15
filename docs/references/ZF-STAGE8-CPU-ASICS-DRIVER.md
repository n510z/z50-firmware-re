# Z50 C2.60: CPU, the auxiliary controller and the H.264 driver

[Русская версия](ZF-STAGE8-CPU-ASICS-DRIVER.ru.md)

> Archival document. Original: [`Z:\proshivka\zf-research\STAGE8-CPU-ASICS-DRIVER-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE8-CPU-ASICS-DRIVER-RU.md), 2026-11-13.

13 November 2026. Reading the original extracted modules; no execution on the camera and
no firmware modification. The exact marking of the main SoC and the model of its CPU
cores could not be established. Results and hypotheses are explicitly separated below.

## System composition and degree of confirmation

| Component | Result | Basis and limitation |
|---|---|---|
| Main engine | EXPEED 6 | Nikon's official designation; not a full die number |
| Main EG program | 32-bit ARM/Thumb, MMU, caches, multi-core infrastructure | Real bootloader and OS instructions |
| Exact CPU model | Not established | No confirmed MIDR value; Cortex-A7 remains a candidate, not a fact |
| OS of the main module | SOFTUNE REALOS/ARM present | A Fujitsu copyright string and RTOS code; not proof of the whole die's vendor |
| H.264 driver | Built-in driver, name AH264Driver in the table | No public SDK/IP number found; it is not the Linux Wave5 driver |
| Auxiliary EX program | Cortex-M / STM32F4-compatible peripheral map | Vectors and real code; agrees with STM32F412 in the repair database |
| Main ASIC marking | Not established | EI-223/EI-224 from other cameras must not be transferred to the Z50 |
| H.264 capabilities beyond stock | 4:2:2 and 10-bit not proven | DMA setup is not encoder capability |

Nikon officially lists EXPEED 6 for the Z50:
https://www.nikon.com/company/news/2019/1010_zmount_01/

## 1. The CPU and EG startup

Entry `10020000` branches to `1002BC88`. The latter sets up:

- SCTLR/MMU/caches via CP15: `1002BCC4..1002BD18`;
- ACTLR: `1002BCDC..1002BCE8`;
- exception vectors via VBAR: `1002BD20..1002BD28`;
- reads MPIDR at `1002BD2C`, extracts the core number;
- selects separate stacks with a `0x4000` stride by core number;
- a WFE wait branch `1002BF90` is provided for the non-primary core;
- OS code, e.g. `100349C8`, uses MPIDR & 3 as an index.

The latter shows design for numbers 0–3 but does not by itself prove four physically
enabled cores. A software table's size must not be presented as the number of actually
working cores.

`100200D4..100200F4` sets the architectural timer frequency via CNTFRQ.
The literal `10020170 = 48 000 000`. This is **48 MHz for the timer, not the CPU
frequency**. `10020324/10020334` reads CBAR, from which the interrupt controller
interface bases are derived with the +0x1000/+0x2000 additions.

The scanner checked ARM/Thumb candidates for CP15 c0 reads in EG/EX/TPT.
823 candidates were found in the EG (including random data decodings). No direct MIDR
read instruction `MRC p15,0,Rt,c0,c0,0` was found in this search. No verifiable
aligned MIDR-like constants for the selected A5/A7/A8/A9/A15/A53 cores were found
either. This is a limited negative result: bootloader ROM, code outside the package,
compressed fragments and the real MIDR were not researched.

The official MIDR description and the Cortex-A7 number 0xC07:
https://documentation-service.arm.com/static/602cf701083323480d479d18

## 2. What the found names actually mean

`AH264Driver` — a string at ROM `11E0AEF7`, after data copying at RAM `C18FD8E3`. It
sits in a name table together with AExternalIoDriver, ADisplayDriver, AImageProcessDriv,
AIpuDriver. This is a software component name, not the marking of licensed hardware IP.

`H264EV1` at `102BEE20` is passed via ADR from `102BECF8` into `101730F4`. The latter
creates an RTOS event-flag object (through `10035F04`). Consequently, **EV1 is the name
of a synchronization object; the codec must not be called the H264EV1 model and a
hardware revision must not be inferred from the string**.

The string `SOFTUNE REALOS/ARM ... FUJITSU SEMICONDUCTOR LIMITED 1999` is at `11AF0250`.
The copyright date is not the date of the CPU or of the firmware.

## 3. H.264 register reads

The chain `102BF616 -> 102BED0A` is confirmed:
`*destination = MMIO[0x24070000 + offset]`.
9 direct BL/B.W call sites to the external wrapper were found plus one transition of the
wrapper itself. This is NOT the complete list of accesses: indirect calls through
pointers are present.

In particular, `102BF7D6` loads the pointer `102BF617` from `102BF918`, and `102BF7F6`
calls it via BLX r6, reading the offset `0xC20`.
A direct-BL-only scanner necessarily misses this path.

| Offset | Observed use | What can be concluded |
|---|---|---|
| 0x4F0 | The program changes the low four bits; reset saves and restores state | Managed state, not a proven hardware-capabilities register |
| 0x4FC | Setting bit 12, waiting for bit 15; save/restore | Control/state; not a model identifier |
| 0x47C | A write, then waiting for bit 0 to clear | Handshake/ready, exact role not established |
| 0xC20 | Waiting for bit 4 after command 0x400 into 0xC00 | Command execution state |

Other read paths through pointer tables are present in the encode/decode handlers.
Reconstructed C is useful for navigation but may hide indirect calls and unroll
functions incorrectly. There is still no GET_VPU_INFO analogue with reliably recognized
Z50 format flags.

## 4. Why the Z8/Z9 could be matched to Wave5

The match rests on a set of independent features:
command QUERY=0x4000, query option=0, the command/busy/result registers;
property reads from 0x12C, the handling of bits 3/11 and the versions;
the matching packing of profile/level/tier/bitdepth in 0x124 and source stride/format
in 0x154/0x158. This is substantially stronger than a matching firmware string.
The exact silicon revision of the Z8/Z9 was not established by live reads either.

Open primary sources:

- https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/wave5/wave5-hw.c
- https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/wave5/wave5-regdefine.h

For the Z50, the CODA and Hantro H1 maps were also checked. No match to the available
set of registers and operations was established. This does not prove that such vendor
technologies were never used inside; there are as yet no grounds to name a specific
family.

- https://github.com/torvalds/linux/blob/master/drivers/media/platform/chips-media/coda/coda_regs.h
- https://github.com/torvalds/linux/blob/master/drivers/media/platform/verisilicon/hantro_h1_regs.h

## 5. The separate EX controller

`ex1630_021000.bi.payload` (524288 bytes):
SHA-256 `245f6a293c3bc305ad7aabe317f9655e2f4dbdbb5f087b8ccb69418251d67d92`.

The first words: SP=`0x20000C08`, reset=`0x080002B5`. With the Flash base `0x08000000`
the reset address leads to coherent Thumb code at `080002B4`. The image contains the
addresses RCC `0x40023800`, Flash controller `0x40023C00`, GPIOA `0x40020000`. They
match the STM32F4 map, including the STM32F412. No literal DBGMCU_IDCODE read of
`0xE0042000` was found; the composite address could have been formed differently.

The repair database lists an STM32F412 and D9TBZ memory over the DSP for the Z50.
That is external evidence, not our own reading of the board marking. The combination of
the database data and the EX code gives strong confirmation of the auxiliary controller
family; the full package suffix and revision are missing.

- Component database: https://photo-parts.com.ua/parts/dbphp.php?part=nikon
- STM32F412 map: https://www.st.com/resource/en/reference_manual/rm0402-stm32f412-advanced-armbased-32bit-mcus-stmicroelectronics.pdf
- Family specifications: https://www.st.com/en/microcontrollers-microprocessors/stm32f412.html

The STM32F412 has a Cortex-M4/FPU with a 100 MHz maximum rated frequency.
That is not the established controller frequency in the Z50 and not the EXPEED
frequency. The EX's connection to specific camera functions (power, shutter, etc.) is
not traced yet.

## What is required for an exact answer

1. Main CPU: the actual MIDR, the configuration of active cores; the frequency from a
   recovered PLL/divider tree or a hardware measurement.
2. Main ASIC: credible marking under the memory / board documentation, or a recognized
   hardware product ID. Kinship with Milbeaut does not give the exact SKU.
3. Encoder: documentation of the matching IP or a recovered capability query, then a
   test input and a decoded 4:2:2/10-bit result.
4. Independent recording of a new format: consistent ISP, DMA, memory, encoder and file
   stream. A format present on only one segment is not enough.

The public SC2000 has Cortex-A7 cores and hardware HEVC/AVC, but **the Z50 is not
identified as an SC2000**. Its datasheet must not be transferred to the Z50:
https://www.prnewswire.com/news-releases/socionext-introduces-new-milbeaut-image-processor---the-most-advanced-and-full-featured-4k-product-available-today-300385282.html

## Artifacts

`stage8_identity.py`, `stage8_detail.py`, `stage8_encoder_reads.py`,
`stage8_ex_controller.py` and the corresponding JSON/listings.
The CNTFRQ literal assertions, the MMIO addresses, the indirect-read pointer and the
event string were verified. The presence of an instruction or a constant does not
substitute for proof that a branch executed on a specific camera.
