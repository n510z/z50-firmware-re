# Таблицы-доказательства: что в них записано и что из них следует

[English version](evidence-tables.md)

Путеводитель по папке [`evidence/`](../evidence/README.ru.md) — небольшим текстовым
таблицам, которыми подкреплены утверждения этого репозитория. Каждая таблица —
результат работы нашего скрипта над расшифрованным образом прошивки (или журнал
выполнения кода в Unicorn); здесь объясняется, что показывает каждое семейство таблиц,
с короткими выдержками, и на какие документы репозитория они опираются. Образы
прошивки в репозиторий не входят, поэтому все адреса ниже — это адреса из байтов
образа EG Z50 C2.60 (или вторичного образа ARM926 внутри него), а не ссылки на файлы.

Метки, используемые в этом документе и в [`evidence/`](../evidence/README.ru.md):
**[STATIC]** — из байтов образа / дизассемблировки, не исполнялось; **[UNI]** — код
исполнялся в Unicorn; **[SDK]** — вторая сторона сопоставления, публичные исходники
SDK Socionext m10v. Полная легенда репозитория — в [корневом README](../README.ru.md).

## 1. Таблицы имён прерываний (IRQ)

Файлы: `irq-name-table-z50-z6-z30.txt`, `irq-name-table-z8-expeed7.txt`.

Внутри payload'ов прошивок лежит таблица соответствия номеров GIC-прерываний и имён
узлов SoC. Мы извлекли её из трёх EXPEED 6 образов (Z50, Z6, Z30) и из одного EXPEED 7
(Z8). Выдержка (все три EXPEED 6 таблицы совпадают построчно):

```text
8:A926_COM_RX
9:A926_COM_TX
17:IPCU_0
...
78:H264
97:GEVG_GP
```

Что из этого следует [STATIC]:

- interrupt-карта EXPEED 6 одинакова у Z50/Z6/Z30 — это одно поколение SoC;
- в таблице есть ядро `A926` (вторичное, см. §3), IPCU (межпроцессорные прерывания),
  `H264`, `GEVG_*` (графика), `JPEG_*`, USB, SD, HDMI — полный перечень периферии,
  который согласуется с драйверами, известными из
  [tkernel-os.ru.md](tkernel-os.ru.md) (регистрации `tk_def_int`);
- таблица Z8 — другая: `W521C` (кодек), `PRORES`, `PERSUIT_*`, `XM6_*` — несовместимое
  поколение, поэтому перенос кода «Z8 → Z50» по interrupt-номерам невозможен
  (см. [container-format.ru.md](container-format.ru.md) §3 про новую упаковку).

Скрипт [`compare_irq_mb86s7x.py`](../tools/evidence-tools/README.ru.md) сверяет эти
номера с публичным DTS семейства MB86S70/73 (LKML): способ нумерации
«SPI N → GIC 32+N» совпадает. Это сравнение с внешним публичным источником, не с
документацией Nikon.

## 2. Старт главного CPU: CP15 и boot-последовательность

Файлы: `cp15-register-reads.txt`, `z50-cp15-boot-disasm.txt`, `z50-boot-sequence.txt`.

Статический скан находит десятки чтений системных регистров CP15 ещё до ядра ОС:

```text
ARM-mode MRC p15: MPIDR(0, 0, 0, 5):745, SCTLR(0, 1, 0, 0):6, ACTLR(0, 1, 0, 1):1,
CPACR(0, 1, 0, 2):2, TTBR0(0, 2, 0, 0):1, CNTFRQ(0, 14, 0, 0):1, ...
```

А разбор входа `0x10020000` показывает классический старт ARM без загрузчика:

```text
1002bc88 mov r0, #0            ; обнуление регистров
1002bcc4 mrc p15, #0, r0, c1, c0, #0   ; SCTLR: отключить MMU/кэши
1002bd20 ldr r0, [pc, #0x2a0]
1002bd24 mcr p15, #0, r0, c12, c0, #0  ; VBAR
1002bd2c mrc p15, #0, r0, c0, c0, #5   ; MPIDR → номер ядра
1002bf98 wfe                    ; непервичные ядра ждут
```

Что из этого следует [STATIC]: подробности и выводы (стеки по номеру ядра, WFE,
CNTFRQ=48 МГц, CBAR) разобраны в [tkernel-os.ru.md](tkernel-os.ru.md) §4 и
[ZF-STAGE8-CPU-ASICS-DRIVER.ru.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md);
таблицы здесь — первичные байтовые свидетельства тех утверждений. Скрипт
`dump_sysconf.py` дополнительно печатает текстовую таблицу SYSCONF T-Kernel
(`TSysPrNum`/`TKerPrNum` — числа процессоров) по адресу 0x10552080.

## 3. Вторичное ядро ARM926: IPCU и Bluetooth-стек

Файлы: `arm926-ipcu-handlers.txt`, `arm926-ipcu-command-map.txt`,
`z50-arm926-cam-codes.txt`, `z50-arm926-bt-adr-xrefs.txt`,
`z50-arm926-bt-string-xrefs.txt`.

Внутри модуля EG живёт второй образ — ядро ARM926 (откуда и куда он копируется —
[container-format.ru.md](container-format.ru.md) §4). Его код — законченный
Bluetooth-стек: строки `SPP_Open`, `Pairing OK`, `PSM Registered %04x.` и версия чипа

```text
BCM4345C0_003.001.025.0187.0364   str 0xc110cf94  literal@ 0xc10d8d1c
```

говорят о связке с BT/Wi-Fi чипом Broadcom/Cypress семейства BCM4345C0 [STATIC].

Общение с главным CPU идёт через IPCU (почтовые ящики). Диспетчер команд —
`0xc1018db8`, таблица 115 обработчиков — `0xc123fdb4`. Мы исполнили каждый обработчик
в Unicorn и записали, что он рассылает [UNI]:

```text
[  0] c1018e46 grp=1 code=0x02 ... | CAM_INIT_ACCEPT
[ 10] c1018eb2 grp=1 code=0x0c ... | CAM_SETPIN_ACCEPT
[ 85] c1019306 no post (n=20000 pc=00009af0 )
```

61 из 115 обработчиков вернули ответ-«accept» в обвязке; остальные зафиксированы как
«no post» (с числом исполненных инструкций и конечным pc; часть — падения
`UC_ERR_EXCEPTION`, это пределы обвязки, а не прошивки). Полная расшифровка имён
команд — функция `0xc1091508` (исполнена в Unicorn):

```text
0x1000  CAM_INIT_ACCEPT
0x1100  CAM_SPPOPEN_ACCEPT
0x2100  CAM_GATTCCONNECT_ACCEPT
0x4005  CAM_PAIRING_COMPLETE
```

Смысл семейств: `0x1xxx` — классический BT (SPP, FTP), `0x2xxx` — BLE, `0x4xxx/0x5xxx`
— события. Имена `CAM_*` — это исследовательские аннотации из самой прошивки, не
документация Nikon.

## 4. Мост EG ↔ ARM926: каналы IPCU 2 и 6

Файлы: `z50-eg-arm926-ch2-callers.txt`, `z50-eg-bt-wrapper-callers.txt`,
`z50-eg-bt-wrappers-ch6.txt`, `z50-eg-bt-event-handlers.txt`.

На стороне EG найдены обёртки отправки команд в ARM926. Обёртка канала 2
(`0x1030cc1c` → `0x1030b402`) вызывается 114 раз с номером команды в `r0`;
для каждой команды таблица даёт обёртку и её вызывающего:

```text
cmd   0 INIT                 wrapper 1030bf3a callers: 102fa35a(in 102fa344)
cmd  14 INQUIRY              wrapper 1030c0b8 callers: 102fa51e(in 102fa4e8)
```

Канал 6 — второй набор (22 обёртки, команды 0x00–0x15, шапка файла называет его
«Bluetooth CAM API»). События от BT-стека регистрируются в EG регистратором
`0x102fa2ca`:

```text
102e6b66 code=0x4000 CAM_ACCESS_COMPLETE handler=0x102e6a8b
102e6ba2 code=0x4100 CAM_SPP_CONNECT       handler=0x102e6a23
102e4970 code=0x5100 CAM_GATT_CONNECT      handler=0x102e484f
```

Что из этого следует [STATIC]: реализация «удалённого управления по Bluetooth»
живёт в двух местах — стек в ARM926 и обработчики в EG; пары «канал/команда/обработчик»
дают полную карту этого тракта. К живой камере эти таблицы напрямую не привязаны:
исполнение — Unicorn, не камера.

## 5. Графика: таблицы входов EGL и OpenVG

Файлы: `z50-egl-entry-table.txt`, `z50-openvg-egl-entry-table.txt`.

В образе EG лежат готовые таблицы «имя → функция» (41 вход EGL и 111 входов
OpenVG/VGU), т.е. графический стек собран с полными EGL/OpenVG-интерфейсами
и расширениями вендора `DMP`/`DMPX`:

```text
0x11d0e300  0x10510139  eglGetError
0x11d0e340  0x105116b1  eglCreateWindowSurface
0x11d0e440  0x1051422d  eglCreateWindowSurfacePointerDMPX
0x11d0ea60  0x104e32b1  vgImageSubDataYUVsemiplanarDMP
```

Что из этого следует [STATIC]: приложение на камере может получить EGL-поверхность
и рисовать через OpenVG; расширения `DMPX` работают с указателями буферов напрямую
(минуя копии) — это согласуется с пайплайном модулей
[module-pipeline.ru.md](module-pipeline.ru.md) (функции EG вызываются напрямую из
задач T-Kernel). Точное соответствие суффикса `DMP` конкретному вендору IP здесь не
утверждается. Адреса и имена можно проверить по индексу декомпилята `index/INDEX.csv`
в соседнем репозитории [z50-ghidra](../z50-ghidra/README.ru.md); методика поиска —
[how-it-was-found.ru.md](../z50-ghidra/docs/how-it-was-found.ru.md).

## 6. Общие идентификаторы с SDK Socionext m10v

Файл: `m10v-sdk-vs-z50-common-identifiers.txt`.

Строки и имена из образа Z50 сопоставлены с публичным деревом SDK
`target\cpu_tkernel\` (Socionext m10v / MILLBEAGLE):

```text
Copyright        1547  include\mptk_cfg_label.h
TKerPrNum           2  config\kernel_cfg.c
SD0_Card_Init       2  ...\media_driver\include\sd0_driver_info.h
```

Что из этого следует [STATIC]+[SDK]: сотни общих идентификаторов (конфигурационные
символы T-Kernel `TMax*`/`TSys*`, имена SD-драйвера `SD0_*`, MTP/PictBridge-имена)
подтверждают, что базовая прошивка собрана из того же семейства кодов, что и публичный
SDK — это независимая опора для [tkernel-os.ru.md](tkernel-os.ru.md) §1 (T-Kernel
внутри EG) и для чтения структур в [usb-debugging.ru.md](usb-debugging.ru.md).
Таблица — список совпадений, не утверждение о лицензировании.

## Чего эти таблицы не доказывают

- Все таблицы, кроме журналов IPCU, — статика [STATIC]: они показывают, что код
  и данные присутствуют в образе, но не то, что путь выполняется на камере.
- Журналы Unicorn [UNI] — исполнение в модели со стабами, не на железе.
- Ни одна строка этих таблиц не получена с физической камеры; живые измерения —
  отдельная работа ([usb-debugging.ru.md](usb-debugging.ru.md),
  [ZF-STAGE10-LIVE-USB.ru.md](references/ZF-STAGE10-LIVE-USB.ru.md)).

## Как воспроизвести

Скрипты и готовые команды — в
[`tools/evidence-tools/README.ru.md`](../tools/evidence-tools/README.ru.md); нужен
расшифрованный образ EG (как его получить —
[xor-and-keys.ru.md](xor-and-keys.ru.md)).

## Связанные документы

[tkernel-os.ru.md](tkernel-os.ru.md) · [container-format.ru.md](container-format.ru.md) ·
[module-pipeline.ru.md](module-pipeline.ru.md) · [usb-debugging.ru.md](usb-debugging.ru.md) ·
[xor-and-keys.ru.md](xor-and-keys.ru.md) ·
[evidence/README.ru.md](../evidence/README.ru.md) ·
[ZF-STAGE8-CPU-ASICS-DRIVER.ru.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md)

## Первоисточники

- workspace: [`mv10/evidence`](../mv10-workspace/evidence/) — оригиналы таблиц (ноябрь 2026);
- workspace: [`mv10/tools`](../mv10-workspace/tools/) — оригиналы скриптов;
- workspace: [Указатель документации Socionext](https://github.com/n510z/z50-open-gate/tree/main/collection/nikon-research-landscape/docs/socionext-docs) — публичные PDF/HTML
  (DTS MB86S70/73 из LKML, документы Socionext), использованные для сопоставления.
