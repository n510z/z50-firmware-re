# resume-r10 on the camera, 18.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R10-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R10-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r10` (SAPP.BIN 368d0bb0…, DIAGSTG.BIN ed7cad07…).

`BOOTLOG.BIN`: mark **0x40**, checksum correct.

Completed in full for the first time:
- the transfer into boot SRAM 0x04008000;
- the tail of 0xa838;
- the WN prologue;
- all four parts of 0x10020394 (B–E);
- the DDR check.

After mark 0x40 there are no more log entries: further along the program come the card power, the copy, the comparison, the patches, turning the LED off and the jump. There was no screen.

The DDR check gave the same result as in r5: good 0xA0000000–0xDFFFFFFF (mask 0x00FFFF00), bad 0x80000000–0x9FFFFFFF and 0xE0000000+. Judging by the snapshot, the DDR PLL never locked (`[0x20024300]`=0): 0x10023cc4 exited by timeout, having flagged error 0x4000, but continued working.

Conclusion:
- The bootloader DDR setup is the same for the from-card path and for a normal boot (0xb27c calls 0xa908, 0xab44 etc. unconditionally). The window 0xA0–0xDF is the initial state.
- The 2 GiB is opened by the firmware itself: right after 0x10020394, in 0x1002bdc4–0x1002be40, it writes the address windows (0x20016020…0x2001603C, 0x20016D50…0x20016D5C, then 0x20016000=1 and 0x20016D40=1): two windows of 1 GiB each, at 0x80000000 and 0xC0000000. The bootloader does not touch these registers.
- In a normal power-on these writes are executed from NOR. In our case the firmware by that moment is already running from the copy in DDR 0xCC400000, and changing the windows modifies the memory right under the running code. Probably this is why r4/r10 had no screen.

The next build resume-r11: the windows are written before the DDR check and the copying (mark 0x13), and the firmware copy from 0x1002bdc0 jumps over to 0x1002be44.
