# 04. USB: what is possible, what is not, how to debug

[Русская версия](04-usb.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\docs\04-USB-RU.md`](../../mv10-workspace/docs/04-USB-RU.md), 2026-11-14.

Tags (the tags of the original are given in Latin form): [S] — static (image and decompiled-code analysis); [К] — verified on the camera; [U] — Unicorn on real firmware code; [М] — model only (fake-camera test stand); [Q] — QEMU boot.
Date: 2026-11-14. Sources: [`emulator/docs/research/PTP-DEBUGGER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/PTP-DEBUGGER-RU.md), [`USB-DEBUG-PLAN-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/USB-DEBUG-PLAN-RU.md),
[`USB-S70R-CAMERA-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/USB-S70R-CAMERA-RU.md), [`AUDIO-STACK-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/AUDIO-STACK-RU.md) §8, [`emulator/tools/z50_usb/INSTRUCTION-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/z50_usb/INSTRUCTION-RU.md).

## 1. Limitations

| What | Verdict | Class |
|---|---|---|
| Camera as a host (gamepad, flash drive, keyboard) | **no**: there is no USB host stack in the image, no power is supplied to the connector | [STATIC] |
| Protocol | PTP/MTP; the menu must be set to MTP/PTP | [CAM] |
| Driver on the PC | stock Windows (WPD), no custom one needed | [CAM] |
| Camera off, cable connected | 11 operations, live view forbidden | [CAM] |
| Camera on | 73 operations | [CAM] |
| Record button with USB connected | does not work; recording is started from the PC | [CAM] |
| Clip playback with USB connected | unavailable | [CAM] |
| Transfer speed | not measured; a full debugger read during recording took seconds, once — tens of seconds | [CAM] |

The chip has a single `USB` block (one interrupt in the table). Host mode is not excluded by the hardware,
but there is neither a driver nor power — for the project this is a "no".

## 2. What is available without patching the firmware

| Operation | What it does |
|---|---|
| `0x9201`, `0x9203`, `0x9202` | start live view, take a JPEG frame 640×360, finish |
| `0x920A`, `0x920B` | start and stop video recording |
| `0x90C7` | event queue |
| `0x90CA` | the list of 231 Nikon properties |
| `0x101B`, `0x1009` | part of a file and the whole file |

Properties:

| Code | Meaning |
|---|---|
| `D1F0` | PC control mode. Set to 1; the camera does not allow setting it back to 0, it is reset by powering off |
| `D0A4` | the reason recording is prohibited. `0x4000` — `D1F0` mode not enabled; in photo mode bit 13 is added |
| `D0A0` | video size, 0…12: 0 = 4K30, 2 = 4K24, 7 = 1080p30 |
| `D1A6` | 1 in video mode, 0 in photo |
| `D1A2` | live view state |

Recording sequence: `D1F0 = 1` → `9201` → make sure `D0A4 == 0` → `920A` → frames `9203` → `920B` →
the "object added" events and `C108`. A `0xA004` failure almost always means `D0A4 ≠ 0`.

## 3. The Nikon service channel

The stock firmware has an undocumented channel: operations `0x94FD` (no data), `0x94FE` (data to the camera),
`0x94FF` (data from the camera); the first parameter is the subcommand.

- Operation table `0x11387fe0`, subcommand table `0x1138a154`, entries of `0x1C` bytes each: code, flag,
  precondition, the start, data and end handlers.
- Stock subcommands: `F001` enter service, `F002` exit, `F02D` block read, `F02E` write, `F030` commit.
- An unknown subcommand is cleanly rejected by the camera (`0x2006` or `0x201D`) [CAM].
- Free operation codes: `0x9FF0–0x9FFF`.

**Do not touch `F001`, `F02E`, `F030`**: this is the service mode and writing to non-volatile memory.

## 4. Our S70R debugger

Firmware `emulator/output/usb-debug-s70r/EG1630UC.BIN`. Changes: three words of the operation table and
920 bytes of code in the tail. Read-only.

| Subcommand | Operation | What it does |
|---|---|---|
| `FEE1` | `0x94FD` | reply: the build signature and the gateway value |
| `FEE2` | `0x94FD` | four 32-bit words at an address — for registers |
| `FEE0` | `0x94FF` | a RAM block up to 32 KB |

Rules:

- Gateway: video mode only (setting `0x158e == 1`), checked on every read.
- Registers are read only as words via `FEE2`: `FEE0` copies byte by byte.
- RAM window: `0x80000000..0xd1000000`. The ARM926 block (`0xC1…`) falls within it.
- Encoder registers `0x24070xxx` are not in the whitelist: the safety of reading them is unproven.
- The EG image is read-only for the processor.

Verified on the camera: reading in preview mode and during recording, a quick snapshot of 13 blocks ≈0.2 s,
a full one ≈4–5 s, no hangs.

In later builds (S105–S122) pipeline parameters were substituted over USB on the fly: encoder width and
height, filters. The values survive until power-off. The procedure of such an experiment is in
[`S122-SUMMARY-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/S122-SUMMARY-RU.md), item 6.

## 5. PC-side tools

Folder [`emulator/tools/z50_usb/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/tools/z50_usb):

| Script | Purpose |
|---|---|
| [`z50_ptp.py`](../../tools/usb/z50_ptp.py) | WPD transport |
| [`z50_probe.py`](../../tools/usb/z50_probe.py) | `info`, `events`, `liveview`, `movie start/stop`, the list of subcommands |
| [`z50_record_test.py`](../../tools/usb/z50_record_test.py) | recording a clip with frames and events |
| [`z50_debug.py`](../../tools/usb/z50_debug.py) | `identify`, `capture --profile quick|full|calibration` |
| `z50_record_capture.py` | one session: a snapshot before, during and after recording |
| `compare_record_capture.py` | a table of differing words |
| `z50_fetch_object.py` | download a clip |
| `z50_task_snapshot.py`, `s139_tasks.py` | the list of kernel tasks |
| `z50_mmio_scan.py` | a register overview |
| `s1NN_*.py` | measurements for specific builds |

## 6. Why the project needs USB

- Reference register values for the emulator, per mode.
- Debugging the pipeline without dozens of firmware builds: a register snapshot at the moment of a failure.
- Checking that the bytes of our build are really in the camera's memory.
- Reading ARM926 memory: the PSM L2CAP table `0xC13BB790..0xC13BB7AC`, the stack context `0xc1240f18`.

## 7. What USB does not give

- Connecting a device to the camera.
- Seeing what happens during clip playback.
- Working with the camera powered off.
- A halting debugger: this is memory reading, not breakpoints.

## 8. Remote control from a PC: the screen and the buttons (S152-RMT, 2026-11-16)

The build `apps/out/usbw/EG1630WL.BIN` (revision 2, sha `d5effd18…e51d35`, 31 427 694 bytes) on top of
the **exact** S148-USBW (`EG1630WI.BIN`). **Three words** of the operation table changed, 1420 bytes
added to the tail of the image (1252 of them compiled C). **Verified on the camera 2026-11-16 (§8.8)**:
the screen, the buttons, the dials and touches work. A QEMU boot (`photo_safety_probe.py`) passed before
flashing: the checkpoint is reached, no exceptions, exactly the 6 declared bytes changed
(`apps/out/usbw/EG1630WL.qemu-boot.json`).
Class [UNI] — Unicorn on real firmware code, [CAM] — camera.

Revision 1 (`EG1630WK.BIN`, sha `df839003…b3138`) is **unusable**: its handlers passed `r0` to the reply
send instead of the container `r1`, and the camera aborted the transaction (§8.7). The PC program reads
the operation table slot itself and refuses to work with WK and with S148.

Purpose: to see on the PC what the camera shows on the LCD (including the camera menus and the screens
of NKA applications), and to press any buttons without touching the camera by hand and without carrying
the card.

### 8.1 What is added to the service channel

| Subcommand | Operation | What it does |
|---|---|---|
| `FEE6` | `0x94FD` | LCD layer geometry: 4 words per number 0…3 |
| `FEE5` | `0x94FF` | one decimated slice of a screen layer, up to 32 KB per request |
| `FEE8` | `0x94FD` | press / release buttons: bits of the live key state + the stock notification |

`FEE0`/`FEE1`/`FEE2` (read), `FEE3` (write), `FEE4` (call), `FEE7` (signature) and the stock subcommand
`F02E` work as in S148: the dispatchers pass everything that is not theirs to the previous handlers
(verified [UNI], including the integrity of the transport's `r2`/`r3` — the S147 lesson).

The gate is the same as in S70R: `setting(0x158e) == 1` (video mode), checked in **every** slot.

### 8.2 The screen

The handler reads the LCD controller `0x20144000` itself and takes the addresses, the row stride and the
number of rows **only from the registers** that the controller is scanning right now; the request contains
no address at all — so a request cannot land anywhere but the real frame buffer.

| Layer # | What | Group | Registers |
|---|---|---|---|
| 0 | the interface layer, color (menus, NKA applications) | 4 bytes `[Y0,Y1,U,V]` per 2 pixels | `+0x2440`, `+0x2500`, `+0x2204`, `+0x2110` |
| 1 | its alpha (0 — the live view is visible) | 1 byte per pixel | `+0x24c0`, `+0x2540` |
| 2 | live view, luma | 1 byte | `+0x0210+4·bank`, `+0x0240`, `+0x0204`, `+0x0110` |
| 3 | live view, chroma | 2 bytes | `+0x0220+4·bank`, `+0x0250`; half as many rows with NV12 |

The `FEE5` request: `param2 = layer number | column step << 8 | row step << 16`, `param3` — the first
row, `param4` — the number of rows. The step is only 1, 2, 4 or 8 (there is no division in the firmware,
only shifts). The slice is assembled in the transport's receive buffer (it is free while data is being
sent out) and is sent by the same call as an `FEE0` read. Reply: byte, groups per row, rows, bytes per
group.

The size per request is limited to 32 KB, like `FEE0` (in S76 a long data phase once hung the PTP stack
on the camera). Therefore the full 720×480 layer:

| Layer | Bytes | Requests at step 1 |
|---|---|---|
| interface, color | 691 200 | 22 |
| interface, alpha | 345 600 | 11 |
| live view, luma | 345 600 | 11 |

Step 4 on both axes gives 180×120 groups = 43 200 bytes — two requests per frame, enough for continuous
viewing. **The speed on the camera was not measured.**

Verified [UNI]: the bytes of every slice match the content of the frame buffer model at steps 1, 2 and 4;
the two halves of a step-4 slice assemble into a whole decimated layer; a disabled layer, a foreign
number, step 3, a row outside the layer and a slice larger than 32 KB are rejected (`0x201D`), with the
gate closed — `0xA001`, and in both cases no data is sent.

### 8.3 The buttons

The key press path in the firmware (static analysis [STATIC], confirmed by camera data
[`firewere/docs/KEYMAP-Z50-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/KEYMAP-Z50-RU.md) [CAM]):

```
button → external MCU → family-2 frame → codec 0x10245fd7
       → parsed state 0xc25565e8 (read by the NKA applications)
       → message {type, &state} → family-2 handler 0x101acc7b
       → 0x101acb5a: copy into the service storage 0xc1f94b84 + a notification to the interface task
```

`FEE8` enters this chain **after the codec**: it takes the **current** state `0xc25565e8` as is, sets
(press) or clears (release) only the requested bits and hands the stock family-2 handler its own codec
message `0xc18db06c = {0, 0xc25565e8}` (its contents were read on the camera [CAM] and is checked by the
handler before every call). The build occupies no memory of its own in RAM.

`param2`, `param3`, `param4` — masks of state words 0, 1, 2;
`param5 = op | main_dial << 8 | front_dial << 16`, op 1 — press (OR of the masks, signed dial increments
into words 4 and 5), 2 — release (clear the masks, zero the dials). Reply: state words 0, 1, 2 and the
message address.

Why not a frame built "from scratch", as in revision 1: on the camera at rest `word8 = 3`,
`word9 = 0x10000` [CAM], while a frame of only buttons gives `2` and `0` after the codec — that is, it
would overwrite the non-button fields that the MCU reports (what exactly is in them was not determined).

The table below is the word and mask of each button. The stand verifies its relation to the raw MCU frame
(**the offset in the codec argument = the offset in the raw frame − 8**) against the real codec.

| Button | Offset | Word | Bit | Class |
|---|---|---|---|---|
| ▲ ▼ ◀ ▶ | `0x24` `0x25` `0x23` `0x22` | 0 | `0x20` `0x10` `0x40` `0x80` | [CAM] |
| OK | `0x4a` | 1 | `0x1` | [CAM] |
| MENU | `0x43` | 1 | `0x8000` | [CAM] |
| Fn1 | `0x3b` | 0 | `0x4000` | [STATIC] |
| Fn2 | `0x3c` | 2 | `0x4000` | [STATIC] |
| i | `0x48` | 1 | `0x400` | [STATIC] |
| AE-L | `0x1c` | 0 | `0x2000` | [STATIC] |
| ISO | `0x16` | 1 | `0x20000000` | [STATIC] |
| ± | `0x15` | 0 | `0x400` | [STATIC] |
| delete | `0x45` | 1 | `0x4000` | [STATIC] |
| REC | `0x09` | 1 | `0x2000` | [STATIC] |
| shutter release: half, full | `0x07`, `0x08` | 0 | `0x80000000`, `0x40000000` | [STATIC] |
| main dial (rear), sub dial (front) | `0x0b`, `0x0c` | 4, 5 | a signed value per event | [CAM] |

Verified [UNI]: on the camera rest state, an OK press sets exactly the bit `word1 0x1`, the real
family-2 handler copies 0x30 bytes into the service storage and notifies the interface task, release
restores the whole rest state (words 8/9 untouched); the MENU + ▲ chord; the dials — signed values in
words 4 and 5, release zeroes them; the real codec places each of the 16 buttons of the table exactly
into its word and mask; a wrong operation and a foreign codec message are rejected (`0x201D`) without
changes, with the gate closed — `0xA001`.

Verified [CAM] (by hand via S148, §8.7): this path from the PTP task opens and closes the menu.

Play does not get into the key frame [CAM]. The touch screen is a separate path; it can be controlled
(§8.8).

### 8.4 The PC program

`apps/usb/z50_remote.py` (transport — the same `z50_ptp.py`):

```
python -B z50_remote.py info                       signature, layer geometry, requests per layer
python -B z50_remote.py screenshot out.png         the whole screen: the interface over the live view
python -B z50_remote.py screenshot out.png --layer osd --step 4
python -B z50_remote.py watch --step 4             a window: refreshes and takes keyboard input
python -B z50_remote.py watch --step 4 --out-dir frames    the same without tkinter, frames as PNG
python -B z50_remote.py key menu                   press and release MENU
python -B z50_remote.py key up ok --hold 120       a chord
python -B z50_remote.py dial main 3                three clicks of the main dial to the right
python -B z50_remote.py raw 1=8000                 arbitrary bits of state words 0..2 (WORD=MASK)
python -B z50_remote.py plane 0 osd.bin            a raw layer into a file
python -B z50_remote.py tap 28 148                 touch the screen at the point x=28 y=148 (720×480)
python -B z50_remote.py touches --last 10          the latest touches: place and gesture
python -B z50_remote.py touches --follow           print the touches as they are made
```

In the window: the arrows, Enter — OK, `m` — MENU, `i`, `f`/`g` — Fn1/Fn2, `a` — AE-L, `s` — ISO,
`e` — exposure compensation, `h` — half-press, PgUp/PgDn — the main dial, Home/End — the sub dial,
**a mouse click on the picture — a screen touch at that point**.
`delete`, `shutter` and `rec` require `--yes`: they shoot, write or delete.

Before any command the program reads the `0x94FD` slot of the operation table via `FEE2`
(`0x11387ff0`): `0x11E18BC5` — WL, we proceed; `0x11E18BC9` — WK, a refusal asking to flash WL;
`0x11E18609` — S148. On the camera with WK on 2026-11-16 the refusal worked as intended [CAM].

The stand `apps/test_remote_console.py` [EMU] **25/25** (touches 17–23, `shell` 24–25): a fake camera
reproduces the handler semantics and starts from the camera rest state; verified: assembling the full
layer from 22 requests, the PNG matching the layer model pixel for pixel, press and release preserving
the rest state, a chord of four buttons in one request, `--yes`, the dial sign, `raw`, refusal for WK
and S148 without a single S152 request, and clear messages with the gate closed and the layer disabled.

### 8.5 How to build and verify

```
python -B apps/fwpatch/build_rmt152.py
python -B apps/test_remote.py            # 20/20, Unicorn, real firmware code
python -B apps/test_remote_console.py    # 25/25, fake camera
python -B apps/fwpatch/build_rmt153.py   # S153-TCH on top of WL -> out/usbw/EG1630WM.BIN
python -B apps/test_touch.py             # 9/9, Unicorn: FEE9, the publisher, the journal, the subscriber chain
```

The builder refuses to work if the source image is not the exact S148-USBW, if the three words of the
operation table are not the expected ones, if the `0x94FE` slots of S148 have shifted, if the compiled
block contains `.data`/`.bss` or unresolved symbols (a call to libgcc or `memset`), if the CRC-16 is
non-zero, or if at least one byte in the body of the image changed beyond those three words.

### 8.6 Risks

- **A mistake in the firmware patch can leave the camera unable to power on.** Rollback — flash S148
  (`EG1630WI.BIN`) or the factory C2.60 package; the update path itself is unchanged.
- The handlers run in the PTP task, not in the ExMCU task. For the screen this is read-only. Calling the
  family-2 handler from the PTP task was verified on the camera (§8.7), but only for MENU and only via
  S148 `FEE4`, not via the WL's own `FEE8`.
- The key state `0xc25565e8` is shared with the real MCU: the next real frame (a live button, a dial)
  will rewrite it entirely, and our "press" will be released prematurely. No harm in the other direction.
- The screen slice is assembled in the transport's receive buffer. It is free while data is being sent
  out, but this is a conclusion from the code, not camera experience.
- A synthetic press does on the camera the same as a real one: `delete` deletes, `shutter` shoots. In the
  PC program such buttons are gated behind `--yes`.
- Nothing is written to non-volatile memory, to the card or to registers; everything is reset by
  powering off.
- A touch from the PC does the same as a finger: in the menus it selects items. If the touch lands on
  "Yes" in "Reset…" or "Format…", it will really happen.
- Why the stand missed the WK bug: the reply-send stub did not look at the first argument. Now check
  #19 requires that every reply and every data send receive the container `r1`.

### 8.7 Camera check 2026-11-16 (the camera had WK on it)

Everything below is [CAM], a Z50 camera C2.60 with WK, video mode, USB MTP/PTP. I did not change the
firmware and did not write to the card.

1. **WK identified from the operation table** (`FEE2`): slot `0x11387ff0 = 0x11E18BC9`, the `0x94FF`
   slots `0x11E18C11`/`0x11E18C41` — exactly the WK layout.
2. **`FEE6` on WK is cut off by the camera**: WPD returned `HRESULT 0x800703E3` (the operation was
   aborted). The camera kept responding (`FEE7`, `FEE2` right after). The cause was found by analysis:
   the camera-verified `FEE0`/`FEE7` (S70R/S148) pass the container `r1` to `0x1041998b` and
   `0x104198fd`, WK passes `r0`. Fixed in WL, the stand gained a check.
3. **Screen registers** (`FEE2`, controller `0x20144000`): the interface layer enabled, format
   `0x00030006`, 720×480, color `ECCA7000` stride 1440, alpha `ED1CFC00` stride 720; the live view
   enabled, format `0x00300004`, **720×404**, bank 0, Y `F1C5AC00`, UV `F1D88000`, stride 768. The frame
   buffers lie outside the `FEE0`/`FEE2` read window (`0x201D`), so the screen content cannot be read
   without `FEE5`.
4. **Key state at rest**: `0xc25565e8` = `200 0 0 0 0 0 0 0 3 10000 0 0`, the service storage
   `0xc1f94b84` — the same; the codec message `0xc18db06c` = `{0, 0xc25565e8, 10245F71, 10245F87}`.
5. **MENU from the PTP task by means of S148**: `FEE3` wrote rest | `word1 0x8000` into `0xc25565e8`,
   `FEE4` called `0x101acc7b(0xc18db06c)` (status `0x2001`, 0.02 s); the storage got the bit; after the
   release (rest + a second call) — it cleared. The interface layer addresses changed
   (`ECCA7000` → `ECEE7000`): the interface was redrawn. A second MENU returned `ECCA7000`. The camera
   kept responding the whole time, gate 1. That the menu really opened and closed is visible only from
   the change of buffers — I did not look at the camera screen.
6. **The PC program on WK** refused to work: "the camera runs S152-RMT revision 1 (EG1630WK) - it
   answers through the wrong transport object; flash EG1630WL", not a single S152 request was sent.

Not verified on the camera: WL itself; frame buffer reading (`FEE5`) and its speed; buttons other than
MENU; the dials; working in the NKA applications. (Everything except the NKA applications was verified
later — §8.8.)

### 8.8 Camera check with WL, 2026-11-16

Everything — [CAM]. A Z50 camera C2.60 with `EG1630WL.BIN`, video mode, USB MTP/PTP. Snapshots —
`apps/out/remote-camera/`.

**The build.** Slot `0x11387ff0 = 0x11E18BC5`: WL; `z50_remote.py` recognized it.

**The screen.** `info`: interface layer 720×480, format `0x30006`, color stride 1440, alpha stride 720;
live view 720×404, format `0x300004`, bank 0. The full interface layer (22 requests) — 3.4 s, step 2 —
0.8 s, step 4 — 0.1–0.5 s; plus ~4 s for the WPD connection at every program start. The snapshots match
the screen: the shooting screen (M, 1/30, F1.8, ISO 640, 2160p25), the setup menu, the custom settings
menu. Overlaying on the live view works (the live view is luma only, no color).

**The buttons.** MENU, ▲ ▼ ◀ ▶, OK, half-press — each does the same as the real one: MENU opened the
menu, the arrows moved through items and tabs, OK entered an item, half-press returned the shooting
screen. The `FEE8` reply each time is exactly the button bit over the rest state; after the release —
rest.

**The dials — the table corrected.** Word 4 is the **main** (rear) dial: in M the shutter speed
1/30 → 1/40 → 1/30. Word 5 is the **sub** (front) dial: aperture F1.8 → F2 → F1.8 (at F1.8 a "+1" gave
nothing — it cannot get wider). Before the check the names were swapped; corrected in `z50_remote.py`,
the stands and §8.3.

**Careful with OK.** ▼ from the end of the "Setup Menu" list moves the cursor to "Format memory card".
A synthetic OK does the same as a real one — press it only where it is known what will open.

**The touch screen — the path found and verified.**

```
touch controller → TPIS service task (object 0xc1f94e88, an event flag, timers CYC1/2, ALM1..3)
    → gesture recognition (thresholds from 0x10646130: panel 720×480, 400/800/1200 ms …)
    → a 0x3C-byte event into 0xc1f94f04 ("current"), copies at +0x3c/+0x78, a ring of 100 events 0xc1f95130
    → 0x10214634: under the lock 0xc1f950a4 it hands out to the subscribers 0xc1f94e88+0x70/+0x74/+0x78
    → the only subscriber 0x10058d97 → 0x100910d4: its own lock 0xc1f96e88, it hands it to the interface
```

The event (fields verified on ~100 real touches):

| Offset | What |
|---|---|
| `+0x04` | the touch number (grows) |
| `+0x08` | 1 — the finger is on the screen, 0 — released |
| `+0x09` | the gesture: 1 tap, 2 slide, 3 flick, 4 repeat, 5 slide with hold, 6/7 one/two touches, 8 pinch, 9 cancel, 10 error (the names — table `0x106461b8`) |
| `+0x0a` | the direction: 1 right, 2 right-down, 3 down, 4 left-down, 5 left, 6 left-up, 7 up, 8 right-up; for a pinch 9/10 — pinching in/spreading |
| `+0x0b` | 1 while the finger is on the screen |
| `+0x10` | the strength/area of the touch (0 on release) |
| `+0x12`, `+0x14` | x, y of the point, 0..719 × 0..479 (they match the pixels of the interface layer) |
| `+0x1a`, `+0x1c` | the second point (two touches, a pinch) |
| `+0x24` | the time, ms |
| `+0x28`, `+0x2a` | the point where the finger touched |
| `+0x34`, `+0x36` | the previous point (during a slide) |

A short tap = two events: "tap, pressed" and "tap, released". The ring state: `0xc18171a0 + 5` — the
number of records, `+6` — the start.

**A touch from the PC.** `tap X Y` writes such an event into `0xc1f94f04` (`FEE3`) and calls the
subscriber `0x10058d97(event)` (`FEE4`) — first "pressed", after `--hold` ms "released". No new firmware
is needed: `FEE3`/`FEE4` exist both in S148 and in WL. Verified: in the menu, touching the "video" tab
icon (28,148) opened "The Movie Shooting Menu", the "playback" icon (28,28) — "The Playback Menu".
`touches` shows the real touches (from the ring) — for example, a slide to the left
(563,337)→(68,400) arrived as a "tap" → three "slides" → a "flick to the left".

The limitations of touches from the PC: the event goes **past** the TPIS service — it does not get into
its ring or its gesture recognition, so `touches` does not show it; we do not take the lock
`0xc1f950a4`, but the subscriber takes its own (`0xc1f96e88`). Slides and pinches from the PC are not
fed yet — only a tap. Touching the shooting screen in video mode (touch focus) was not tried.

### 8.9 Improvements after the check (2026-11-16)

**The overlay and the live view color (PC only).** Previously the live view row was taken by the row
number of the interface layer, and the 404 live view rows ended up pressed to the top of the 480-tall
screen. Now:
- the live view is placed in its place by the layer position register
  **`LCD +0x0600 = y << 16 | x`** — on the camera `0x00260000`: 38 rows from the top, 0 from the left
  [CAM] (found on 2026-11-16 by sweeping the registers; it was not in the `hw_map_ext.h` map). The
  program reads it via `FEE2`; if it did not read — the center;
- the live view is colored: the NV12 chroma plane (one U,V pair per 2×2 pixels) is read at half step,
  each luma sample has its own chroma;
- all the layers are read with a single step, the output pixel takes the alpha and the live view in its
  true column, so `--layer both` works at step 8 too;
- `--layer live` gives a colored live view in its own size (720×404 / step).
**[EMU]**: the stand compares the picture against a reference computed per every pixel, on a fake camera
with the real geometry (720×404 NV12). [CAM]: a color snapshot of the shooting screen with the live view
in its place (`apps/out/remote-camera/c1-both-step1.png`), the live view separately
(`c2-live-step2.png`).

**One connection — many commands.** `shell` reads the commands one per line (stdin or
`--script file`), `sleep SECONDS`, `#` — a comment, `quit`. The WPD connection (~4 s) — once. An error
in a script stops it, `--keep-going` — keep going; `--timing` — the time of every command. Paths with
spaces — in quotes. [EMU] 24–25 (one connection for six commands).
[CAM] speed: a separate `key` run — 4.4 s, the same button in `shell` — 0.10–0.13 s; a menu snapshot at
step 4 — 0.3–1.6 s, a color snapshot with the live view at step 4 — 0.8 s, `info` — 0.25 s. A full
`both` snapshot at step 1 — 18.7 s: reading four planes and the per-pixel addition in Python.

**Gestures from the PC.** The program assembles the events in the same form in which the service wrote
them on the camera:
- `swipe X1 Y1 X2 Y2 [--ms 300] [--steps 4] [--flick]`: a "tap" → N "slides" (the direction, the start
  point, the previous point, the distance covered, the step number) → the release as a "slide" or, with
  `--flick`, as a "flick";
- `pinch X Y FROM TO`: a "tap" → N two-finger "pinch" events (the second point, the distance between the
  fingers, the direction 10 — spreading, 9 — pinching in) → the release;
- `tap X Y --hold 1500`: while the "finger" is held, every 500 ms — a "touch repeat" (type 4).
[EMU] 21–23. [CAM] on WM: a bottom-to-top slide over the menu list scrolled it by a page; a flick down
returned it to the top; the pinch got through and was written to the journal — in the menu its first tap
simply selected the row under the finger. A long touch was not tried on the camera (assembled from the
service code, the `ALM` timers).

**S153-TCH — the touch through the service itself (the new build `EG1630WM.BIN`).** On top of the exact
WL, **one** word changed (the start slot of `0x94FD`), 452 bytes added to the tail. The new subcommand
`FEE9` takes the event that the PC put via `FEE3` into the service's "current event" `0xc1f94f04`,
checks the service (the `TPIS` label, the 720×480 panel in its settings) and the event itself (pressed
0/1, gesture 1–10, direction 0–10, the points inside the panel), sets the number from the service
counter `0xc1f95018` and makes **the same two calls as the service**: `0x10214634(0, event)` — to all
the subscribers under the service lock `0xc1f950a4`, and `0x1021472a(event)` — into the journal. After
"released" the counter is +1, like the service. A touch from the PC is now visible in `touches`. The
service's gesture recognizer still does not participate: its input is the driver's offset accumulator
(`0xc1f968a0`); faking that is separate research.

The PC program sees by itself what is installed: on WM the touches go via `FEE9`, on WL — as before via
`FEE4` straight to the subscriber.

Verified before the camera:
- [UNI] `apps/test_touch.py` **9/9**: the real publisher `0x10214634`, the journal `0x1021472a` and the
  subscriber chain `0x10058d97 → 0x1005d99e → 0x10099f09 → 0x100910d4 → 0x1015c87e → 0x10208d16`
  execute (the run-time pointers — read from the camera): the event reaches the interface call
  unchanged; the service lock is taken and released once; the 100-record journal overflows correctly;
  the WL `FEE4` path reaches the same call; all the refusals — without publication and without a journal
  record; `FEE6/FEE7/FEE8` go to the WL dispatcher with intact `r2/r3`; the reply — through the
  container `r1`.
- [QEMU] a QEMU boot (`photo_safety_probe.py`): the checkpoint is reached, no exceptions, exactly the
  2 declared bytes changed (`apps/out/usbw/EG1630WM.qemu-boot.json`).
- [CAM] 2026-11-16 WM on the camera: slot `0x11387ff0 = 0x11E18E01`; `tap 28 148` via `FEE9` opened
  "The Movie Shooting Menu", both events ("pressed", "released") are in the service journal
  (`touches`), the touch number comes from the service counter (after a reboot #1). The slide, the
  flick, the pinch — above.

**The NKA applications.** The loader API has no touches, and LUTLAB does not use them: a touch while an
application is open goes to the suspended camera interface. The application reads the buttons from
`0xc25565e8` (`z50_keys`) — which is where `FEE8` writes too. [CAM] 2026-11-16: an application launched
from the PC — menu → "Frame size/frame rate" → OK → up through the beginning of the list to the loader
row below "1920×1080 24p ×5" → OK. The row caption "Apps: SNAKE.NKA" on this camera is **not drawn**
(the row is empty but works). On the card there turned out to be VDLAB (Video Lab Z50): the ▼ arrows
moved its cursor (MODES → LADDER → RUN → … → EXIT), OK on EXIT closed the application, the camera
returned to the menu, the video mode unchanged. Observation: after the exit the camera menu cursor stood
one row lower than before the launch — one press, it seems, reached the suspended camera menu too.
