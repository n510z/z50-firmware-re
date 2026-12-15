# SAPP resume-r6 на камере — 18.11.2026

[English version](result.md)

> Архивный документ. Первоисточник: [`Z:\proshivka\mv10\evidence\camera\SAPP-RESUME-R6-2026-11-18\RESULT-RU.md`](../../../mv10-workspace/evidence/camera/SAPP-RESUME-R6-2026-11-18/RESULT-RU.md), 2026-11-18.

SAPP.BIN a19026e5…, DIAGSTG.BIN c44f9f66… (mv10/apps/out/sapp/resume-r6).
Диод: горел постоянно более 5 минут (прогресс-групп в r6 нет).
BOOTLOG.BIN (sha256 c028b3c2…): отметка 8; отметки 9 нет.

Вывод: работа внутри 0xa838 или запись отметки 9 после неё. 0xa838 — 34 опроса 0xbea8 по 0x2625A00 повторов без кэша из ПЗУ; при не поднятой половине DDR это много минут. Следующая сборка resume-r7: кэш команд до 0xa838 и индикация фазы вторым ядром.
