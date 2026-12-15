# Ghidra headless: что установлено и как прогонялись образы

[English version](ghidra-setup.md)

Здесь собрано всё, что нужно, чтобы повторить разбор прошивки Nikon Z50 (EXPEED 6,
C2.60) без графического интерфейса Ghidra: какие версии Ghidra и JDK ставились, какими
скриптами, с какими ключами запускался `analyzeHeadless` для каждого из трёх образов
(EX MCU, главный модуль EG, сопроцессор ARM926), сколько это занимало времени и на чём
уже набиты шишки. Скрипты лежат в [scripts/](../scripts/README.ru.md); как из выгрузки
получается дерево и индекс — в [pipeline.ru.md](pipeline.ru.md); серверный прогон —
в [server-run.ru.md](server-run.ru.md).

## 1. Что установлено

### 1.1 Состав и версии

| Компонент | Версия, сборка | Откуда брали | Куда ставили |
|---|---|---|---|
| Ghidra | **12.2 PUBLIC**, сборка 2026-10-16 (`ghidra_12.2_PUBLIC_20261016.zip`), ревизия `8ca9077040cc…`, `application.java.min=25` | `https://github.com/NationalSecurityAgency/ghidra/releases/download/Ghidra_12.2_build/ghidra_12.2_PUBLIC_20261016.zip` | `<home>\ghidra\` (Windows); `/opt/z50/ghidra` (сервер) |
| JDK | **Eclipse Temurin 25.0.5.1+2-LTS** (`JAVA_VERSION=25.0.5.1`, дата 2026-11-17), Windows x64 | `https://api.adoptium.net/v3/binary/latest/25/ga/windows/x64/jdk/hotspot/normal/eclipse` | `<home>\jdk\` |
| JDK на второй машине | Temurin `jdk-25.0.5+8` | тот же API Adoptium | `<toolchain>\jdk-25.0.5+8\` |
| JDK на сервере | Temurin 25, Linux x64 (точная сборка не записана) | `https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jdk/hotspot/normal/eclipse` | `/opt/z50/jdk` |
| Python | 3.12 на машине локального прогона; сама Ghidra 12.2 объявляет поддержку 3.9–3.15 (`application.python.supported`) | — | системный |
| Модули Python | `numpy`, `capstone`, `unicorn` (версии не записаны) | `pip install unicorn capstone` | — |
| gcc (MSYS2 mingw64) | версия не записана | — | для проверки дерева компилятором ([pipeline.ru.md](pipeline.ru.md)) |
| OpenSSH (`ssh`, `scp`) | — | — | управление серверным прогоном |

`<home>` — рабочий каталог прогона EX MCU (по умолчанию `%USERPROFILE%\z50-ghidra`),
`<toolchain>` — каталог тулчейна (`toolchain\reverse` внутри репозитория либо переменная
`Z50_REVERSE`).

**Размеры и SHA-256 скачанных архивов не записаны**: журнал `fetch.log` содержит только
адреса, а архивы удаляются скриптом после распаковки. Перед повторной установкой сверяйте
контрольные суммы на страницах релизов (Ghidra публикует SHA-256 в описании релиза,
Adoptium отдаёт файл контрольной суммы рядом с архивом).

### 1.2 Скрипты установки

| Скрипт | Что делает |
|---|---|
| [scripts/fetch_ghidra.ps1](../scripts/fetch_ghidra.ps1) | Windows: качает Temurin JDK 25 (zip) и Ghidra 12.2 PUBLIC через API GitHub, распаковывает в `<dest>\jdk` и `<dest>\ghidra`; целевой каталог — параметр `-dest` (по умолчанию `toolchain\reverse` внутри репозитория). Не качает повторно, если каталоги существуют |
| [scripts/local/fetch.ps1](../scripts/local/fetch.ps1) | Вариант, которым ставилась машина прогона EX MCU (2026-11-30): то же самое плюс TLS 1.2, тихий прогресс и печать адреса ассета; каталог по умолчанию `%USERPROFILE%\z50-ghidra` |
| [scripts/server/run.sh](../scripts/server/run.sh) | Linux-сервер: тот же JDK (tar.gz) и Ghidra (адрес резолвит [`ghidra_url.py`](../scripts/server/ghidra_url.py)) в `/opt/z50` |

Сам Ghidra и JDK в репозиторий не входят — только рецепт установки.

### 1.3 Раскладка каталога прогона

| Где | Что |
|---|---|
| `<home>\ghidra\`, `<home>\jdk\` | установка |
| `<home>\proj\exm.gpr` + `<home>\proj\exm.rep\` | проект Ghidra (`analyzeHeadless <каталог проектов> <имя проекта>`); каталог проектов **должен существовать до запуска** |
| `<home>\out\functions.jsonl`, `<home>\out\c\<старшие 4 hex-цифры адреса>\` | выгрузка локального варианта `Z50FullExport.java` |
| `%USERPROFILE%\AppData\Roaming\ghidra\ghidra_12.2_PUBLIC\` | настройки и `application.log` Ghidra |
| `%USERPROFILE%\AppData\Local\ghidra\packed-db-cache` | кэш упакованных баз |

## 2. Рецепт A — EX MCU (Cortex-M4), локально, 2026-11-30

Образ: модуль EX MCU прошивки C2.60 (512 КиБ, Cortex-M4; SP=`0x20000C08`,
reset=`0x080002B5`, то есть вход `0x080002B4` в Thumb). Модуль известен под именем
`ex1630_021000.bi`; в прогоне использовался файл `ex1630.bi` размером 524 290 байт
(512 КиБ плюс 2 байта).

Командная строка полностью ([scripts/local/run.bat](../scripts/local/run.bat); описание
скриптов — в [scripts/local/README.ru.md](../scripts/local/README.ru.md)):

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

| Ключ | Смысл |
|---|---|
| `<home>\proj exm` | каталог проектов и имя проекта |
| `-loader BinaryLoader` | сырой двоичный файл без заголовков |
| `-loader-baseAddr 0x08000000` | база flash-памяти Cortex-M4 |
| `-processor ARM:LE:32:Cortex` | идентификатор языка, **с большой буквы**; в журнале `Using Language/Compiler: ARM:LE:32:Cortex:default`. Кроме того были доступны v4, v4t, v5, v5t, v6, v7, v8, v8-m, v8T |
| `-analysisTimeoutPerFile 1800` | предел автоанализа 30 минут на файл |
| `-scriptPath <home>` | каталог со скриптами (в репозитории это [`scripts/local/`](../scripts/local/)) |
| `-preScript SeedPre.java` | до анализа: дизассемблирует и объявляет функцией каждый Thumb-пролог `push {…,lr}` (полуслово `0xB5xx` либо `0x2DE9` с установленным битом 8 следующего полуслова) и обработчики векторной таблицы 0…7 (`vector_N`) |
| `-postScript Z50FullExport.java <home>\out 6` | после анализа: параллельная декомпиляция в 6 потоков, запись `functions.jsonl` и `c/` |

Что получилось (по `headless.log` и по выгрузке `index/functions-exm.jsonl`, её формат описан
в [INDEX-FORMAT.ru.md](../index/INDEX-FORMAT.ru.md)):

| Показатель | Значение |
|---|---|
| Затравка `SeedPre` | создано 874 функций |
| Автоанализ | **21 с** целиком (ARM Constant Reference Analyzer 5,2 с, Decompiler Switch Analysis 8,0 с, Stack 4,0 с); старт headless 5,9 с |
| Экспорт | **1664 функции**, 6 потоков, `GHIDRA_EXIT 0` |
| Декомпилировано | 1662; отказы — `FUN_08041b10` (180 байт) и `FUN_08041a9c` (830 байт) |
| Имена | 1601 `FUN_…`, 57 `thunk_…` (переходники к функциям в ОЗУ `0x2003xxxx`), 6 `vector_N` |
| Диапазон входов | `0x080001c4`…`0x08043064` |
| Каталоги `c/` | `0800` — 118, `0802` — 816, `0803` — 677, `0804` — 53 файла |

В журнале десятки предупреждений `pcode error … Unable to resolve constructor` и
`Could not follow disassembly flow into non-existing memory at 2003cb54` — это обращения
к коду и данным в ОЗУ (`0x2003xxxx`), которых в образе flash нет.

## 3. Рецепт B — главный модуль EG (ARMv7, база `0x10020000`)

Полный модуль — 47 052 функции — гонялся двумя способами.

### 3.1 Серверный прогон (2026-11-01)

```text
analyzeHeadless /opt/z50/projects <проект>
  -import <EG.bin> -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0x10020000
  -scriptPath /opt/z50/scripts [-noanalysis]
  -preScript Z50FullSeed.java <work> <entries.tsv>
  -postScript Z50FullExport.java <work> <threads>
  -analysisTimeoutPerFile 86400 -max-cpu <nproc> -log headless.log -scriptlog script.log
```

`bash run.sh <EG.bin> [threads] [full|quick]` собирает её сам: `full` — с автоанализом,
`quick` — с `-noanalysis` (только импорт, затравка и экспорт). Куча задаётся переменной
`GHIDRA_HEADLESS_MAXMEM` (на сервере 128G), потоки по умолчанию `nproc − 8`.
Подробности и результаты — в [server-run.ru.md](server-run.ru.md).

### 3.2 Локальный типизированный переэкспорт (2026-11-07…11-11)

Скрипт [scripts/reexport_typed.py](../scripts/reexport_typed.py) делает то же самое на
рабочей машине, но с типами, именами и согласованием сигнатур. Он сам строит затравки и
вызывает Ghidra дважды:

```text
analyzeHeadless.bat <work>\projects z50typed
  -import <z50-eg-stock.bin> -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0x10020000
  -preScript Z50FullSeed.java <work> <work>\entries.fixed.tsv <build>\arm_entries.txt
  -preScript Z50TypeSeed.java <build>\type_seed.json
  -preScript Z50ParamIdOn.java
  -scriptPath scripts/local

analyzeHeadless.bat <work>\projects z50typed -process z50-eg-stock.bin -noanalysis
  [-postScript Z50VarArgs.java <build>\varargs.tsv]
  -postScript Z50FullExport.java <work>\export <threads>
  -scriptPath scripts/local
```

| Этап | Что делает |
|---|---|
| [`eg_atlas.py`](../scripts/eg_atlas.py) → `make_entries.py` | список Thumb-входов атласа (`entries.tsv`: адрес, пролог, число вызывающих, метка модуля) |
| `fix_entries.py` | находит входы, скомпилированные в ARM (`push {…,lr}` = `E92Dxxxx`), → `build/arm_entries.txt` |
| [`gen_type_seed.py`](../scripts/gen_type_seed.py) | `type_seed.json`: имена, сигнатуры `tk_*`, структуры, ARM-входы; попутно `firmware/include/tk_defs.h` |
| `Z50FullSeed.java` (вариант из [`scripts/local/`](../scripts/local/), с третьим аргументом) | блоки scatter-ОЗУ; ARM-входы разбирает в ARM-режиме **до** Thumb-входов; Thumb-входы атласа внутри ARM-кода пропускает |
| [`Z50TypeSeed.java`](../scripts/local/Z50TypeSeed.java) | имена и типы до анализа |
| [`Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java) | включает анализатор Decompiler Parameter ID |
| [`Z50VarArgs.java`](../scripts/local/Z50VarArgs.java) | помечает функции printf-типа как variadic |
| `Z50FullExport.java` (локальный вариант) | параллельная декомпиляция |

Окружение: `JAVA_HOME`, `PATH`, `GHIDRA_HEADLESS_MAXMEM=13G`, `TEMP`/`TMP` и
`GHIDRA_HEADLESS_JAVA_OPTIONS` (`-Dapplication.cachedir`, `-Dapplication.settingsdir`,
`-Djava.io.tmpdir`) — всё в `<work>` (`Z50_GHIDRA_WORK`, по умолчанию
`%USERPROFILE%\z50-ghidra\typed`), то есть на локальном диске.

Замеры (8 потоков, 19,7 ГБ ОЗУ): анализ ~50–65 минут, экспорт ~40–60 минут. Первый
типизированный прогон (2026-11-07, без Parameter ID): анализ 616 с, затравка 31 327
входов → 31 160 функций, экспорт 47 065 функций, импорт в дерево 427,9 с (125 модулей).
Прогон run2: анализ 3014 с, из них Decompiler Parameter ID 2034 с. Прогон run3b: анализ
3990 с, экспорт 47 791 функции. Полная история — в архивной записке
[typing-b1.ru.md](references/typing-b1.ru.md).

## 4. Рецепт C — сопроцессор ARM926 (база `0xc1000000`), 2026-11-09

Блоб `0x119ec030…0x11c32ef0` образа EG (длина — слово по `0x11c32ef0`, `0x246ec0`) —
прошивка второго процессора ARM926EJ-S, линкованная под `0xc1000000`; главный CPU только
копирует его задачей `0x102f9874` [STATIC]. Поэтому блоб разбирается отдельной программой
Ghidра по своим адресам.

```text
prep_arm926.py <stock.bin> <entries.tsv> <work>      -> arm926.bin, arm.txt, thumb.txt, varargs.tsv

analyzeHeadless.bat <work>\project-v8 z50arm926v8
  -import <work>\arm926.bin -processor ARM:LE:32:v7 -cspec default
  -loader BinaryLoader -loader-baseAddr 0xc1000000
  -scriptPath scripts/local
  -preScript Z50Arm926Seed.java <work> <work>\thumb.txt <work>\arm.txt
  -preScript Z50ParamIdOn.java
  -postScript Z50VarArgs.java <work>\varargs.tsv
  -postScript Z50FullExport.java <work>\export-v8 8
  -log <work>\headless-v8.log -scriptlog <work>\script-v8.log
```

Командная строка целиком — [scripts/local/run_arm926_ghidra.cmd](../scripts/local/run_arm926_ghidra.cmd)
(`GHIDRA_HEADLESS_MAXMEM=12G`, 8 потоков, JDK `25.0.5+8`). Входы пересчитываются в адреса
ARM926 по формуле `link = addr − 0x119ec030 + 0xc1000000`; ARM-входы (векторы и прологи
`E92D`) разбираются первыми. Дерево строится командой
`import_ghidra.py --target arm926 --export-dir <work>\export-v8`. Время прогона не записано.

## 5. Типовые ошибки, уже набитые шишками

1. `cortex` в `-processor` маленькими буквами отклоняется; только `ARM:LE:32:Cortex`.
2. Каталог проектов должен существовать до запуска — `analyzeHeadless` его не создаёт.
3. Куча анализа по умолчанию 2 ГБ → зацикливание сборки мусора на 47 тыс. функций.
   `analyzeHeadless` игнорирует `MAXMEM`; помогает только `GHIDRA_HEADLESS_MAXMEM`.
4. Ghidra 12.2 требует JDK 25 (`application.java.min=25`).
5. На арендованной машине порты 8080 (Jupyter) и 9119 (сервис хостера) заняты — страница
   статуса поднята на 1111.
6. Проект, кэш и временные файлы Ghidra должны лежать на локальном диске вне сетевых
   папок и вне `AppData`: из упакованного приложения (MSIX) запись в `AppData`
   виртуализируется, и OSGi Felix падает с «The data file must be inside the data dir».
7. Ghidra возвращает 0 даже при ошибке скрипта и бывает 1 при успешном экспорте —
   успех определяется по маркерам в журнале (`export done:`, `Import succeeded`).
8. Режим T (Thumb/ARM) нельзя сменить после дизассемблирования: `ContextChangeException`
   глотается, и вход остаётся в прежнем режиме. Поэтому ARM-входы сеются до Thumb-входов.
9. Без анализатора Decompiler Parameter ID число аргументов функции в определении и в
   местах вызова расходилось — около трёх четвертей ошибок компиляции дерева.
10. Для ARM926 язык `ARM:LE:32:v5t` зависает на грузе Thumb-2 (BCM43455); используется v7.
11. Линейный дизассемблер показывает литеральные пулы как инструкции — при сверке с
    декомпилятом такие участки исключаются (пример: +0x2E…+0x37 в Z50 `0x102AAC10`).
12. Сканы по образу — в обоих порядках полуслов (см. [how-it-was-found.ru.md](how-it-was-found.ru.md), §5.3).

## Связанные документы

[pipeline.ru.md](pipeline.ru.md) · [server-run.ru.md](server-run.ru.md) ·
[dependencies.ru.md](dependencies.ru.md) · [how-it-was-found.ru.md](how-it-was-found.ru.md) ·
[typing-b1.ru.md](references/typing-b1.ru.md) · [ghidra-server.ru.md](references/ghidra-server.ru.md)

## Первоисточники

workspace: C:\tmp\z50-ghidra\ (только локально) (fetch.ps1, fetch.log, run.bat, headless.log, jdk\release, ghidra\Ghidra\application.properties), 2026-11-30
workspace: [`firewere\tools\reexport_typed.py`](../scripts/reexport_typed.py), [`firewere\tools\ghidra-server\Z50ParamIdOn.java`](../scripts/local/Z50ParamIdOn.java), [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), 2026-11-07…2026-11-11
workspace: [`firewere\tools\arm926\run_arm926_ghidra.cmd`](../scripts/local/run_arm926_ghidra.cmd), [`firewere\tools\arm926\prep_arm926.py`](../scripts/local/prep_arm926.py), 2026-11-09
workspace: [`git\src\tools\ghidra-server\run.sh`](../scripts/server/run.sh), [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
