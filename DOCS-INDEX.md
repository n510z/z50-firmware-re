# z50-firmware-re · document catalogue (2026-12-16)

[Русская версия](DOCS-INDEX.ru.md)

Documents of the mv10 workspace ([mv10-workspace](mv10-workspace)). Building firmware — [../z50-sd-mods/FIRMWARE-BUILD.md](https://github.com/n510z/z50-sd-mods/blob/main/FIRMWARE-BUILD.md).

Documents: **55**. Titles are quoted as written in the files; the documents themselves are in Russian.

## Sections

- [Development](#dev) (6)
- [EXPEED 6 hardware](#hw) (10)
- [Open Gate and PDAF](#og) (4)
- [LUT and Log](#lut) (4)
- [USB](#usb) (11)
- [Linux, SAPP, LCD](#linux) (10)
- [Emulator](#emu) (4)
- [Recovery and signing](#rec) (2)
- [Bluetooth, gamepad, summaries](#misc) (4)

<a id="dev"></a>
## Development

developer reference, NKA apps, firmware edits, RE toolbox, external findings

| Document | Title |
|---|---|
| [DEV-GUIDE-RU.md](mv10-workspace/DEV-GUIDE-RU.md) | Z50 (C2.60): справочник разработчика — входная точка |
| [GUIDE-NEW-FINDINGS-RU.md](mv10-workspace/GUIDE-NEW-FINDINGS-RU.md) | Z50: что нового дали внешние репозитории и что из этого применимо к нашей прошивке |
| [06-EXTERNAL-SOURCES-RU.md](mv10-workspace/docs/06-EXTERNAL-SOURCES-RU.md) | 06. Внешние исходники и документация: что они нам дают |
| [07-APPS-AND-FIRMWARE-DEV-RU.md](mv10-workspace/docs/07-APPS-AND-FIRMWARE-DEV-RU.md) | 07. Разработка: приложения NKA, правки прошивки, проверка |
| [14-REVIEW-DEVGUIDE-GITHUB-RU.md](mv10-workspace/docs/14-REVIEW-DEVGUIDE-GITHUB-RU.md) | 14. Разбор DEV-GUIDE и GitHub-скана: что из этого полезно нам |
| [37-RE-TOOLBOX-RU.md](mv10-workspace/docs/37-RE-TOOLBOX-RU.md) | 37. Тулбокс реверса: приёмы, инструменты, лайфхаки — справочник для воркеров |

<a id="hw"></a>
## EXPEED 6 hardware

limits, ARM926, memory pools, EX-MCU, encoder, patents, similar SoCs

| Document | Title |
|---|---|
| [REPORT-EXPEED6-HARDWARE-RU.md](mv10-workspace/REPORT-EXPEED6-HARDWARE-RU.md) | EXPEED 6 (Nikon Z50): что это за чип на самом деле и что он может |
| [01-HARDWARE-LIMITS-RU.md](mv10-workspace/docs/01-HARDWARE-LIMITS-RU.md) | 01. Железо Z50 и его настоящие ограничения |
| [05-ARM926-RU.md](mv10-workspace/docs/05-ARM926-RU.md) | 05. Второй процессор ARM926: устройство, ограничения, управление |
| [09-ENCODER-RU.md](mv10-workspace/docs/09-ENCODER-RU.md) | 09. Кодер H.264: живой сеанс и путь к своему кадру |
| [12-MEMORY-POOLS-RU.md](mv10-workspace/docs/12-MEMORY-POOLS-RU.md) | 12. Пулы памяти Z50: откуда берётся предел 2240 строк и как его снять (2026-11-15) |
| [18-EXMCU-POWER-RU.md](mv10-workspace/docs/18-EXMCU-POWER-RU.md) | 18. EX MCU ex1630 (контроллер питания Z50): полный реверс и эмуляция |
| [30-PATENTS-EXPEED-DOSSIER-RU.md](mv10-workspace/docs/30-PATENTS-EXPEED-DOSSIER-RU.md) | 30. Патентное досье: EXPEED/ISP/сенсоры/система Nikon Z50 и платформы Milbeaut |
| [31-AF-NEURAL-RESEARCH-RU.md](mv10-workspace/docs/31-AF-NEURAL-RESEARCH-RU.md) | 31. Автофокус Nikon Z30/Z50/Z6: как работает, где нейросеть, перенос Z30→Z50 |
| [47-SOCIONEXT-ECOSYSTEM-DOCS-OPENGATE-EMU-RU.md](mv10-workspace/docs/47-SOCIONEXT-ECOSYSTEM-DOCS-OPENGATE-EMU-RU.md) | 47. Экосистема Socionext / Milbeaut: история → GitHub → документы → инструменты; open gate и «эмулятор-рекордер» (2026-11-24) |
| [49-SIMILAR-SOC-OPEN-DOCS-ANALOGS-RU.md](mv10-workspace/docs/49-SIMILAR-SOC-OPEN-DOCS-ANALOGS-RU.md) | 49. Родственные и похожие процессоры: открытые описания блоков и что они дают Z50 (2026-11-24) |

<a id="og"></a>
## Open Gate and PDAF

limits, tall frame without garbage rows, PDAF dossier

| Document | Title |
|---|---|
| [02-OPEN-GATE-RU.md](mv10-workspace/docs/02-OPEN-GATE-RU.md) | 02. Open gate: что работает и какой предел настоящий |
| [25-OPEN-GATE-TALL-CLEAN-RU.md](mv10-workspace/docs/25-OPEN-GATE-TALL-CLEAN-RU.md) | 25. Высокий Open Gate без мусорных строк: геометрия, остановка ресайзера, полоса PDAF |
| [29-PDAF-ROW-LIMIT-DOSSIER-RU.md](mv10-workspace/docs/29-PDAF-ROW-LIMIT-DOSSIER-RU.md) | 29. Досье: где задан предел исправления PDAF-строк ISP (сводка для другого ИИ) |
| [34-OPEN-GATE-PDAF-AUDIT-RU.md](mv10-workspace/docs/34-OPEN-GATE-PDAF-AUDIT-RU.md) | Open Gate: проверка причин артефактов и реализация управляемых проб |

<a id="lut"></a>
## LUT and Log

LUT in firmware, LUTLAB, plug-ins, 10-bit

| Document | Title |
|---|---|
| [03-LUT-RU.md](mv10-workspace/docs/03-LUT-RU.md) | 03. LUT: как прикрутить к нашей прошивке |
| [11-LUT-LOG-PLUGINS-RU.md](mv10-workspace/docs/11-LUT-LOG-PLUGINS-RU.md) | 11. LUT в видео, Log, 10 бит / 4:2:2 и архитектура автозагрузки модулей |
| [14-LUT-APP-RU.md](mv10-workspace/docs/14-LUT-APP-RU.md) | 14. Приложение и LUT: ADD LUTS-фикс, сплит «экран норм / файл в логе», верификация лога, порядок применения |
| [14-LUTLAB-FIX-PREVIEW-EMULATOR-RU.md](mv10-workspace/docs/14-LUTLAB-FIX-PREVIEW-EMULATOR-RU.md) | 14. LUTLAB «ADD LUTS» — почему три режима одинаковые; превью LUT; безлимитный LUT-режим; аудит эмулятора |

<a id="usb"></a>
## USB

USB capabilities, VDLAB, "code 43" under Linux (rounds r25…r44)

| Document | Title |
|---|---|
| [04-USB-RU.md](mv10-workspace/docs/04-USB-RU.md) | 04. USB: что можно, чего нельзя, как отлаживать |
| [10-VDLAB-RU.md](mv10-workspace/docs/10-VDLAB-RU.md) | 10. VDLAB 2 — приложение-лаборатория, USB-мост и полный USB-отладчик (запись RAM, удалённый вызов) |
| [36-USB-R43-ROUND2-RU.md](mv10-workspace/docs/36-USB-R43-ROUND2-RU.md) | 36. USB «код 43» — раунд 2: почему r25 не сработал, розетт-камень M10V и план r27/r28 |
| [38-USB-R27-RESULT-R28-RU.md](mv10-workspace/docs/38-USB-R27-RESULT-R28-RU.md) | 38. USB Linux: фактический результат r27 и диагностический r28 |
| [39-USB-R28-R29-RU.md](mv10-workspace/docs/39-USB-R28-R29-RU.md) | USB: r28 не помог, r29 исправляет порядок reset/init |
| [41-USB-HANDOFF-RU.md](mv10-workspace/docs/41-USB-HANDOFF-RU.md) | 41. USB в Linux на Z50 (SAPP): полная передача задачи другому ИИ |
| [42-USB-AI-SUMMARY-RU.md](mv10-workspace/docs/42-USB-AI-SUMMARY-RU.md) | Z50 Linux USB «Код 43» — сводка для ИИ (состояние на 2026-11-23, после r43) |
| [42-USB-R39-RESULT-R40-RU.md](mv10-workspace/docs/42-USB-R39-RESULT-R40-RU.md) | USB Z50: результат r39, комплект r40 и USBCLK 4 |
| [43-USB-R40-RESULT-RU.md](mv10-workspace/docs/43-USB-R40-RESULT-RU.md) | Аппаратный результат r40: USB по-прежнему не работает |
| [44-USB-CODE43-RESEARCH-FINISH-RU.md](mv10-workspace/docs/44-USB-CODE43-RESEARCH-FINISH-RU.md) | 44. USB «код 43» — финиш раунда 3: как другие реверсят, что мы применили, и полный план r44 |
| [45-USB-R44-USBTRACE4-RU.md](mv10-workspace/docs/45-USB-R44-USBTRACE4-RU.md) | 45. USB «Код 43», раунд 4: сверка дока 44 по коду, USBTRACE4 и r44 |

<a id="linux"></a>
## Linux, SAPP, LCD

card boot, SAPP audit, LCD under Linux, ideas

| Document | Title |
|---|---|
| [08-HWPROBE-AND-LINUX-RU.md](mv10-workspace/docs/08-HWPROBE-AND-LINUX-RU.md) | 08. Зонд железа HWPROBE и вопрос о Linux |
| [13-OC-LINUX-AUTOLOADER-RU.md](mv10-workspace/docs/13-OC-LINUX-AUTOLOADER-RU.md) | 13. Разгон, Linux вместо T-Kernel, SD-автолоадер и 4:2:2/10 бит/HEVC — теория по документации |
| [16-LINUX-RU.md](mv10-workspace/docs/16-LINUX-RU.md) | 16. Linux на Nikon Z50 через NKA-лоадер — детальный план |
| [17-SAPP-BOOTLOADER-RU.md](mv10-workspace/docs/17-SAPP-BOOTLOADER-RU.md) | 17. SAPP — служебная загрузка с карты в DSC BootLoader (Z50) |
| [20-SAPP-AUDIT-RU.md](mv10-workspace/docs/20-SAPP-AUDIT-RU.md) | Аудит SAPP 17.11.2026 |
| [22-LINUX-SAPP-FINDINGS-2026-11-20-RU.md](mv10-workspace/docs/22-LINUX-SAPP-FINDINGS-2026-11-20-RU.md) | 22. Linux/SAPP/T-Kernel: что нашлось снаружи и внутри (сводка 20.11.2026) |
| [23-LINUX-Z50-IDEAS-RU.md](mv10-workspace/docs/23-LINUX-Z50-IDEAS-RU.md) | 23. Идеи: Linux на Nikon Z50, задействующий всё железо камеры |
| [35-Z50-LINUX-USB-LCD-FIX-DOSSIER-RU.md](mv10-workspace/docs/35-Z50-LINUX-USB-LCD-FIX-DOSSIER-RU.md) | 35. Linux на Z50 через SAPP: почему USB «код 43», LCD, VFP/NEON, кнопки — досье и ТЗ по фиксам |
| [46-LCD-LINUX-HANDOFF-RU.md](mv10-workspace/docs/46-LCD-LINUX-HANDOFF-RU.md) | 46. ЖК-экран Nikon Z50 под Linux — сводка для следующего ИИ (2026-11-24) |
| [48-LCD-LINUX-ROOT-CAUSE-AND-TESTS-RU.md](mv10-workspace/docs/48-LCD-LINUX-ROOT-CAUSE-AND-TESTS-RU.md) | 48. ЖК Nikon Z50 под Linux — что доказано, что опровергнуто, где настоящая дыра и что запускать (2026-11-24) |

<a id="emu"></a>
## Emulator

audit, power-on chain, GitHub neighbours, EX-MCU co-simulation

| Document | Title |
|---|---|
| [15-EMULATOR-RU.md](mv10-workspace/docs/15-EMULATOR-RU.md) | 15. Эмулятор Z50: аудит «что не доделано» и план «видео на экране + кнопки для ИИ» |
| [21-EMULATOR-BOOT-CHAIN-RU.md](mv10-workspace/docs/21-EMULATOR-BOOT-CHAIN-RU.md) | 21. Эмулятор Z50: цепочка включения до меню — что сделано, что нет, что снято (18.11.2026) |
| [24-GITHUB-EMULATOR-OPENGATE-S161-RU.md](mv10-workspace/docs/24-GITHUB-EMULATOR-OPENGATE-S161-RU.md) | 24. Что дали соседи с GitHub: эмулятор дошёл до экрана, полоса Open Gate убирается из роликов (S161, 20.11.2026) |
| [33-EXMCU-COSIM-I-SVODKA-29-30-32-RU.md](mv10-workspace/docs/33-EXMCU-COSIM-I-SVODKA-29-30-32-RU.md) | 33. EX MCU (STM32F407) в эмуляторе и что берём из досье 29/30/32 |

<a id="rec"></a>
## Recovery and signing

brick diagnosis, recovery ladder, container signing

| Document | Title |
|---|---|
| [19-BRICK-RECOVERY-RU.md](mv10-workspace/docs/19-BRICK-RECOVERY-RU.md) | 19. Кирпич Z50: диагноз и лестница восстановления |
| [32-SAPP-FW-SIGNING-SERVICE-RU.md](mv10-workspace/docs/32-SAPP-FW-SIGNING-SERVICE-RU.md) | 32. Прошивка/восстановление Z50: подпись контейнера ПОБЕЖДЕНА, скрытые пути бута, кнопки, EX MCU |

<a id="misc"></a>
## Bluetooth, gamepad, summaries

ARM926 BT bench, 8BitDo, summary of Nov 20

| Document | Title |
|---|---|
| [ARM926-BT-LAB-RU.md](mv10-workspace/ARM926-BT-LAB-RU.md) | Стенд ARM926: исполнение блока Bluetooth/REALOS и журнал стека |
| [GAMEPAD-8BITDO-PRO2-RU.md](mv10-workspace/GAMEPAD-8BITDO-PRO2-RU.md) | Геймпад 8BitDo Pro 2 для эмулятора Денди на Z50: что есть и план |
| [28-ITOG-20-11-I-VOPROSY-RU.md](mv10-workspace/docs/28-ITOG-20-11-I-VOPROSY-RU.md) | 28. Итог 20.11.2026 и что нужно найти (для поиска через другой ИИ) |
| [40-SONY-ZVE10-USB-REPOS-RU.md](mv10-workspace/docs/40-SONY-ZVE10-USB-REPOS-RU.md) | 40. Sony ZV-E10 как ключ к USB Z50, обзор репозиториев ZV-E10 и что из них взять |
