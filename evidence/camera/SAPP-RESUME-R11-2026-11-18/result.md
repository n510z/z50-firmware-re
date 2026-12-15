# resume-r11 on the camera, 18.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R11-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R11-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r11` (SAPP.BIN ea45a113…, DIAGSTG.BIN 850c9aec…).

User's observation: the LED was lit the whole time, 3 minutes without change.

`BOOTLOG.BIN`: mark **0x40**, checksum correct.

DDR check: **all 32 points are working** (mask 0xFFFFFFFF), 0x80000000–0xFFFFFFFF. The firmware's address-window writes (0x20016020…, 0x20016D50…) open the full 2 GiB — the r10 guess is confirmed.

Conclusion:
- After mark 0x40 the LED did not go out. The next step is switching off the card power through 0x15bc/0x15f4. The function 0x15bc looks up the pin in the bootloader table at address 0x7F00000C, and this memory no longer works after the tail of 0xa838 (see r9). So r11 hung here.
- r10 probably stopped at the same place: most likely there was no jump there either.
- After the tail of 0xa838, neither the bootloader's data nor its functions can be used. Including 0x12a5c: the second core waits in a loop that executes from the bootloader ROM.

Pin 0xA9 (ROM table 0x19274) — bit 9 of register 0x04282028, a write with bit 25 masked; the LED is arranged the same way (0x89 → 0x04282020).

The next build resume-r12:
- the card power is switched off by a direct write of 0x02000000 to 0x04282028;
- right after the transfer into SRAM, the second core is moved from the bootloader wait loop into its own `core1_wait` loop in SRAM;
- the jump without 0x12a5c: core1_go = TRAMP|1, sev.
