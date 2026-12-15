# Локальный прогон: скрипты `scripts/local/`

[English version](README.md)

Java-скрипты затравки и выгрузки для локальных headless-прогонов Ghidra (EX MCU, главный
модуль EG с типами, сопроцессор ARM926) и Python-помощники, которые готовят им входы.
Каталог передаётся Ghidra как `-scriptPath scripts/local`. Командные строки всех трёх
рецептов — [docs/ghidra-setup.ru.md](../../docs/ghidra-setup.ru.md) (§2–§4); роль скриптов
в пайплайне — [docs/pipeline.ru.md](../../docs/pipeline.ru.md), §1.

Классы доказательности в комментариях: `K` = [CAM], `Q` = [QEMU], `U` = [UNI],
`S`/`[S]` = [STATIC] (см. легенду в [../README.ru.md](../README.ru.md)).

## Файлы

| Файл | Что делает |
|---|---|
| [SeedPre.java](SeedPre.java) | preScript для сырого Cortex-M образа (EX MCU): до анализа дизассемблирует и объявляет функциями каждый Thumb-пролог `push {…,lr}` и обработчики векторной таблицы (`vector_N`) |
| [Z50FullSeed.java](Z50FullSeed.java) | preScript для целого EG: блоки scatter-ОЗУ (строки `0x14000/0x14010/0x14020` образа), Thumb-входы атласа (`entries.tsv`), метки модулей по строкам исходников; локальный вариант принимает 3-й аргумент `arm_entries.txt` и разбирает ARM-входы в ARM-режиме первыми |
| [Z50TypeSeed.java](Z50TypeSeed.java) | pre/postScript: имена (`USER_DEFINED`), сигнатуры `tk_*`, структуры и ARM-режим из `type_seed.json` ([`gen_type_seed.py`](../gen_type_seed.py)) |
| [Z50ParamIdOn.java](Z50ParamIdOn.java) | preScript: включает анализатор Decompiler Parameter ID (согласование числа аргументов по местам вызова; без него ~3/4 ошибок компиляции дерева) |
| [Z50VarArgs.java](Z50VarArgs.java) | preScript экспорта: помечает функции printf-типа variadic по `build/varargs.tsv` ([`detect_varargs.py`](../detect_varargs.py)) |
| [Z50FullExport.java](Z50FullExport.java) | postScript: параллельная декомпиляция всех функций → `functions.jsonl` + `c/<aaaa>/`; локальный вариант, аргументы `<outdir> <threads>` |
| [Z50Arm926Seed.java](Z50Arm926Seed.java) | preScript отдельной программы «прошивка ARM926» (база `0xc1000000`): ARM-входы первыми, затем Thumb |
| [prep_arm926.py](prep_arm926.py) | готовит входы ARM926-прогона: `arm926.bin` (блоб `0x119ec030…0x11c32ef0` из стокового образа), `arm.txt`, `thumb.txt`, `varargs.tsv` |
| [fix_entries.py](fix_entries.py) | чистка сид-входов атласа: находит входы, скомпилированные в ARM (`E92D`-прологи) → `build/arm_entries.txt`; отбраковывает входы на 2 байта раньше функции |
| [cam_missing_entries.py](cam_missing_entries.py) | входы главного CPU, вызывающие `Arm926Cam_*`, которых Ghidra не создала → [`symbols/main-extra-entries.txt`](../../symbols/main-extra-entries.txt); capstone |
| [ipcu_map.py](ipcu_map.py) | карта вызовов IPCU между главным CPU и ARM926 (`FUN_1030b402`/`FUN_c1018876` и таблицы обработчиков); capstone |
| [fetch.ps1](fetch.ps1) | установка Ghidra 12.2 PUBLIC + Temurin JDK 25 в `-dest` (по умолчанию `%USERPROFILE%\z50-ghidra`); вариант, которым ставилась машина прогона EX MCU |
| [run.bat](run.bat) | headless-прогон образа EX MCU: [`SeedPre.java`](SeedPre.java) → автоанализ → [`Z50FullExport.java`](Z50FullExport.java); каталог установки — переменная `Z50_GHIDRA_HOME` (по умолчанию `%USERPROFILE%\z50-ghidra`), образ — первый аргумент (по умолчанию `ex1630.bi`), потоки — второй |
| [run_arm926_ghidra.cmd](run_arm926_ghidra.cmd) | headless-прогон ARM926 (язык `ARM:LE:32:v7` — `v5t` зависает на Thumb-2 грузе BCM43455); переменные `Z50_GHIDRA_DIR`, `Z50_JDK_DIR`, `Z50_ARM926_WORK` |

## Запуск

EX MCU — целиком одной строкой ([ghidra-setup.ru.md](../../docs/ghidra-setup.ru.md), §2):

```bat
run.bat [image] [threads]
```

Главный CPU (типизированный переэкспорт): скрипт [../reexport_typed.py](../reexport_typed.py)
сам строит затравки ([`fix_entries.py`](fix_entries.py), [`gen_type_seed.py`](../gen_type_seed.py)) и вызывает Ghidra с
[`Z50FullSeed.java`](Z50FullSeed.java), [`Z50TypeSeed.java`](Z50TypeSeed.java), [`Z50ParamIdOn.java`](Z50ParamIdOn.java), затем с [`Z50VarArgs.java`](Z50VarArgs.java) и
[`Z50FullExport.java`](Z50FullExport.java). Ручной повтор — §3.2 той же страницы.

ARM926 — §4 той же страницы и [run_arm926_ghidra.cmd](run_arm926_ghidra.cmd).

## Зависимости

Ghidra 12.2 и JDK 25 (установка — [fetch.ps1](fetch.ps1) или [../fetch_ghidra.ps1](../fetch_ghidra.ps1)).
Python-скрипты — стандартная библиотека, кроме capstone ([ipcu_map.py](ipcu_map.py),
[cam_missing_entries.py](cam_missing_entries.py) читает образ напрямую; каталог с модулем
можно передать через `Z50_PYTHON_LIBS`). Входы: расшифрованный стоковый образ (не входит),
`entries.tsv` из атласа ([`eg_atlas.py`](../eg_atlas.py) + `make_entries.py` из [../server/](../server/README.ru.md)),
`symbols/*-extra-entries.txt`. Полная таблица — [docs/dependencies.ru.md](../../docs/dependencies.ru.md), §1.3.

## Первоисточники

workspace: firewere\tools\arm926\ (prep_arm926.py, run_arm926_ghidra.cmd), 2026-11-09
workspace: локальные копии Z50FullExport.java, Z50TypeSeed.java восстановлены по формату выгрузки (оригиналы на отвалившемся диске E:), 2026-11-07
workspace: машина прогона EX MCU (%USERPROFILE%\z50-ghidra: fetch.ps1, run.bat, SeedPre.java), 2026-11-30
