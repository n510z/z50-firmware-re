# resume-r8 on the camera, 18.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R8-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R8-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r8` (SAPP.BIN 785380d9…, DIAGSTG.BIN 8b83bb92…).

User's observation: the LED was lit the whole time, nothing happened.

`BOOTLOG.BIN`: mark 0x55, checksum correct, word 14 = 0 (no timeouts).

Conclusion:
- 0x854 before 0xa838 and log writing with the temporary `[0x28000000]=7` work.
- Parts 1–6 of 0xa838 return: 0xa7f0(0x2002E000), 0xa7f0(0x2004E000), 0xa778 for 0x20028800, 0x20029800, 0x2002A800 and 0x2002B800.
- Part 7, 0xa778(0x2002C800), does not return. It accesses registers 0x2002C800, 0x2002CC00 and 0x2002C000. Probably this block is not clocked on the service path, and the access hangs the bus. Strictly speaking, it could also be a failure of writing mark 0x56; r9 distinguishes these cases.

The next build resume-r9: parts 7 and 12 (0x…C800 of both controllers) are skipped; if a log write fails — a stop with code 1 on the LED.
