# resume-r9 on the camera, 18.11.2026

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R9-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R9-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r9` (SAPP.BIN 40800144…, DIAGSTG.BIN 644bd0dc…).

User's observation: the LED was lit the whole time.

`BOOTLOG.BIN`: mark 0x5A, checksum correct, no timeouts (word 14 = 0).

Conclusion:
- After skipping parts 7 and 12, all 10 executed parts of 0xa838 return.
- Next come the four tail writes of 0xa838 (`[0x20021004]=0`, `[0x20041004]=0`, `[0x20020000]=1`, `[0x20040000]=1`), then mark 9. There is no mark 9, and the LED does not blink code 1. So it was not the log writing that stopped (its failure would have stopped the operation with blinking), but the execution of the code itself.
- The SAPP code sits in 0x7F1xxxxx. Probably this memory stops working after the tail writes. The bootloader in the standard path moves the stack into the boot SRAM in advance (0x154: sp = 0x04008E00) and after 0xa838 executes only ROM and NOR.

The next build resume-r10: everything after the parts of 0xa838 is moved into the boot SRAM 0x04008000 and verified (on mismatch — mark 0x1F). The tail writes go one at a time with marks 0x5C–0x5E. The transition into the firmware is through a trampoline in DDR 0xCCB00000.
