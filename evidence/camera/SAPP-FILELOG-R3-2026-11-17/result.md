# SAPP filelog-r3 on the camera — 2026-11-17

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-FILELOG-R3-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-FILELOG-R3-2026-11-17/RESULT-RU.md), 2026-11-17.

Z50 camera (bricked after WN), started with Playback + Menu + OK while inserting the battery.
Files on the card: SAPP.BIN sha256 66f89d0d…eb48, DIAGSTG.BIN 2a821591…ae48 (kit `mv10/apps/out/sapp/filelog-r3`).

LED: groups 1–5, then an even slow blink (~1 Hz) — the "finish" state.
`BOOTLOG.BIN` (sha256 3c77c837…fd30): mark **6**, the checksum of the entry is correct.

| Field | Value | Conclusion |
|---|---|---|
| SCTLR | 0x00C50878 | MMU, D-cache, I-cache disabled (as described in doc 17 §4); the Z bit (11) remained set |
| TTBR0 | 0x00014041 | the bootloader's page table at 0x14000 (this is not VBAR) |
| CPSR | 0x60000153 | SVC, IRQs enabled (after 0x588), A and F masked |
| ACTLR | 0x00006040 | SMP + L1-prefetch, as in HWPROBE-4 |
| 0x20024100 / +0x200 | 3 / 0 | PLL block 1 |
| 0x20044100 / +0x200 | 3 / 0 | PLL block 2 |

Proven on the camera:
- after the bootloader's deinitialization its card driver works again if the start of 0x588, 0x600(0x1D,0x714), 0x6cc, GPIO 0xA9, 0x82c is repeated;
- our own PIO write of a single sector via SDHCI 0x2A100000 (CMD24) and PIO read (CMD17) work; the file's sector was found through the FS callback and confirmed by reading;
- the original WN bytes in all hook and patch windows matched the expected ones;
- the copy of 7 MiB of NOR 0x10000000 → DDR 0xCC400000 done by the CPU matched byte for byte;
- the recovery RAM patches were applied (the firmware was intentionally not started in this build).
