# Целевой разбор: скрипты `scripts/targeted/`

[English version](README.md)

Скрипты для случая, когда нужны не все 47 тысяч функций, а несколько конкретных: экспорт
аннотированного C, дизассемблирование и карты вызовов (включая косвенные) по списку целей.
Запускаются в проекте с уже проанализированным образом EG (прогон —
[docs/ghidra-setup.ru.md](../../docs/ghidra-setup.ru.md), §3.1; роль в пайплайне —
[docs/pipeline.ru.md](../../docs/pipeline.ru.md), §8). Каталог `scripts/local` содержит
варианты тех же сценариев для типизированного переэкспорта.

## Файлы

| Файл | Что делает |
|---|---|
| [Z50Export.java](Z50Export.java) | `Z50Export.java <outdir> <marker>`: 20 поименованных входов записи видео (от `quality_property_callback` `0x1014cdb6` до `memcpy_arm` `0x10172fb4`), структуры `Z50RecorderConfig` и `Z50StartState`, блоки scatter-ОЗУ и BSS; на каждый вход — `<addr8>_<имя>.c` и `.txt` (Callers, Callees, Instructions), сводный `INDEX.md` |
| [Z50Inspect.java](Z50Inspect.java) | `Z50Inspect.java <outdir> <marker> <targets.txt>`: на каждую цель из списка — `.c`, `.txt` с дизассемблированием и `calls.tsv` (`function callsite kind target_or_expression`, где kind — `CALL`, `CALLIND`, `BRANCHIND`); прямая и косвенная карта вызовов выбранной функции |
| [targets/](targets) | 35 списков целей `*-targets.txt` с исследовательскими метками: геометрия сенсора, цепочки capture/LV, запись и хранение, питание, шаги сборок open-gate (S15/S16, step22–26), post-ISP, SIF, буферы и т. д. |

## Формат списков целей

Одна цель на строку: `0xАДРЕС метка`, бит 0 адреса — признак Thumb (в части файлов
записан явно, `0xАДРЕС|1`); пустые строки и `#`-комментарии игнорируются. Комментарии в
начале файлов — источник и обоснование списка (пример: [tg-targets.txt](targets/tg-targets.txt)
— пользователи блока capture timing `0x20060000–0x20064000` и аналоги Z7 C3.80).

## Запуск

```text
analyzeHeadless <проекты> <проект> -process z50-eg-stock.bin -noanalysis
  -scriptPath scripts/targeted
  -postScript Z50Inspect.java <outdir> <marker> targets/sensor-mode-targets.txt
```

## Зависимости

Ghidra 12.2 + JDK 25; проект с проанализированным образом EG (сам образ в репозиторий не
входит). Python не нужен. Полная таблица — [docs/dependencies.ru.md](../../docs/dependencies.ru.md), §1.3.

## Первоисточники

workspace: git\src\tools\ghidra\ (Z50Export.java, Z50Inspect.java, *-targets.txt), 2026-11-05
