# tools/research-scripts — разовые исследовательские скрипты

[English version](README.md)

24 скрипта серии исследований от 17–20 ноября 2026 года: спасательная
SAPPSTP-серия (инициализация DDR/PLL/MMU пошагово), разовые дизассемблеры и
сканеры по расшифрованным модулям EG (`egdis`, `lin`, `xref`, `ptrscan`,
`flow`, `boot_scan`), эмуляция EX-MCU EX1630 на Unicorn ([`exemu/`](exemu/), [`exemu2/`](exemu2/)),
разбор NVRAM PDAF и исследование DSC BootLoader от 20 ноября
([`research-fwupd-2026-11-20/`](research-fwupd-2026-11-20/): ADR-скан, разбор гейта ресета, проверка
структуры контейнера и гипотезы K8/дайджеста заголовка), сборка инвентаря
GitHub-поиска. Результаты SAPPSTP-серии — в журналах
[`evidence/camera/`](../../evidence/README.ru.md) и соседнем репозитории
[z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.ru.md); контейнерная проверка — в
[`docs/container-format.ru.md`](../../docs/container-format.ru.md); EX-MCU —
в [`docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md`](../../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md);
инвентарь — в [nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.ru.md).

## Файлы

| Файл | Что это |
|---|---|
| [`boot_scan.py`](boot_scan.py) | Скан кода загрузки (capstone) |
| [`build_fix3.py`](build_fix3.py) | SAPPSTP-серия: инициализация PLL 0x04281000 |
| [`build_inventory_2026-11-20.py`](build_inventory_2026-11-20.py) | Собирает INVENTORY-2026-11-20.md из JSON GitHub-поиска (страницы 1–3, по 50) |
| [`build_step2.py`](build_step2.py) | SAPPSTP2.BIN — инкрементальная диагностика: init DDR + тест копирования + тест MMU |
| [`build_step4.py`](build_step4.py) | SAPPSTP4.BIN — префикс SAPPSTEP + копирование + PATCH + MMU + переход |
| [`build_stp6.py`](build_stp6.py) | SAPPSTP6.BIN — полная восстановительная SAPP |
| [`build_v1_lcd.py`](build_v1_lcd.py) | Три восстановительных варианта с LCD |
| [`egdis.py`](egdis.py) | Дизассемблировка областей EG1630WE (VA = файл + 0x10020000) |
| [`flow.py`](flow.py) | Перебор длины команды (4 байта ARM, 2 затем 4 для Thumb) для потока |
| [`lin.py`](lin.py) | Линейная дизассемблировка (capstone; без шапки-комментария) |
| [`parse_pdaf_032.py`](parse_pdaf_032.py) | Офлайн-разбор NVRAM-элементов 0x32 (позиции PDAF) и 0x23 (параметры) |
| [`ptrscan.py`](ptrscan.py) | Скан указателей/литерал-пулов (без шапки-комментария) |
| [`xref.py`](xref.py) | Перекрёстные ссылки: `addr mode bytes` → мнемоника и операнды |
| [`afcmp/cmp.py`](afcmp/cmp.py) | Сравнение AF-данных (без шапки-комментария) |
| [`exemu/decode_tables.py`](exemu/decode_tables.py) | Разбор runtime-таблиц пинов из ram-dump (EX1630 02.10.00, эмулируемый старт) |
| [`exemu/poweron_test.py`](exemu/poweron_test.py) | Доводит EX1630 до RTOS-idle и синтетически вызывает обработчики включения (0x0802E0DC) и выключения (0x0802E1D0), фиксируя записи GPIO |
| [`exemu/probe_uc.py`](exemu/probe_uc.py) | Минимальная проба Unicorn: `ldr/str/wfi/bkpt` |
| [`exemu/run_ex1630.py`](exemu/run_ex1630.py) | Эмуляция прошивки EX-MCU ex1630_021000.bi (STM32F407-класс Cortex-M4F) на Unicorn |
| [`exemu2/ex_feed.py`](exemu2/ex_feed.py) | Подача кадров SoC в эмулируемый EX MCU (USART2 RX) и наблюдение |
| [`research-fwupd-2026-11-20/adr_scan.py`](research-fwupd-2026-11-20/adr_scan.py) | Скан DSC BootLoader (ARM) на PC-относительные ссылки на строки (ADR = add/sub rd, pc, #imm) |
| [`research-fwupd-2026-11-20/gate_disasm.py`](research-fwupd-2026-11-20/gate_disasm.py) | Путь входа reset 0x12650…; doc19: 0x126B4 проверяет port7 bit9 @0x0428201C |
| [`research-fwupd-2026-11-20/gate_disasm2.py`](research-fwupd-2026-11-20/gate_disasm2.py) | Продолжение разбора гейта (без шапки-комментария) |
| [`research-fwupd-2026-11-20/strings_scan.py`](research-fwupd-2026-11-20/strings_scan.py) | Скан строк DSC BootLoader (без шапки-комментария) |
| [`research-fwupd-2026-11-20/z50_container_check.py`](research-fwupd-2026-11-20/z50_container_check.py) | Проверка структуры контейнера Z50 и CRC модулей; тест гипотезы K8/дайджеста заголовка |

## Как запускать

Python 3; зависимости из колонки импортов `FILES.tsv`: `capstone`,
`keystone` (keystone-engine), `unicorn`; [`exemu2/ex_feed.py`](exemu2/ex_feed.py) импортирует
`run_ex1630` из соседней папки [`exemu/`](exemu/).

```bash
python -m pip install capstone keystone-engine unicorn
python tools/research-scripts/egdis.py --help
```

**Пути рабочей станции:** 17 из 24 скриптов содержат жёстко прописанные пути
рабочей станции исследования — перед запуском отредактируйте пути в начале
скрипта. **Образы прошивки:** 5 из 24 скриптов читают файлы образов и модулей
— сами образы в репозиторий не входят: скрипты применяются к собственному
расшифрованному стоковому файлу владельца камеры.

## Статус

Исторические исследовательские скрипты: сохранены как запись того, как был
получен каждый результат; не сопровождаются. SAPPSTP-серия проверялась на
камере после замощения S155-LOG (журналы r1–r13); EX1630 исполнялся только в
Unicorn [UNI]; проверка контейнера и гипотеза K8 — статика [STATIC].

## Лицензии (факты)

`build_inventory_2026-11-20.py` несёт SPDX-заголовок `GPL-3.0-or-later` —
сохранён без изменений; остальные скрипты заголовков не имеют, ничего не
добавлялось и не удалялось. Лицензия репозитория — GNU GPL v3.0 или новее (файл [LICENSE](../../LICENSE) в корне репозитория); файлы без заголовка покрыты ею.

## Первоисточники

- workspace: серия SAPPSTP/EXEMU/fwupd рабочей среды (оригиналы скриптов);
  точная исходная папка в `FILES.tsv` не записана;
- даты файлов: 2026-11-17…2026-11-20 (из `FILES.tsv`).
