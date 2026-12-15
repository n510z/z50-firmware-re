# resume-r12 on the camera, 2026-11-18

[Русская версия](result.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R12-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R12-2026-11-18/RESULT-RU.md), 2026-11-18.

Kit: `mv10/apps/out/sapp/resume-r12` (SAPP.BIN a711d103…, DIAGSTG.BIN ec40364b…).

**The camera powered on.** The display and the menu worked. Over USB the camera is visible as Z 50 (PID 0x0444); DeviceInfo responds: V2.60, 73 operations. The FEE channels work in video mode.

The update to `EG1630WM.BIN` via the menu — **"update failure" twice**.

Checked over USB (z50_remote.read_ram, FEE2):
- the flash memory did not change: the regions 0x11E18E30 (+0x200) and 0x10700000, 0x11000000 (+0x400) match WN; the first one does not match WM. Above 7 MiB the flash memory is mapped directly;
- the S155 log at 0xD0388000 is empty: there is no magic word, the hooks in the copy have been removed (`s155-ring.json`).

Cause of the failure (according to the WN code):
- 0x101AA8D4(va, pa, len) rebuilds the sections of the working page table;
- 0x101AAA88 maps 0x10000000 → 0xCC400000 (memory), 0x101AAAC0 — 0x10000000 → 0x10000000 (flash, "map-back"), 0x101AAA4A(0/0x10000) — the switch between them;
- in the copy, map-back was reworked (r1 = the copy in memory), so that the re-reading 0x101AA960 → 0x101AAAA4 would not bring back the WN hooks. Therefore the update program could not reach the flash memory.

The firmware's working table: 0x100200AC → 0x10020270 copies 16 KB from VA 0x10030000 to 0xC29A4000 and enables it (0x1002D6C0), before starting the OS (0x10035708). In our setup VA 0x10030000 points to the copy, which means table edits in the copy get into the working table.

Next build resume-r13: WN almost unchanged (hooks, re-reading and map-back are standard), section 0xD03 cacheable (0x14426), so that the log's `ldrex/strex` go through.
