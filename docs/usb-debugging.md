# Live USB debugging: the PTP channel, FEE subcommands, live RAM/MMIO reads

[Русская версия](usb-debugging.ru.md) · practical guide (our builds WI…XM, your own command) — [../../z50-sd-mods/USB-DEBUG.md](https://github.com/n510z/z50-sd-mods/blob/main/USB-DEBUG.md)

How the Z50 is debugged over a cable without pulling the SD card and without a reflash
per question. The primary write-up is duplicated at
[docs/references/PTP-DEBUGGER.md](references/PTP-DEBUGGER.md).

## 1. The stock service channel (found 2026-11-02)

The **stock** Z50 firmware (like Z6/Z7/Z30) has an undocumented PTP service channel:

- operations `0x94FD` (no data), `0x94FE` (data to camera), `0x94FF` (data from camera);
- the group operation table: `0x11387fe0` (3 records of 0x1c), registered at startup
  (`0x102f8904`, group selector `0x102f8a18`, case 2);
- the service subcommand table: `0x1138a154` — **146 records** of 0x1c bytes each:
  `+0x00` code (u16), `+0x04` flag, `+0x08` 0, `+0x0c` precondition (often `0x10328582`),
  `+0x10` begin handler, `+0x14` data handler, `+0x18` end handler (shared);
- known NikonUnlock subcommands: `0xF001` service enter, `0xF002` exit, `0xF006` region,
  `0xF02D` item8 read, `0xF02E` write, `0xF030` commit (+ groups
  0xF02x/0xF04x/0xF05x/0xF06x/0xF07x/0xF09x, 0xF11x–0xF2Bx).
- WARNING: `0xF001`/`0xF02E` change NVRAM on Z6/Z7 — custom subcommands use their own
  codes, never these.
- Free PTP opcode space for custom commands: `0x9FF0–0x9FFF`; free subcommands are found
  outside the occupied list within `0x94Fx`.

The dispatcher was resolved from the Ghidra export: record lookup is a linear scan of
`0x1138a154` (`0x10328538`); a `0x94FF` read runs begin→data with the memcpy wrapper
`0x104198fc` (hence FEE0 reads are RAM-only); writes copy from an rx buffer via
`blx 0x1017306c` (max `0x7fff4`). Camera probe: an unknown subcommand `FD01` is cleanly
rejected (`0x2006`/`0x201D`) — a custom command can be added without endangering the
stock ones.

## 2. The PC side: WPD transport (no custom driver)

`tools/usb/z50_ptp.py` — a **Windows WPD** transport on top of the stock MTP driver
(camera USB set to "MTP/PTP"). Exact GUIDs from `WpdMtpExtensions.h` (category
`{4D545058-1A2E-4106-A357-771E0819FC56}`); three phases (no data / read / write). Our own
implementation written from two MIT references: Ekrynox/Nikon-Ekrynox-SDK (C++) and
summershrimp/NikonUnlock (Python, validated on a Z6 C3.80).

Rules of life:

- the camera must be **powered on**; an off-but-connected camera offers a reduced list of
  11 operations and LiveView fails with `0x200F` (Access Denied);
- close NX Studio / Webcam Utility — they hold the camera;
- `vid_04b0` = Nikon; several cameras → `--device`.
- USB recording needs `ApplicationMode D1F0=1`; on failure read
  `MovRecProhibitCondition D0A4` first (bit 14 = "not in ApplicationMode"). D1F0 resets on
  power-off and cannot be reset to 0 over USB.

The working recording sequence (`z50_record_test.py --app-mode`):
`D1F0=1 → StartLV 0x9201 → D0A4==0 → StartMovieRecord 0x920A → frames 0x9203 → End 0x920B
→ events 0x4002 ObjectAdded + 0xC108 Complete`. The MOV header can be read over the cable
with `GetPartialObject 0x101B` (verified: avc1 3840x2160, pasp 56:65 → open-gate 4K24
active).

## 3. Debug builds: FEE0–FEE7

Custom subcommands are added to the `0x1138a154` table (the table is relocated into the
appended block + one pointer word patched). The build lineage and identity magics:

| Magic | Build | Capabilities |
|---|---|---|
| `S69D` | S69 | FEE1 probe (no gate), FEE2 words, FEE0 bulk RAM read |
| `S70R` | S70R line | FEE0/FEE1/FEE2 on stock sessions S70+ |
| `UWS2` | S146-USBW and later (S148/S149…) | + FEE3 RAM write, FEE4 function call (Thumb: bit 0), FEE7 identity; S146/S147 broke the +0xC rx-buffer slot — use S148+ |

The protocol (`tools/usb/z50_debug.py`):

- `0xFEE1` (0x94FD, no data) → `[0x2001, magic, gate]` — identity/probe;
- `0xFEE2` (0x94FD) → 4 words (16 bytes) at address param2; 4-byte alignment; **address
  whitelists**: RAM `0x10020000–0x12000000`, `0x80000000–0xC0000000`, `0xC0000000–0xD1000000`,
  plus word windows of MMIO `0x20060000–0x20070000`, `0x20380000–0x20400000` (+ an opt-in
  list of pipeline blocks in S86+);
- `0xFEE0` (0x94FF, data phase) → up to 0x8000 bytes, RAM only (memcpy-based); on one
  build the FEE0 data phase hung the PTP stack — workaround: read via FEE2 words
  (`ram_via_words`);
- `0xFEE3` → one word into the 64-byte filter-override RAM area (movie mode only);
- `0xFEE4` → call a function by address (Thumb: bit 0) — USBW builds only;
- gates: property `D1A6` distinguishes photo/video (its value, not the response code);
  the debug gate is `0x158e` (`0x2100` on S70R); in playback the FEE channel works when
  `0x158e==1` [CAM];
- every access is journaled (audit: utc, opcode, params, data sha256).

Ready-made capture profiles in `z50_debug.py`: `QUICK` (resizer/ISP statuses), `FULL`,
`IMP_DEEP` (deep IMP blocks 0x20380000/0x203C0000), `PLAYBACK` (capture during playback
pause with the gate open).

## 4. Where the tools live (the tool map)

| Tool | Home | Documentation |
|---|---|---|
| [`z50_ptp.py`](../tools/usb/z50_ptp.py), [`z50_debug.py`](../tools/usb/z50_debug.py), [`z50_probe.py`](../tools/usb/z50_probe.py), [`z50_record_test.py`](../tools/usb/z50_record_test.py), [`z50_firmware_identity.py`](../tools/usb/z50_firmware_identity.py), [INSTRUCTION.md](../tools/usb/INSTRUCTION.md) | workspace [`git/src/tools/z50_usb/`](../tools/usb/) (copies in [`tools/usb/`](../tools/usb/) here) | this repo |
| [`z50_console.py`](../mv10-workspace/apps/usb/z50_console.py), [`z50_remote.py`](../mv10-workspace/apps/usb/z50_remote.py), [`z50_bootlog.py`](../mv10-workspace/apps/usb/z50_bootlog.py) | workspace `git/src/apps/usb/` | **z50-apps-menu** (the full console reference incl. the VDLAB `b*` bridge) |
| `pgdump` (MMIO page dumps via the `z50_stages.pgdump=1` flag; example: clock-block pages 0x04280000 in `r89-fault-…txt`) | workspace [`линукс/`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/linux-r1-r102) (not scanned automatically) | **z50-linux** |
| `hwprobe` (the NKA hardware-probe app; VFP/NEON/clock) | workspace [`mv10/apps/hwprobe/`](../mv10-workspace/apps/hwprobe/) | **z50-cpu-perf** |
| the FEE0–FEE7 diagnostic builds (`build_usbwrite.py` etc.) | workspace `git/src/apps/fwpatch/`, [`emulator/tools/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/tools) | this repo (pipeline — [module-pipeline.md](module-pipeline.md)) |

## 5. Live-session photos

`images/usb-live/`: photos of the camera during live sessions (S149 live, C2/C2B live,
ring-40 buffer). They confirm the camera was alive and in the right mode during remote
register captures. Every frame below was captured **by the camera itself** (stock
DSC_nnnn numbering) while FEE reads were running over the cable: sensor, autofocus and
file writing work at the same time as remote RAM/MMIO reads.

![Live USB session: frame DSC_0225 captured by the camera itself — a dark room in orange light; proof the camera stays alive and keeps writing files while FEE reads run over the cable.](../images/usb-live/live-DSC0225.jpg)

![The same live USB session, second frame: DSC_0228 — the same dark test stand in orange light; the camera keeps writing files during the remote reads.](../images/usb-live/live-DSC0228.jpg)

![Session on an S149 build (USBW line): frame DSC_0240 — glasses on a table in near-darkness; shooting continues while the registers are read over the cable](../images/usb-live/s149-live-DSC0240.jpg)

![Ring-buffer-40 session: frame DSC_0239 — the "glasses on a table" test subject in normal light; the glasses are out of focus in the foreground, focus is on the far plane.](../images/usb-live/ring40-DSC0239.jpg)

![C2/C2B session: frame DSC_0241 — the same "glasses on a table" test subject in normal light; autofocus and file writing work during the live reads](../images/usb-live/c2-live-DSC0241.jpg)

![C2B session: frame DSC_0258 — the same subject in normal light; focus on the bed frame, the desk in the foreground.](../images/usb-live/c2b-live-DSC0258.jpg)

![C2B session: frame DSC_0261 — the same subject; a tripod with a mounted camera is visible by the wardrobe on the right, shooting and remote reads run in parallel.](../images/usb-live/c2b-live-DSC0261.jpg)

## 6. Safety

- Reads respect whitelists; MMIO is read as aligned words only (memcpy walks bytes).
- Writes/calls only in video mode and only in USBW builds; the photo path is untouched.
- NVRAM is never written; the `0xF001` service enter is never used.
- Every new action: QEMU + Unicorn first, then one camera, a short session.

## Related documents

[module-pipeline.md](module-pipeline.md) ·
[evidence-tables.md](evidence-tables.md) ·
[ZF-STAGE10-LIVE-USB.md](references/ZF-STAGE10-LIVE-USB.md) ·
[ZF-STAGE11-RECORDING-HARDWARE.md](references/ZF-STAGE11-RECORDING-HARDWARE.md) ·
[how-it-was-found.md — in z50-ghidra](../z50-ghidra/docs/how-it-was-found.md)
