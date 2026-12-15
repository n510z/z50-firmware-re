# tools/zf-research — скрипты этапов исследования прошивки Zf

[English version](README.md)

35 скриптов этапов (stage2…stage11) серии исследований прошивок-доноров от
12–13 ноября 2026 года: статический разбор образов Zf (новая упаковка EXPEED 7
— полезная нагрузка не расшифрована) и соседних доноров Z6/Z8/Z9, кандидаты
H.264/ISP/HDMI-структур, а на этапах 10–11 — первые живые снимки RAM Z50 по
USB. Скрипты этапов 2–9 пишут текстовые таблицы в
[`evidence/zf/`](../../evidence/README.ru.md); человеческие отчёты по этапам —
[`docs/references/ZF-DONORS-REPORT.ru.md`](../../docs/references/ZF-DONORS-REPORT.ru.md),
[`ZF-STAGE3-REGISTER-TRACE.ru.md`](../../docs/references/ZF-STAGE3-REGISTER-TRACE.ru.md),
[`ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md`](../../docs/references/ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md),
[`ZF-STAGE8-CPU-ASICS-DRIVER.ru.md`](../../docs/references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md),
[`ZF-STAGE10-LIVE-USB.ru.md`](../../docs/references/ZF-STAGE10-LIVE-USB.ru.md),
[`ZF-STAGE11-RECORDING-HARDWARE.ru.md`](../../docs/references/ZF-STAGE11-RECORDING-HARDWARE.ru.md).
Одноимённые копии этих скриптов, ранее лежавшие в [`evidence/zf/`](../../evidence/zf/), удалены оттуда:
[`evidence/zf/`](../../evidence/zf/) хранит только данные.

## Файлы

| Файл | Что это |
|---|---|
| [`query_local.py`](query_local.py) | Небольшой вспомогательный скрипт (без шапки-комментария, без импортов) |
| [`stage2_a64_refs.py`](stage2_a64_refs.py) | Кандидаты ADR/ADRP+ADD для AArch64; исполнение и карта загрузки не предполагаются |
| [`stage2_a64_scatter.py`](stage2_a64_scatter.py) | Вывод кандидатных дельт PC→rodata; кандидаты требуют проверки дизассемблировкой |
| [`stage2_match.py`](stage2_match.py) | Скрипт этапа 2: сопоставление (без шапки; capstone) |
| [`stage2_mux_templates.py`](stage2_mux_templates.py) | Скрипт этапа 2: шаблоны MOV-боксов (без шапки) |
| [`stage2_profile_readers.py`](stage2_profile_readers.py) | Скрипт этапа 2: читатели профилей (без шапки; numpy) |
| [`stage2_scan.py`](stage2_scan.py) | Статическая опись улик; смещения — файловые, не адреса |
| [`stage2_xrefs.py`](stage2_xrefs.py) | Скрипт этапа 2: перекрёстные ссылки (без шапки; capstone) |
| [`stage3_register_trace.py`](stage3_register_trace.py) | Чтения только для чтения: регистры энкодера Z50 и совпадающий код Z6 |
| [`stage4_evidence.py`](stage4_evidence.py) | Скрипт этапа 4 (без шапки; capstone) |
| [`stage4_hdmi_package.py`](stage4_hdmi_package.py) | Скрипт этапа 4: HDMI-пакет (без шапки; numpy) |
| [`stage4_inspect.py`](stage4_inspect.py) | Скрипт этапа 4: осмотр (без шапки, без импортов) |
| [`stage4_maps.py`](stage4_maps.py) | Внешняя карта Z8 3.11 — гипотеза, пока не сверена с этой версией |
| [`stage4_movrefs.py`](stage4_movrefs.py) | Кандидаты ссылок MOVZ/MOVK на адреса AArch64; проверять дизассемблировкой |
| [`stage4_wave5_calls.py`](stage4_wave5_calls.py) | Скрипт этапа 4: вызовы Wave5 (без шапки; capstone, numpy) |
| [`stage4_wave5_reference.py`](stage4_wave5_reference.py) | Скрипт этапа 4: ссылка Wave5 (без шапки, без импортов) |
| [`stage4_windows.py`](stage4_windows.py) | Скрипт этапа 4: окна (без шапки, без импортов) |
| [`stage5_evidence.py`](stage5_evidence.py) | Воспроизведение ограниченных инструкционных улик; без модификации прошивки |
| [`stage5_trace.py`](stage5_trace.py) | Инструкции STR Wt,[Xn,#0xb0] с беззнаковым смещением; только кандидаты |
| [`stage6_directory_compare.py`](stage6_directory_compare.py) | Скрипт этапа 6: сравнение каталогов (без шапки, без импортов) |
| [`stage6_evidence.py`](stage6_evidence.py) | Скрипт этапа 6 (без шапки; capstone) |
| [`stage6_hdmi_match.py`](stage6_hdmi_match.py) | Скрипт этапа 6: сопоставление HDMI (без шапки; capstone) |
| [`stage6_hdmi_refs.py`](stage6_hdmi_refs.py) | Скрипт этапа 6: ссылки HDMI (без шапки, без импортов) |
| [`stage6_package_test.py`](stage6_package_test.py) | Проверка/отклонение конкретных гипотез legacy-ключей без записи расшифрованных файлов |
| [`stage6_ram.py`](stage6_ram.py) | Скрипт этапа 6: RAM (без шапки; capstone) |
| [`stage6_scan.py`](stage6_scan.py) | Скрипт этапа 6: скан (без шапки; capstone) |
| [`stage6_xor_alignment.py`](stage6_xor_alignment.py) | Снятие первого байта XOR каждой строки для отмены возможного скаляра уровня сектора |
| [`stage7_dma_evidence.py`](stage7_dma_evidence.py) | DMA-улики Z50 только для чтения; без правок прошивки |
| [`stage8_detail.py`](stage8_detail.py) | Все чтения сопроцессора в bootstrap; только инструкционные кандидаты |
| [`stage8_encoder_reads.py`](stage8_encoder_reads.py) | Сбор фактических мест Thumb BL/B.W к MMIO-читателю энкодера Z50 |
| [`stage8_ex_controller.py`](stage8_ex_controller.py) | Скрипт этапа 8: EX-контроллер (без шапки; capstone) |
| [`stage8_identity.py`](stage8_identity.py) | Выровненные слова вида MIDR; само вхождение НЕ является опознанием железа |
| [`stage9_channel.py`](stage9_channel.py) | Извлечение только для чтения улик распределения конвейера Z50; не аппаратный тест |
| [`stage10_live_ram.py`](stage10_live_ram.py) | Ограниченный живой снимок RAM Z50; без MMIO, записи, смены режимов и команд захвата |
| [`stage11_record_probe.py`](stage11_record_probe.py) | Снимки RAM Z50 вокруг явно запрошенной пятисекундной записи |

## Как запускать

Python 3; зависимости из колонки импортов `FILES.tsv`: `numpy`, `capstone`
(и `unicorn` не требуется — живые этапы 10–11 работают через модули
[`tools/usb/`](../README.ru.md) этого репозитория: `z50_debug`, `z50_probe`,
`z50_ptp`; этап 2 использует `analyze_donors` из
[`tools/container/`](../README.ru.md)).

```bash
python -m pip install numpy capstone
python tools/zf-research/stage2_scan.py --help
```

**Пути рабочей станции:** ни один из 35 скриптов не несёт жёстко прописанных
путей — все пути передаются аргументами. **Образы прошивки:** ни один скрипт
не ссылается на файлы образов, включённые в репозиторий, — распакованные
каталоги доноров остаются в рабочей среде и в репозиторий не входят.

## Статус

Исторические исследовательские скрипты: сохранены как запись того, как был
получен каждый результат; не сопровождаются. Выводы этапов несут классы
доказательности из отчётов: статика для этапов 2–9, живые USB-факты [CAM]
для этапов 10–11 (снимок RAM и цикл записи на подключённой камере). Новая
упаковка EXPEED 7 так и не расшифрована — см. честную рамку в
[`docs/references/ZF-DONORS-REPORT.ru.md`](../../docs/references/ZF-DONORS-REPORT.ru.md).

## Лицензии (факты)

Заголовков лицензий в скриптах нет; ничего не добавлялось и не удалялось.
Лицензия репозитория — GNU GPL v3.0 или новее (файл [LICENSE](../../LICENSE) в корне репозитория); файлы без заголовка покрыты ею.

## Первоисточники

- workspace: [`zf-research`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/zf-research) — скрипты этапов и отчёты (оригиналы
  `docs/references/ZF-*`);
- даты файлов: 2026-11-12…2026-11-13 (из `FILES.tsv`).
