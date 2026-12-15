# resume-r13 on the camera, 18.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R13-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R13-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r13` (SAPP.BIN be987232…, DIAGSTG.BIN 5e0f0ebc…).

**The camera has booted onto WN with the S155 hooks active.** Visible over USB, V2.60, the log is being written.

## Confirmed

**The cause of the WN brick is `ldrex/strex` in non-cacheable memory.** Section 0xD03 was changed 0x14422 → 0x14426 (inner write-back), and the very same WN log code works: 125 entries in the ring, no problematic hooks. The QEMU and Unicorn models do not show this.

## Boot log of the real camera

Files:
- `s155-bootlog.json`, `s155-bootlog.txt` — 125 entries; the limit of 48 per hook dropped 988 calls, almost all of them `ui_42060000`.
- Calls by hooks: power_transition 4, power_sm 5, appctl_request 6, appctl_message 42, appctl_continue 1, mcu_family1_receive 7, power_st18 1, power_st14 1, display_layer1 1, open_menu 2, ui_42060000 1036, appctl_slot54 6, ui_42061007 1.
- Power transitions: 255→0 (2), 0→1 (41, event 1), 1→2 (47, event 8, arg 1), 2→4 (53, event 1). Then `display_layer1` (63) and the interface.

## Comparison with QEMU (`emulator/reports/bootlog-qemu-s155.json`)

File `compare-camera-vs-qemu.txt`. The first 10 entries match, including MCU 0x0A/0x0B/0x0E with the same bytes.

**The power state message in `power_st14` differs** (entry 6, object +0xE4):

| | word +0 | word +4 | word +0xC | word +0x14 |
|---|---|---|---|---|
| camera | 0 | **0x00000008** | 1 | 2 |
| QEMU | 0 | **0x00000200** | 1 | 2 |

`st_14` (0x1006B9C4) checks in word +4 the bits 0x18 and 0x180. On the camera it is 0x8, and the power goes 0→1→2→4, then the display and the interface. In QEMU it is 0x200: one transition 255→0, then everything stands still (in QEMU after a forced step there are 3 transitions, but `display_layer1` and `ui_*` are never called).

Besides, on the camera the MCU 0x10 messages arrive later (entries 118–125), while QEMU immediately re-sends 0x0B/0x10.

## Captured emulator input data (`emu-inputs/`, `apps/usb/z50_emu_inputs.py`)

- APPCTL `0xC181B090`: **+0x134 = 0xC181B96C** (the shooting state), **+0x138 = 0x204** (in QEMU 0xFF00).
- The power object `0xC181BB64` +0xE4 = `00000000 08000000 00000000 01000000 00000000 02000000 00000000 00000000 00000100`.
- The shooting object `0xC181B96C` +0xE4 = `… 01000000 …` (word +0x14 = 1).
- Also captured: the key codec frame `0xC25565E8`, the key storage, the touch service and its counter, the LCD registers `0x20144000` (+0x110, +0x600, +0x2110, +0x2204), the ring header.

## Next for the emulator

Feed into QEMU the power status id 3 with word +4 = 0x8 (`Z50_EXMCU_SYSTEM_PUSH`, currently 0x200) and verify the transitions 0→1→2→4 and the start of the display service against this log.
