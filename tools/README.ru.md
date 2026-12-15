# Инструменты

[English version](README.md)

Небольшие хостовые инструменты этого репозитория. [`tools/usb/`](usb/) — PTP/WPD-транспорт,
пробник и отладочный клиент для живой USB-работы с камерой (подробности —
[`docs/usb-debugging.ru.md`](../docs/usb-debugging.ru.md)). [`tools/container/`](container/) — скрипты
анализа контейнера прошивки и прошивок-доноров (подробности —
[`docs/container-format.ru.md`](../docs/container-format.ru.md),
[`docs/xor-and-keys.ru.md`](../docs/xor-and-keys.ru.md)). Обращение с файлами
бережное: скрипты читают локальные файлы и не пишут в камеру без явных флагов
(`--execute`, `--app-mode`).

## tools/usb/ — USB-отладка (Windows, камера в режиме MTP/PTP)

| Файл | Что это |
|---|---|
| [`z50_ptp.py`](usb/z50_ptp.py) | Транспорт Windows WPD поверх штатного MTP-драйвера (без замены драйвера); три фазы PTP, GUID из `WpdMtpExtensions.h` |
| [`z50_probe.py`](usb/z50_probe.py) | Пробник «только чтение»: `list`, `info`, `events`, `liveview`, `movie start/stop` (по `--execute`), `service-list` |
| [`z50_record_test.py`](usb/z50_record_test.py) | Тест записи по USB: `D1F0=1 → StartLV → кадры → End`, журнал событий; режим `--app-mode` |
| [`z50_debug.py`](usb/z50_debug.py) | Клиент отладочных сборок FEE0–FEE7: `identify`/`capture` с профилями (`quick`, `full`, `imp-deep`, `playback`), белые списки адресов, журнал аудита |
| [`z50_firmware_identity.py`](usb/z50_firmware_identity.py) | Определяет, какая сборка стоит на камере: сверка выбранных слов ROM с локальным каталогом сборок (SHA-256 манифесты обязательны) |
| [INSTRUCTION.ru.md](usb/INSTRUCTION.ru.md) | Пошаговая инструкция первого шага (рус.) |

Использование (из корня репозитория, Python 3):

```bash
python -m pip install comtypes          # зависимость
python tools/usb/z50_probe.py info      # модель/прошивка/список команд
python tools/usb/z50_debug.py identify --profile quick
```

Зависимости: Windows (WPD), Python 3, `comtypes`. Только для чтения: без флагов
никаких записей; записи и вызовы функций существуют только в отладочных сборках и
только в видеорежиме. Рабочая среда-зависимость (не входит в репозиторий):
`emu_camera.py` для моста `--emu` в `z50_debug.py`; каталог сборок `output/…/*.BIN`
с `.json`-манифестами для `z50_firmware_identity.py`; `tools/dump_ptp_optable.py` для
подкоманды `service-list` у `z50_probe.py`.

## tools/container/ — анализ контейнера и доноров

| Файл | Что это |
|---|---|
| [`download_donors.py`](container/download_donors.py) | Официальные загрузки прошивок-доноров (Z50II/Z8/Z9) со страницы Nikon, SHA-256 каждой |
| [`analyze_donors.py`](container/analyze_donors.py) | Восстановление XOR-таблиц по контрольной паре Z50, расшифровка и полная CRC-проверка доноров, извлечение модулей и строк |
| [`compare_codec_markers.py`](container/compare_codec_markers.py) | Поиск HEVC/VPU-маркеров в извлечённых EG-модулях; пишет [`codec-marker-comparison.json`](container/codec-marker-comparison.json) |
| [`disasm_slice.py`](container/disasm_slice.py) | Срез дизассемблера (capstone: ARM/Thumb/A64) из извлечённого payload |
| [`a64_callers.py`](container/a64_callers.py) | Все прямые вызовы (BL) заданного адреса в A64-образе |
| [`chain_rebuild.py`](container/chain_rebuild.py) | Пересборка цепочки сборок S78–S101 вызовом строителей по порядку; `--root <рабочая среда>` |
| [`analysis.json`](container/analysis.json) | Результат разбора доноров: размеры, SHA-256, схема упаковки, модули |
| [`codec-marker-comparison.json`](container/codec-marker-comparison.json) | Точные результаты поиска маркеров (Z50/Z8/Z9) |
| [`mux-template-inspection.json`](container/mux-template-inspection.json) | Статические байтовые шаблоны MOV-боксов (avc1/avcC и др.), найденные в образах доноров: смещения, контекст, пометка «не записанное видео» |

Использование (скрипты ожидают файлы прошивок рядом с собой — образы в репозиторий
не входят):

```bash
python -m pip install numpy capstone
python tools/container/compare_codec_markers.py
python tools/container/chain_rebuild.py --root <path-to-emulator-workspace>
```

Зависимости: Python 3; NumPy (`analyze_donors.py`), capstone (`disasm_slice.py`,
`a64_callers.py` — ищутся в папке `python-libs` рядом со скриптом, в репозиторий не
входит). Рабочая среда-зависимость (не входит в репозиторий): модуль
`decrypt_firmware` из клона `nikon-fw-key-tool` и контрольная пара Z50
(`z50-work/Z_50_0260.bin` + расшифрованный EG) для `analyze_donors.py`; строители
`tools/build_open_gate_s*.py` и дерево `output/` для `chain_rebuild.py`.

## tools/evidence-tools/ — извлечение таблиц-доказательств

Небольшие скрипты, которыми получены текстовые таблицы из [`evidence/`](../evidence/) этого
репозитория: таблицы имён прерываний, чтения CP15, разбор загрузки EG, карта команд
IPCU ядра ARM926, таблицы входов EGL/OpenVG, сопоставление с SDK m10v и извлечение
текста из PDF. Все пути передаются аргументами; детали, таблица файлов и использование —
в [tools/evidence-tools/README.ru.md](evidence-tools/README.ru.md); сами таблицы
описаны в [evidence/README.ru.md](../evidence/README.ru.md) и
[docs/evidence-tables.ru.md](../docs/evidence-tables.ru.md).

## tools/fwpatch/ — строители изменённых модулей и SAPP-образов

29 строителей серии S147–S156 (USB-запись, удалённые экран и клавиши, тач,
журналы питания, память IMP) и спасательной серии SAPP; поверх собственного
расшифрованного стока владельца камеры, образы в репозиторий не входят.
Детали, таблица файлов и использование —
[tools/fwpatch/README.ru.md](fwpatch/README.ru.md); техника патча —
[`docs/module-pipeline.ru.md`](../docs/module-pipeline.ru.md).

## tools/zf-research/ — скрипты этапов исследования Zf

35 скриптов этапов (stage2…stage11) исследования прошивки-донора Zf и
соседних доноров, от статики до первых живых снимков RAM Z50 по USB;
одноимённые копии, ранее лежавшие в [`evidence/zf/`](../evidence/zf/), удалены оттуда — там
остались только данные. Отчёты —
[`docs/references/ZF-*`](../docs/references/README.ru.md); детали и таблица
файлов — [tools/zf-research/README.ru.md](zf-research/README.ru.md).

## tools/nikon-fw-key-tool/ — ключи, расшифровка, пересборка

Рабочие копии четырёх скриптов и теста оригинального проекта
WonderLantern/nikon-fw-key-tool: извлечение XOR-ключей, расшифровка
контейнера, пересборка legacy-образа с корректными CRC, ключ дайджеста
заголовка. Описано в [`docs/xor-and-keys.ru.md`](../docs/xor-and-keys.ru.md)
и [`docs/container-format.ru.md`](../docs/container-format.ru.md); детали —
[tools/nikon-fw-key-tool/README.ru.md](nikon-fw-key-tool/README.ru.md).

## tools/research-scripts/ — разовые исследовательские скрипты

24 скрипта: спасательная SAPPSTP-серия, разовые дизассемблеры и сканеры EG,
эмуляция EX-MCU EX1630 на Unicorn (`exemu/`, `exemu2/`), разбор NVRAM PDAF и
исследование DSC BootLoader (`research-fwupd-2026-11-20/`). Детали, таблица
файлов и использование —
[tools/research-scripts/README.ru.md](research-scripts/README.ru.md).

## Лицензии (факты)

- `z50_debug.py`, `z50_ptp.py`, `z50_probe.py`, `z50_record_test.py` несут
  SPDX-заголовок `GPL-3.0-or-later` — сохранены без изменений.
- Остальные скрипты заголовков не имеют; ничего не добавлялось и не удалялось.
  Лицензия репозитория — GNU GPL v3.0 или новее (файл [LICENSE](../LICENSE) в корне репозитория); файлы без заголовка покрыты ею.

## Первоисточники

- workspace: [`git/src/tools/z50_usb`](usb/) — оригиналы [`tools/usb/`](usb/) (2026-11-02…);
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — рабочие копии скриптов доноров и их
  результаты (`analysis.json`, `codec-marker-comparison.json`, 2026-11-12);
- workspace: [`emulator/tools`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/tools) — строители, которые вызывает
  `chain_rebuild.py` (цепочка S78–S101, ноябрь 2026);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — оригиналы [`tools/evidence-tools/`](evidence-tools/)
  (ноябрь 2026);
- workspace: серия сборок S147–S156/SAPP рабочей среды — оригиналы
  [`tools/fwpatch/`](fwpatch/) (2026-11-15…18);
- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — оригиналы [`tools/zf-research/`](zf-research/)
  (2026-11-12…13);
- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — клон `nikon-fw-key-tool`, рабочие
  копии которого составляют [`tools/nikon-fw-key-tool/`](nikon-fw-key-tool/) (2026-11-05);
- workspace: серия SAPPSTP/EXEMU/fwupd рабочей среды — оригиналы
  [`tools/research-scripts/`](research-scripts/) (2026-11-17…20).
