# resume-r7 on the camera, 2026-11-18

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R7-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R7-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r7` (SAPP.BIN 181e22c3…, DIAGSTG.BIN 143cf517…).

User observation: the LED, apparently, was off the whole time; we waited about 15 minutes, nothing happened.

`BOOTLOG.BIN`: mark 8, checksum correct (SCTLR 0x00C50878, ACTLR 0x6040, PLL 3/0, 3/0). There is no mark 9, same as in r6.

Conclusion:
- The second core started: the LED went out, and before the jump nobody but the second core's monitor can turn it off. The first thing the monitor does in phase 1 is turn the LED off. After that there were no blinks: the second core did not advance any further. Its delay loop only counts a register, so most likely the instruction fetch stalled — the common bus hung. Hence, on this path 0xa838 does not slowly exit by timeouts but hangs the bus.
- In the standard path of the bootloader (0xa1ec), 0xa17c executes before 0xa838, inside which is 0x854: `[0x28000000]=0` (the bootloader at startup writes 7 there via 0x82c). r6/r7 postponed 0x854 until after the DDR configuration in order to preserve the log. r1 did 0x854, but the stop was not recorded at the time.

Next build resume-r8: the standard order — 0x854 before 0xa838. For each log entry `[0x28000000]` is temporarily returned to 7. 0xa838 is split into 12 ROM parts (0xa7f0 ×2, 0xa778 ×10) with a mark after each. The second core again waits in the bootloader; 0x12a5c releases it at the jump.
