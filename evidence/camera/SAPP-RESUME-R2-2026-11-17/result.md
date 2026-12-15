# SAPP resume-r2 on the camera — 2026-11-17

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R2-2026-11-17\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R2-2026-11-17/RESULT-RU.md), 2026-11-17.

SAPP.BIN 7df0ff78…, DIAGSTG.BIN 2297fa3c… (mv10/apps/out/sapp/resume-r2).
LED (by verbal report): groups 1–6, then lit.
BOOTLOG.BIN (sha256 e174cabe…): mark 7; mark 8 was not written.

Conclusion: the write of mark 8 after TLBIALL/0x854/0x6ec/0x5bc did not go through (most likely 0x854 = [0x28000000] 0 disables the card controller), and after that the log went silent. 0xa838 cannot hang (0xbea8 is bounded by a counter). The common stop point of r1/r2 is 0x10020394 after 0xa838; without 0xa838 (SAPPSTEP) it returned. Next build: resume-r3.
