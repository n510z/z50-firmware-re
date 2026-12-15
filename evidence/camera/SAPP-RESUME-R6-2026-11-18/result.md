# SAPP resume-r6 on the camera — 2026-11-18

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R6-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R6-2026-11-18/RESULT-RU.md), 2026-11-18.

SAPP.BIN a19026e5…, DIAGSTG.BIN c44f9f66… (mv10/apps/out/sapp/resume-r6).
LED: stayed lit continuously for more than 5 minutes (there are no progress groups in r6).
BOOTLOG.BIN (sha256 c028b3c2…): mark 8; there is no mark 9.

Conclusion: work inside 0xa838, or the writing of mark 9 after it. 0xa838 — 34 polls of 0xbea8 at 0x2625A00 repetitions each, without cache, from ROM; with half of DDR not brought up this is many minutes. Next build resume-r7: instruction cache up to 0xa838 and phase indication by the second core.
