# ОС внутри EG: SMP T-Kernel, правило «−6», сервисы и старт

[English version](tkernel-os.md)

Из чего состоит операционная система модуля EG Z50 C2.60, как это было доказано и как
этим пользоваться. Первоисточники: [`firewere/docs/TKERNEL-Z50-SVC-MAP-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL-Z50-SVC-MAP-RU.md) (полная
карта svc), [`TKERNEL2-MANUAL-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL2-MANUAL-RU.md) (руководство), `tools/tk_svc_map.py` (генератор,
в рабочей среде); таблицы — [`symbols/tkernel/` в соседнем репозитории
z50-ghidra](../z50-ghidra/symbols/tkernel/).

Метки доказательности в этом документе: **[CAM]** — подтверждено на камере,
**[STATIC]** — из байт образа / декомпилированного C, **[STATIC/QEMU]** — вывод из байт,
исполнение проверено в QEMU, **[HYP]** — гипотеза.

## 1. Что за ОС: SMP T-Kernel (доказано спецификацией)

Ядро — **SMP T-Kernel** линии 1.00.01 (спецификация TEF021-S002, текст лежит в
`firewere/third_party/tron_forum/`), дополненное частью API T-Kernel 2.0 (`_u`-функции).
Вероятный коммерческий поставщик — eSOL eT-Kernel Multi-Core Edition [HYP].

Ключевые доказательства (по стоковому образу + камере):

| Наблюдение в Z50 | SMP T-Kernel (TEF021-S002) | T-Kernel 2.0 |
|---|---|---|
| `T_CTSK`: после `resid` (+0x24) два слова, имя на +0x30 | `domid; assprc; oname[8]` → +0x28/+0x2c/+0x30 ✔ | `dsname[8]` на +0x28 ✘ |
| `tskatr \|= 0x20000`, слово +0x2c = 1 или 2 (хелпер `0x10172c6a`) | `TA_ASSPRC=0x20000`, маска процессоров ✔ | нет ✘ |
| атрибут 0x40 + уникальное имя | `TA_ONAME=0x40` «повтор → ошибка» ✔ | `TA_DSNAME` (повторы ок) ✘ |
| ошибка `0xffbb0000` при повторе имени (S26, [CAM]) | `E_ONAME = ERCD(-69,0) = 0xffbb0000` ✔ | кода −69 нет ✘ |
| функции `_u`, `td_*_u` | нет | есть |

Полезные коды ошибок SMP: `E_DOMAIN −68 (0xffbc0000)`, `E_DACV −70 (0xffba0000)`,
`E_IPC −71..−73`. Встретив их в дампах — читать как SMP.

## 2. Правило «−6» в нумерации syscall'ов (главная ловушка)

Обёртки syscall'ов — ARM-функции вида `ip = 0x80NNAA00` (NN = fn, AA = argc), затем
`svc #6`. Нумерация Z50 **не** совпадает с официальной T-Kernel 2.0:

```text
fn(Z50) = fn(T-Kernel 2.0) − 6     для fn(Z50) ≥ 0x1b
fn(Z50) = fn(T-Kernel 2.0)          для fn(Z50) ≤ 0x0d
```

Между 0x0e и 0x1a вырезано шесть номеров — блок исключений задач
(`tk_def_tex…tk_ref_tex`); всё выше съехало на 6 позиций. Из 62 обёрток `svc #6` в
дереве 46 изначально носили чужие имена (исправлено 2026-11-10 скриптом
`name_tkernel_svcs.py`; результат —
[`symbols/tkernel/z50-svc.json`](../z50-ghidra/symbols/tkernel/z50-svc.json)).

Четыре независимых доказательства:
1. **argc [STATIC]**: у 50/50 «сдвинутых» обёрток байт argc совпадает с fn+6 и у 20 из них
   расходится с fn (пример: `0x80300500` — пять аргументов = `tk_wai_flg`, а не
   `tk_unl_mtx`).
2. **Алфавит линковки [STATIC]**: обёртки лежат в порядке имён (так кладёт `libsvc`);
   правило −6 делает порядок идеальным на всех трёх группах.
3. **Клей [STATIC]**: `nk_evf_set` зовёт `tk_set_flg`; `nk_evf_twait_or` передаёт 5 аргументов
   в `tk_wai_flg`; клей с инвертированной маской = `tk_clr_flg`.
4. **Камера [CAM]**: S27 — задержка задачи через `0x10036094` (`0x80520100` = `tk_dly_tsk`
   по правилу −6, а не `tk_get_mpf`).

Практика: свои задачи/патчи зовут ОС через обёртки обычным `blx` (AAPCS). Шпаргалка
адресов (обёртки — ARM-код):

| нужно | обёртки |
|---|---|
| задача | `tk_cre_tsk 0x10035fdc` · `tk_sta_tsk 0x10036444` · `tk_del_tsk 0x10036048` · `tk_dly_tsk 0x10036094` |
| флаги событий | `tk_cre_flg 0x10035f04` · `tk_set_flg 0x10036338` · `tk_clr_flg 0x10035e98` · `tk_wai_flg 0x10036504` |
| семафоры/мьютексы | `tk_cre_sem 0x10035fb8` · `tk_sig_sem 0x10036384` · `tk_wai_sem 0x1003652c` · `tk_cre_mtx 0x10035f94` · `tk_loc_mtx 0x100361e8` · `tk_unl_mtx 0x100364e0` |
| прерывания | `tk_def_int 0x10036000` (40 761 вызов за бут) |
| отладка DS | `td_lst_tsk 0x10035c94` · `td_get_reg 0x10035b28` · `td_hok_svc 0x10035b74` · `td_hok_dsp 0x10035b40` · `td_hok_int 0x10035b5c` (svc #9) |

Кэш через расширенный SVC: `seg_svc_010a(addr, len, mode, 2)` = `0x10035aac`
(mode 1=FLUSH / 2=INVALIDATE), `seg_svc_010b(mode, 2)` = весь кэш `0x10035ad4`.
`tk_ret_int` (svc #7) — выход из ASM-обработчиков. В EG нет `svc #8/#10/#11`:
диспетчеризация и исключения задач — только внутри ядра.

## 3. Сервисы EG: регистратор и PTP-таблица

- Регистратор сервисов `0x102f8904`, селектор групп `0x102f8a18`; **группа 2 = таблица
  PTP-операций `0x11387fe0`** [STATIC/QEMU] — это то, через что работает USB-канал
  ([`docs/usb-debugging.ru.md`](usb-debugging.ru.md) §1).
- Задачи и прерывания старта — data-driven таблица в [`firewere/docs/BOOT-SEQUENCE.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/BOOT-SEQUENCE.md)
  (tk_cre_tsk/tk_sta_tsk сайты; ~70 INTID регистраций tk_def_int; известные INTID:
  87/92 SDES, 99 RAW-пачки, 106 завершение кодера, 132/133 блок 0x2016).

## 4. Старт EG и окружение CPU

Вход `0x10020000` → `0x1002BC88` ([STATIC], детали —
[ZF-STAGE8-CPU-ASICS-DRIVER.ru.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md)):

- SCTLR/MMU/кэши через CP15 (`0x1002BCC4…0x1002BD18`); ACTLR: `orr #0x40; bic #0x6000`
  (`0x1002BCE0–E8`) — **сток сбрасывает L1-префетч** (TRM reset L1PCTL=3; под Linux
  ACTLR=0x6040, префетч включён);
- векторы через VBAR `0x1002BD20–28`; MPIDR → номер ядра; отдельные стеки с шагом
  `0x4000`; непервичное ядро ждёт WFE (`0x1002BF90`);
- `CNTFRQ = 48 000 000` (литерал `0x10020170`) — частота таймера, **не** CPU;
- CBAR читается в `0x10020324/334`, интерфейсы GIC +0x1000/+0x2000 (CBAR=0x04300000
  на живой камере [CAM]);
- RAM-копия firmware: первые 7 МБ исполняются из 0xCC400000; RAM 2 ГиБ на
  0x80000000–0xFFFFFFFF.

## 5. Отладочные возможности, уже встроенные в сток

- **35 обёрток T-Kernel/DS** (`svc #9`, `0x10035af8–0x10035e30`): `td_lst_*`, `td_ref_*`,
  `td_get_reg`, `td_hok_svc/dsp/int` — обёртки есть; реализация стороны ядра проверяется
  вызовом (`E_RSFN`/`E_NOSPT`, если нет).
- **T-Monitor** (`svc #4`, `0x10052180–0x100521bc`): `tm_monitor`, `tm_putchar`,
  `tm_putstring`, `tm_exit`. Пара «putstring → exit» — останов по фатальной ошибке
  (`0x10038a14`).
- **console_out** (CONSIO, `0x100521d0`) + консольная задача ядра
  (`0x1003a80c/910/9a4/a70`): mailbox `tk_snd_mbf`/`tk_rcv_mbf`, при смерти задачи —
  посимвольно `tm_putchar`. Куда уходит вывод на Z50 — не проверено.
- **`_GetKernelCommonArea`** (`0x10052efc`) — общая область ядра.

## 6. Как это было найдено (методика)

1. Скан **всех ARM-инструкций `svc #N`** в стоковом образе (108 сайтов, вся область
   ядра `0x10035a00–0x10053000`) + разбор кода из литерала `ldr ip,[pc,#..]`.
2. Сверка с официальными заголовками `tkernel_2/include` (tkfncd.h и др. — лежат в
   рабочей среде `firewere/third_party/tkernel_2/`; копия заголовков + карта —
   [`symbols/tkernel/`](../z50-ghidra/symbols/tkernel) в z50-ghidra).
3. Обнаружение правила −6 по argc-байту, алфавиту линковки и клеям; закрепление
   камерой (S26/S27).
4. Генератор `tk_svc_map.py` пересобирает таблицы из образа перезапускаемо; переименование
   слоя ядра в дереве декомпилята — `name_tkernel_svcs.py`, сигнатуры — `gen_type_seed.py`
   (109 сигнатур; ARM-входы добавлены в seed, чтобы Ghidra не теряла обёртки).

## 7. Приложения на T-Kernel (кратко)

Приложение = задача (`NKAAPP`, приоритет 0x26, стек 16 КБ), создаваемая загрузчиком NKA1
через `tk_cre_tsk`/`tk_sta_tsk`; файл читается с SD штатным file-API (`0x102e37b8`,
режим открытия 0) [CAM]; кэш после копирования — обязателен (`cache_clean_invalidate`).
Полная документация платформы приложений — соседний репозиторий **z50-apps-menu**.

## Связанные документы

[how-it-was-found.ru.md — в z50-ghidra](../z50-ghidra/docs/how-it-was-found.ru.md) ·
[usb-debugging.ru.md](usb-debugging.ru.md) ·
[ZF-STAGE8-CPU-ASICS-DRIVER.ru.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.ru.md)
