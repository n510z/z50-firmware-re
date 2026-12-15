# z50-ghidra — разбор прошивки Nikon Z50 в Ghidra: скрипты, индексы, карты символов

[English version](README.md)

> **[Поддержать проект](https://donatr.ee/zondst/)** · Разработка заняла почти два месяца. Ваша поддержка поможет продолжить исследования Nikon Z50, тестировать новые функции на камере и выпускать обновления.

В этом репозитории собрано всё, чем прошивка Nikon Z50 (EXPEED 6, C2.60) разбиралась в
Ghidra: как образ раскладывался на 47 052 функции headless-прогонами, как функции
находились (атлас образа, строки, xref-развороты, дифф с прошивками камер-доноров,
дифференциальный прогон в Unicorn), как строились индекс [`index/INDEX.csv`](index/INDEX.csv) и карты
символов [`symbols/`](symbols/), и от чего зависит каждый скрипт. Образы прошивки, проекты Ghidra и
дерево декомпилята (47 тысяч файлов) в репозиторий не входят — входят только
воспроизводимые скрипты, индексы и карты; как перегенерировать индекс, см. «Быстрый
старт» ниже.

> Безопасность: репозиторий предназначен только для анализа. Ничто в нём не записывает
> ничего на камеру. Правки прошивки и эксперименты на железе — отдельные репозитории
> коллекции (см. [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.ru.md)) и требуют понимания
> рисков: неудачная прошивка может сделать камеру невосстановимой.

## Статус и легенда

В [раннем прогоне full](docs/server-run.ru.md) Ghidra нашла 47 052 функции EG и декомпилировала 47 007. В [опубликованном индексе](index/INDEX.csv) 51 615 уникальных адресов в 73 модулях. [Индекс ARM926](index/INDEX-arm926.csv) содержит 6 359 строк данных. Из 1 664 записей [EX MCU](index/functions-exm.jsonl) у 1 662 поле `ok=true`.

В [карте функций](symbols/verified.json) 391 пометка S, 13 Q, 9 U и 3 K [CAM]. Это классификация имён в карте. В [раннем строгом тесте](docs/references/typing-b1.ru.md) проверяли 37 539 функций с результатом 94,6 %. [Отдельная пофайловая проверка](https://github.com/n510z/z50-firmware-reconstruction/blob/main/evidence/cc-perfile.summary.json) прошла для 51 615 файлов EG [STATIC]. Компоновка и запуск всего дерева на камере не подтверждены.

| Тег | Смысл |
|---|---|
| [CAM] | подтверждено на физической камере (лог-строки, файлы, фото) |
| [QEMU] | исполнено реальным кодом прошивки в QEMU |
| [UNI] | исполнено в Unicorn / на хост-стенде с заглушками сервисов |
| [STATIC] | выведено из байтов образа / дизассемблирования / декомпилированного C — не исполнено |
| [HYP] | гипотеза, не проверено |
| `[NEW]` | новый результат серии исследований |
| [BASE] | приём уже используется в проекте (локальный тег архивного отчёта 37-re-toolbox) |
| [PORT] | приём из сторонних проектов переносится на Z50 почти напрямую (там же) |

Внутри JSON-карт символов и комментариев скриптов классы записаны буквами `K`/`Q`/`U`/`S`
(= [CAM]/[QEMU]/[UNI]/[STATIC]) — см. [symbols/README.ru.md](symbols/README.ru.md).

## Карта репозитория

| Раздел | Содержание |
|---|---|
| [docs/dependencies.ru.md](docs/dependencies.ru.md) | все зависимости: инструменты с версиями и адресами загрузки, таблица «скрипт → зависимость → входы», карты вызовов (callers/callees/xref), таблица ключевых функций с ссылками на репозитории-потребители, зависимости внутри контейнера прошивки |
| [docs/ghidra-setup.ru.md](docs/ghidra-setup.ru.md) | что установлено (Ghidra 12.2, Temurin JDK 25) и точные командные строки `analyzeHeadless` для трёх образов (EX MCU, EG, ARM926), типовые ошибки |
| [docs/pipeline.ru.md](docs/pipeline.ru.md) | путь «образ → атлас → выгрузка Ghidra → дерево + INDEX.csv → проверка»: скрипты, форматы, время |
| [docs/server-run.ru.md](docs/server-run.ru.md) | полный прогон EG на арендованном сервере и три параллельных исследования (MMIO-поток, доноры Z30/Z6/Z7, diff-свип Unicorn) |
| [docs/how-it-was-found.ru.md](docs/how-it-was-found.ru.md) | сквозная методология: откуда образы, как искались функции, пирамида проверок, уроки |
| [docs/references/](docs/references/README.ru.md) | две архивных записки: серверный прогон 2026-11-01 и типизация дерева (52,2 % → 94,6 % strict, вынос ARM926) |
| [docs/archive/](docs/archive/README.ru.md) | архив исходных отчётов исследований: дословные русские оригиналы и полные английские переводы (адреса, журналы экспериментов, пробы) |
| [index/](index/README.ru.md) | [`INDEX.csv`](index/INDEX.csv) — индекс декомпилята EG (51 615 функций, 13 колонок), [`functions-exm.jsonl`](index/functions-exm.jsonl) — выгрузка EX MCU (1 664 функции), описание формата |
| [scripts/](scripts/README.ru.md) | все скрипты пайплайна: атлас ([`eg_atlas.py`](scripts/eg_atlas.py)), затравки/выгрузка ([`local/`](scripts/local/), [`server/`](scripts/server/)), сборка дерева и проверка ([`import_ghidra.py`](scripts/import_ghidra.py), `cc_*.py`), граф вызовов ([`repair_callgraph.py`](scripts/repair_callgraph.py)), целевой разбор ([`targeted/`](scripts/targeted/)) |
| [symbols/](symbols/README.ru.md) | карты символов и модулей: [`verified.json`](symbols/verified.json) (416 функций с классами доказательности), [`symbols.json`](symbols/symbols.json) (3 147 имён), карты модулей главного CPU и ARM926, заголовки T-Kernel 2.0 и карта svc-обёрток |

## Быстрый старт

Полные рецепты с пояснениями — [docs/ghidra-setup.ru.md](docs/ghidra-setup.ru.md). Нужны
Ghidra 12.2 PUBLIC и JDK 25 ([scripts/fetch_ghidra.ps1](scripts/fetch_ghidra.ps1)), а также
расшифрованный образ прошивки (как расшифровать —
[z50-firmware-re: container-format](../docs/container-format.ru.md)).

Рецепт A — EX MCU (Cortex-M4), локально, Windows ([scripts/local/run.bat](scripts/local/run.bat)):

```bat
analyzeHeadless.bat <home>\proj exm ^
  -import <home>\ex1630.bi ^
  -loader BinaryLoader -loader-baseAddr 0x08000000 ^
  -processor ARM:LE:32:Cortex ^
  -analysisTimeoutPerFile 1800 ^
  -scriptPath <home> ^
  -preScript SeedPre.java ^
  -postScript Z50FullExport.java <home>\out 6
```

Рецепт B — главный модуль EG (ARMv7, база `0x10020000`), Linux-сервер ([scripts/server/run.sh](scripts/server/run.sh)):

```bash
bash run.sh <EG.bin> [threads] [full|quick]
# full = import + seed + автоанализ + параллельная декомпиляция (47 052 функции, ~14 мин + 4,7 мин на 128 потоках)
# quick = -noanalysis (31 713 функции за 1,7 мин)
```

После выгрузки дерево и индекс строит `python scripts/import_ghidra.py --fresh` (типизированный
локальный путь делает всё сразу `python scripts/reexport_typed.py --threads 8`). Перегенерация
индекса из готовой выгрузки: `import_ghidra.py --fresh --export-dir <каталог выгрузки>` —
результат: `firmware/INDEX.csv`, публикуемая копия — [index/INDEX.csv](index/README.ru.md).

## Чего в репозитории нет

- образов прошивки (`*.bin`, `*.bi`, `*.payload`) и любых частей контейнера — под
  `.gitignore`, в дерево не попадают никогда;
- проектов Ghidra (`*.gpr`, `*.rep`) и локальных установок (`jdk/`, `toolchain/`);
- дерева декомпилята `firmware/auto/` (47 тысяч файлов) — регенерируется
  [`import_ghidra.py`](scripts/import_ghidra.py) за минуты из выгрузки;
- выгрузок (`functions.jsonl`, `c/`), графа вызовов (`build/callgraph.json`) и атласа
  (`reports/eg-atlas/*.sqlite`) — строятся скриптами; для EX MCU опубликована выгрузка
  [index/functions-exm.jsonl](index/functions-exm.jsonl).

## Связанные репозитории

- [z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.ru.md) — запуск своего кода на камере (открытие шлюза, LUT-приложения)
- [z50-linux](https://github.com/n510z/z50-linux/blob/main/README.ru.md) — Linux-образ и окружение сборки
- [z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.ru.md) — нативная модель камеры в QEMU
- [z50-sapp](https://github.com/n510z/z50-sapp/blob/main/README.ru.md) — исследование SAPP-приложений камеры
- [z50-firmware-re](../README.ru.md) — формат контейнера, ключи, T-Kernel, USB-отладка
- [z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.ru.md) — модель меню камеры и подмена пунктов
- [z50-h264-codec](https://github.com/n510z/z50-h264-codec/blob/main/README.ru.md) — H.264-кодер: параметры и пределы
- [z50-cpu-perf](https://github.com/n510z/z50-cpu-perf/blob/main/README.ru.md) — измерения процессора на живой камере
- [nikon-research-landscape](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/README.ru.md) — обзор публичных исследований камер Nikon
- [z50-firmware-reconstruction](https://github.com/n510z/z50-firmware-reconstruction/blob/main/README.ru.md) — реконструкция модуля EG на читаемом C по проверенным контрактам, карта символов с классами доказательности, образ EG-RECON с самотестами

Потребители функций из [docs/dependencies.ru.md](docs/dependencies.ru.md), `3:
[z50-open-gate](https://github.com/n510z/z50-open-gate/blob/main/README.ru.md) (IMP-конфигурация, тон-кривые, матрица CSC),
[z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/README.ru.md) (события и отрисовка меню).

## Благодарности

Ghidra — National Security Agency ([github.com/NationalSecurityAgency/ghidra](https://github.com/NationalSecurityAgency/ghidra));
Eclipse Temurin JDK — Adoptium; Capstone и Unicorn — движки дизассемблирования и эмуляции;
T-Kernel 2.0 headers — TRON Forum (T-License 2.x, сохранены как есть); numpy; MSYS2.
В списках целей [`scripts/targeted/targets/`](scripts/targeted/targets/) отмечены аналоги из открытого проекта
WonderLantern z7-qemu.

## Лицензия и права

Репозиторий публикуется под свободной лицензией **GNU GPL v3.0 или новее**
(`GPL-3.0-or-later`); текст лицензии — файл [LICENSE](LICENSE) в корне репозитория.
Лицензия покрывает собственные материалы: сценарии Ghidra, индексы, карты символов
и модулей, документацию. Файлы без собственного SPDX-заголовка покрыты лицензией
репозитория.

- Четыре скрипта несут заголовок `SPDX-License-Identifier: GPL-3.0-or-later`:
  [`scripts/eg_atlas.py`](scripts/eg_atlas.py), [`scripts/eg_query.py`](scripts/eg_query.py), [`scripts/server/diffexec.py`](scripts/server/diffexec.py) и [`scripts/server/match.py`](scripts/server/match.py);
  заголовки сохранены и совпадают с лицензией репозитория.

Файлы, несущие другую лицензию, сохраняют её и не переквалифицируются:

| Файлы | Лицензия | Происхождение |
| --- | --- | --- |
| [symbols/tkernel/](symbols/tkernel/) · [описание](symbols/README.ru.md) — заголовки T-Kernel 2.0 | T-License 2.x (формулировка заголовков файлов) | © Ken Sakamura, TRON Forum ([tron.org](https://www.tron.org/)); сторонние файлы сохранены с исходными заголовками |

Всё остальное — результаты собственного исследования прошивки; Ghidra-C —
реконструкция, не исходный код Nikon. Торговые марки Nikon принадлежат Nikon.

При повторном использовании материалов необходимо указывать этот репозиторий,
а также оригинальные репозитории и проекты, перечисленные в разделе «Благодарности».

## Первоисточники

workspace: [`firewere\tools\`](scripts/) (скрипты пайплайна), firewere\symbols\ (карты символов), [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), [AI-NAVIGATION-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, 2026-11-05…2026-11-12
workspace: [`git\src\tools\ghidra-server\`](scripts/server/), [`git\src\tools\ghidra\`](scripts/targeted/) (серверные и целевые скрипты), 2026-11-01…2026-11-05
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py, ghidra_server.ps1; [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), Z50-RECONSTRUCTION-BLUEPRINT-RU.md, 2026-11-01…2026-11-05
