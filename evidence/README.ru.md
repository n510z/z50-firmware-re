# evidence — текстовые таблицы-доказательства

[English version](README.md)

Небольшие текстовые таблицы, полученные нашими скриптами при разборе расшифрованных
образов прошивки Z50 (и соседних камер для сравнения). Каждая строка таблицы — адрес,
имя, номер или счётчик, извлечённый из байтов образа либо зафиксированный при
выполнении кода в эмуляторе; сами образы прошивки в репозиторий не входят никогда,
поэтому имена payload'ов в шапках таблиц относятся к рабочей среде. Скрипты, которыми
получены таблицы, — в [`tools/evidence-tools/`](../tools/evidence-tools/README.ru.md);
человеческий разбор «что из этого следует» — в
[`docs/evidence-tables.ru.md`](../docs/evidence-tables.ru.md).

## Состав

| Файл | Размер, байт | Что содержит | Как получен | Метка |
|---|---:|---|---|---|
| [`irq-name-table-z50-z6-z30.txt`](irq-name-table-z50-z6-z30.txt) | 6 742 | Таблицы имён прерываний GIC из трёх образов: Z50 (`eg1630_026000.bi.payload`, смещение 0x532296), Z6 (`eg1620_038000.bi.payload`, 0x521816), Z30 (`z30-eg-stock.bin`, 0x592b16); номера 0–218, имена вида `IPCU_0`, `H264`, `GEVG_GP` | поиск таблицы имён в расшифрованном payload (см. шапку файла) | [STATIC] |
| [`irq-name-table-z8-expeed7.txt`](irq-name-table-z8-expeed7.txt) | 2 950 | Таблица имён прерываний Z8 C3.12 (EXPEED 7, payload eg2070, у смещения 0x14e70c0): `W521C`, `PRORES`, `PERSUIT_*`, `XM6_*` — поколение SoC другое | тот же метод (шапка файла) | [STATIC] |
| [`cp15-register-reads.txt`](cp15-register-reads.txt) | 680 | Счётчики инструкций `MRC p15` (ARM и Thumb) в payload Z50 и Z6 по регистрам: MPIDR, SCTLR, ACTLR, CPACR, TTBR0, CNTFRQ, CCSIDR, CLIDR, CBAR, PMCR | статический скан кодовых слов (шапка файла) | [STATIC] |
| [`z50-cp15-boot-disasm.txt`](z50-cp15-boot-disasm.txt) | 2 681 | Дизассемблировка участков вокруг чтений CBAR (0x10020324/0x10020334), CNTFRQ (0x10020124) и ACTLR (0x1002bcdc) | capstone по диапазонам ([`tools/evidence-tools/dump_ranges.py`](../tools/evidence-tools/dump_ranges.py)) | [STATIC] |
| [`z50-boot-sequence.txt`](z50-boot-sequence.txt) | 14 791 | Разбор старта EG: вход 0x10020000 → 0x1002bc88, настройка SCTLR/ACTLR/VBAR/стеков по MPIDR, ожидание WFE непервичным ядром, перенос блоков данных | capstone по диапазонам (`dump_ranges.py`) | [STATIC] |
| [`arm926-ipcu-command-map.txt`](arm926-ipcu-command-map.txt) | 10 206 | 115 команд диспетчера IPCU ядра ARM926 (0xc1018db8): по каждой — группа/код, 8 слов сообщения и ответ (`CAM_*_ACCEPT`) либо запись об отсутствии ответа/падении | выполнение обработчиков в Unicorn (записи «no post … UC_ERR_EXCEPTION» — журнал выполнения) | [UNI] |
| [`arm926-ipcu-handlers.txt`](arm926-ipcu-handlers.txt) | 8 511 | Дизассемблировка всех 115 обработчиков из таблицы 0xc123fdb4 (шапка файла) | capstone по таблице обработчиков | [STATIC] |
| [`z50-arm926-cam-codes.txt`](z50-arm926-cam-codes.txt) | 4 262 | Расшифровка кодов `CAM_*` (0x1000–0x510c: BT-менеджмент, SPP, FTP, BLE/GATT, события) по именующей функции 0xc1091508, шапка: «executed» | выполнение именующей функции в Unicorn | [UNI] |
| [`z50-arm926-bt-adr-xrefs.txt`](z50-arm926-bt-adr-xrefs.txt) | 1 748 | PC-относительные ссылки на строки BT-стека ARM926 (`SPP_Open`, `Pairing OK`, `CAM_LE_SCAN_REPORT` …) с адресами строк и ссылающихся команд | статический поиск ADR-ссылок в blob'е (шапка файла) | [STATIC] |
| [`z50-arm926-bt-string-xrefs.txt`](z50-arm926-bt-string-xrefs.txt) | 1 206 | Те же строки с литерал-пулами; плюс строка чипа `BCM4345C0_003.001.025.0187.0364` и пометка, что `A926_COM_RX/TX` в blob'е отсутствуют (они в образе EG по 0x10552396) | статический поиск литералов (шапка файла) | [STATIC] |
| [`z50-eg-arm926-ch2-callers.txt`](z50-eg-arm926-ch2-callers.txt) | 4 255 | Обёртка 0x1030cc1c (канал 2 IPCU) и все её вызовы из кода EG с константой-индексом команды в r0 (114 команд) | capstone + разбор констант перед `bl` | [STATIC] |
| [`z50-eg-bt-wrappers-ch6.txt`](z50-eg-bt-wrappers-ch6.txt) | 1 260 | Обёртки EG, вызывающие отправку IPCU 0x1030b402 по каналу 6 (Bluetooth CAM API): 22 вызова с кодами команд 0x00–0x15 | разбор вызовов 0x1030b402 (шапка файла) | [STATIC] |
| [`z50-eg-bt-wrapper-callers.txt`](z50-eg-bt-wrapper-callers.txt) | 3 796 | Для каждой команды канала 2 — обёртка EG и её вызывающий адрес (атлас 114 команд), второй слой вокруг Inquiry/GetRemoteName | разбор вызовов обёрток | [STATIC] |
| [`z50-eg-bt-event-handlers.txt`](z50-eg-bt-event-handlers.txt) | 3 525 | Регистрации обработчиков событий BT в EG (регистратор 0x102fa2ca): коды 0x4000–0x510c (`CAM_SPP_CONNECT`, `CAM_PAIRING_COMPLETE` …) и коды 0x900x/0xa00x | разбор вызовов регистратора (шапка файла) | [STATIC] |
| [`z50-egl-entry-table.txt`](z50-egl-entry-table.txt) | 2 360 | Таблица «имя → функция» EGL (41 вход, образ 0x11d0e300–0x11d0e488, копия .data 0xc1800cec), включая расширения `DMP`/`DMPX` | чтение таблицы из образа (шапка файла) | [STATIC] |
| [`z50-openvg-egl-entry-table.txt`](z50-openvg-egl-entry-table.txt) | 4 626 | Таблица «имя → функция» OpenVG/VGU (111 входов, образ 0x11d0e720–0x11d0ea98, копия .data 0xc180110c), включая `vgImageSubDataYUVsemiplanarDMP` и др. | чтение таблицы из образа (шапка файла) | [STATIC] |
| [`m10v-sdk-vs-z50-common-identifiers.txt`](m10v-sdk-vs-z50-common-identifiers.txt) | 20 349 | Идентификаторы, общие для образа Z50 и публичного SDK Socionext m10v: строка вида «имя, счётчик, файл SDK» (295 строк, от `Abstract` до `xFFFFFFFF`) | сопоставление строк образа с деревом `target\cpu_tkernel\` SDK; файл не несёт собственной шапки | [STATIC] + [SDK] |

## evidence/camera/ — журналы сессий на камере

Журналы живых сессий на камере Z50 (серия исследований от 13–18 ноября 2026
года): 16 текстовых логов в корне папки, 8 журналов LUTLAB в `lutlab/` и `lutlab2/`
и 14 папок сессий SAPP с заметкой о результате в двух языках
(`result.ru.md` / `result.md`). Сборки, которыми получены эти журналы, собирают
[`tools/fwpatch/`](../tools/fwpatch/README.ru.md) и
[`tools/research-scripts/`](../tools/research-scripts/README.ru.md); метод
живой USB-работы — [`docs/usb-debugging.ru.md`](../docs/usb-debugging.ru.md).

| Группа | Файлы | Что доказывает | Метка |
|---|---|---|---|
| HWPROBE | `HWPROBE-1/3/4-2026-11-14.TXT` | живые чтения регистров CPU по USB: CPSR, MIDR `410FC075`, CTR, TLBTR | [CAM] |
| btscan | `btscan-v2…v7-2026-11-13.txt` | поэтапный подъём Bluetooth-стека ARM926 на камере: флаги, регистрация обработчиков, вызов `BluetoothService` | [CAM] |
| NES | `nes146…nes150-*-2026-11-13/14.txt` | HID-геймпад и логи NES-приложения сборок S146–S150: кадры, звук, ресинхронизации блоков | [CAM] |
| LUTLAB | [`lutlab/LUTLAB.TXT`](camera/lutlab/LUTLAB.TXT), `lutlab2/LUTLAB*.TXT` | LUT-хук на живой камере: резидентный блок, кривые T0/T1, замены; версии 2.4–2.6 — зависания | [CAM] |
| SAPP-RESUME | папки `SAPP-RESUME-R1…R13-2026-11-17/18/` (`result.ru.md` / `result.md`, в R13 также [`s155-bootlog.txt`](camera/SAPP-RESUME-R13-2026-11-18/s155-bootlog.txt) и [`compare-camera-vs-qemu.txt`](camera/SAPP-RESUME-R13-2026-11-18/compare-camera-vs-qemu.txt)) | серия из 13 запусков SAPP на камере, замощённой S155-LOG: где останавливался старт, отметки bootlog, в r13 — сравнение камеры с QEMU | [CAM] |
| SAPP-FILELOG | [`SAPP-FILELOG-R3-2026-11-17/result.ru.md`](camera/SAPP-FILELOG-R3-2026-11-17/result.ru.md) / `result.md` | карточный логгер filelog-r3: запуск Playback+Menu+OK при вставке АКБ, состояние «finish» | [CAM] |

Спасательная серия SAPP продолжена в соседнем репозитории
[z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.ru.md).

## evidence/zf/ — данные этапов исследования Zf

17 текстовых файлов — выходы 35 скриптов этапов из
[`tools/zf-research/`](../tools/zf-research/README.ru.md). Одноимённые копии
этих скриптов, ранее лежавшие здесь рядом с данными, удалены: папка хранит
только данные.

| Группа | Файлы | Что содержит | Метка |
|---|---|---|---|
| проба новой упаковки | [`zf-probe.txt`](zf/zf-probe.txt), [`new-scheme-probe.txt`](zf/new-scheme-probe.txt) | отрицательный результат пробы новой (EXPEED 7) упаковки Zf: полезная нагрузка не расшифрована | [STATIC] |
| stage2 | [`stage2-log.txt`](zf/stage2-log.txt), [`stage2-xrefs-log.txt`](zf/stage2-xrefs-log.txt) | журналы статической описи улик и xref-сканов доноров | [STATIC] |
| stage3 | [`z50-register-writer.disasm.txt`](zf/z50-register-writer.disasm.txt), [`z6-register-writer-2754bc.disasm.txt`](zf/z6-register-writer-2754bc.disasm.txt) | дизассемблировка записывателя регистров энкодера Z50 и совпадения с Z6 | [STATIC] |
| stage5 | [`stage5-z50-queue.disasm.txt`](zf/stage5-z50-queue.disasm.txt) | дизассемблировка участков очереди буферов Z50 | [STATIC] |
| stage7 | [`stage7-z50-dma.disasm.txt`](zf/stage7-z50-dma.disasm.txt) | дизассемблировка DMA-областей | [STATIC] |
| stage8 | [`stage8-cp15-candidates.txt`](zf/stage8-cp15-candidates.txt), [`stage8-encoder-reads.disasm.txt`](zf/stage8-encoder-reads.disasm.txt), [`stage8-ex-controller.disasm.txt`](zf/stage8-ex-controller.disasm.txt), [`stage8-startup-driver.disasm.txt`](zf/stage8-startup-driver.disasm.txt) | кандидаты чтений CP15, чтения MMIO энкодера, EX-контроллер, драйвер старта | [STATIC] |
| stage9 | [`stage9-channel-run.txt`](zf/stage9-channel-run.txt), [`stage9-channel.disasm.txt`](zf/stage9-channel.disasm.txt), [`stage9-format-callers.disasm.txt`](zf/stage9-format-callers.disasm.txt), [`stage9-navigation.c.txt`](zf/stage9-navigation.c.txt), [`stage9-table-dispatch.c.txt`](zf/stage9-table-dispatch.c.txt) | конвейерные каналы и их выделение, вызовы форматирования, навигация и диспетчер таблиц | [STATIC] |

Отчёты по этапам: [`ZF-DONORS-REPORT`](../docs/references/ZF-DONORS-REPORT.ru.md),
[`ZF-STAGE3-REGISTER-TRACE`](../docs/references/ZF-STAGE3-REGISTER-TRACE.ru.md),
[`ZF-STAGE6-CAPABILITIES-ISP-HDMI`](../docs/references/ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md),
[`ZF-STAGE8-CPU-ASICS-DRIVER`](../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md),
[`ZF-STAGE10-LIVE-USB`](../docs/references/ZF-STAGE10-LIVE-USB.ru.md),
[`ZF-STAGE11-RECORDING-HARDWARE`](../docs/references/ZF-STAGE11-RECORDING-HARDWARE.ru.md)
(каждый — в двух языках; полная карта —
[`docs/references/README.ru.md`](../docs/references/README.ru.md)).

## Метки

| Метка | Значение |
|---|---|
| **[CAM]** | подтверждено на физической камере (журналы [`evidence/camera/`](camera/)) |
| **[STATIC]** | из байтов образа / дизассемблировки, не исполнялось |
| **[UNI]** | код исполнялся в Unicorn (таблицы-журналы этого выполнения) |
| **[SDK]** | вторая сторона сопоставления — публичные исходники SDK Socionext m10v |

Общая легенда репозитория ([CAM]/[QEMU]/[STATIC]/[HYP] …) — в
[корневом README](../README.ru.md).

## Связанные документы

[docs/evidence-tables.ru.md](../docs/evidence-tables.ru.md) — путеводитель по семействам
таблиц · [docs/tkernel-os.ru.md](../docs/tkernel-os.ru.md) ·
[docs/container-format.ru.md](../docs/container-format.ru.md) ·
[docs/usb-debugging.ru.md](../docs/usb-debugging.ru.md) ·
[tools/evidence-tools/](../tools/evidence-tools/README.ru.md)

## Первоисточники

- workspace: [`mv10/evidence`](../mv10-workspace/evidence/) — оригиналы всех 17 файлов (ноябрь 2026,
  копированы в репозиторий без изменений содержимого);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — оригиналы скриптов ([`tools/evidence-tools/`](../tools/evidence-tools/));
- упоминаемые в шапках файлы payload'ов (`eg1630_026000.bi.payload`,
  `eg1620_038000.bi.payload`, `z30-eg-stock.bin`, payload eg2070 Z8) — рабочая среда,
  в репозиторий не входят.
