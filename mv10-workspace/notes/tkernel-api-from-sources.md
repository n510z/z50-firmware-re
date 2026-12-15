# T-Kernel: API и устройство из локальных исходников

Дата сборки справочника: 2026-11-13. Все факты получены чтением файлов (Read/Grep/Glob), ничего не запускалось и не менялось.
Номера строк относятся к файлам на Z:\ в состоянии на момент чтения.

Условные обозначения:
- **SMP-SDK** = `Z:\proshivka\mv10\sources\m10v_ca7_rtos` (Socionext, SMP T-Kernel 1.00.01, Milbeaut M10V / Cortex-A7). Это наша платформа.
- **TK2** = `Z:\proshivka\mv10\sources\tkernel\tkernel_2` (T-Kernel 2.02.00, однопроцессорный, порт EM1-D512 / ARM). Полное ядро.
- **RPI** = `Z:\proshivka\mv10\sources\jr4qpv_rtk_kernel\tkernel_source` (порт TK2 на Raspberry Pi, BCM283x).

---

## 0. Состав источников и ключевые выводы

| Каталог | Что там реально | Статус |
|---|---|---|
| `m10v_ca7_rtos` | SDK прикладного уровня Socionext: заголовки `include/`, `config/`, `target/if_tkernel/`, `target/cpu_tkernel/` (драйверы/ISP/кодеки, ~2200 файлов) | Ядро в поставке отсутствует (см. ниже) |
| `tkernel\tkernel_2` | Полный исходник T-Kernel 2.02.00: ядро, SVC-стабы, драйверы, T-Monitor | Полный |
| `tkernel\t-kernel` | Только `tkernel_source/Documentation/` (дерево документации Linux, 22 .c / 7 .h / 3306 файлов вместе с .gitignore), к T-Kernel отношения не имеет | Не T-Kernel |
| `jr4qpv_rtk_kernel` | Порт TK2 на RPi (BCM283x) и RZ/T1, SH7760; README и `doc/rpi/porting_rpi_ja.md` | Полный, но ранний (2016-2020) |
| `tron-forum_tkernel_2` | Тот же TK2: `include/tk/syscall.h` побайтно совпадает с локальным | Дубликат |
| `tron-forum_mtkernel_3` | **μT-Kernel 3.0** (другая ОС, другой API: `T_CTSK` с полями `stksz` типа SZ, `dsname`, `bufptr`) | Не T-Kernel SMP |
| `tron-forum_t2ex` | T2EX (сеть, ФС, загрузка программ) | Только README просмотрен |
| `Ninals-GitHub_TRON` | `ReadMe.txt`, `hardware/`, `srcpkg/` | Только верхний уровень, не анализировался |

Главные выводы:

1. **В SMP-SDK нет исходников самого ядра.** `m10v_ca7_rtos/project/Makefile` линкует `../lib/libkernel.a` (строка 76 `OS_LIBS := ../$(ROOT_DIR)/lib/libkernel.a`), но в `lib/` лежат только `libcsupport.h`, `newlib_getreent.c`, `newlib_syscalls.c`, `newlib_syscalls_r.c`. Поэтому реализаций `tk_*`, SVC-стабов, `EnableInt`/GIC, `start_kernel`, `td_*` в нашем SDK не найдено. Для SMP есть только **заголовки** (прототипы, структуры, константы) и **пользовательский код** (usermain.c, interrupt_set.c, os_user_custom.c, драйверы таймера и UART).
2. Для понимания механики (SVC, вход в обработчик прерываний, диспетчер) нужно читать **TK2**, но учитывать, что SMP меняет часть API (T_CTSK, EnableInt с уровнем, assprc/domid).
3. В SMP-SDK **нет API устройств T-Kernel/SM** (`tk_def_dev`, `tk_opn_dev`, `GDefDevice`, `T_DDEV`). В `SYSCONF` есть `TMaxRegDev/TMaxOpnDev/TMaxReqDev/TDEvtMbfSz`, но сами функции в заголовках не объявлены. Драйверы Socionext (`fj/device_driver`, `fj/file_mng/media_driver`) работают через собственные API.
4. В SMP-SDK **нет T-Monitor** (нет каталога monitor, нет `tm_*` в заголовках/исходниках `target/if_tkernel`). Вывод символов сделан прямо через UART (`target/if_tkernel/putc.S`).
5. Имена ключей SYSCONF **различаются** между поколениями: в SMP `TRealMemEnd`, в TK2 `RealMemEnd`; значения `TMaxTskId` 300 против 150.

---

## 1. Создание и запуск задачи

### 1.1 Структура T_CTSK (SMP)
Файл: `Z:\proshivka\mv10\sources\m10v_ca7_rtos\include\mptk_syscall.h`, строки 296-313 (дословно):

```c
typedef struct t_ctsk {
	VP	exinf;		/* Extended information */
	ATR	tskatr;		/* Task attribute */
	FP	task;		/* Task startup address */
	PRI	itskpri;	/* Priority at task startup */
	INT	stksz;		/* User stack size (byte) */
	INT	sstksz;		/* System stack size (byte) */
	VP	stkptr;		/* User stack pointer */
	VP	uatb;		/* Task space page table */
	INT	lsid;		/* Logical space ID */
	ID	resid;		/* Resource ID */
	ID	domid;		/* Domain ID */
	UW	assprc;		/* Assign processor */
	UB	oname[8];	/* Object name */
#if TA_GP
	VP	gp;		/* Global pointer (gp) */
#endif
} T_CTSK;
```

Поля SMP-версии, которых нет в TK2: `domid` (ID), `assprc` (UW), `oname[8]` (объектное имя вместо `dsname`).

### 1.2 Структура T_CTSK (TK2, для сравнения)
Файл: `Z:\proshivka\mv10\sources\tkernel\tkernel_2\include\tk\syscall.h`, строки 226-241:

```c
typedef struct t_ctsk {
	void	*exinf;		/* Extended information */
	ATR	tskatr;		/* Task attribute */
	FP	task;		/* Task startup address */
	PRI	itskpri;	/* Priority at task startup */
	INT	stksz;		/* User stack size (byte) */
	INT	sstksz;		/* System stack size (byte) */
	void	*stkptr;		/* User stack pointer */
	void	*uatb;		/* Task space page table */
	INT	lsid;		/* Logical space ID */
	ID	resid;		/* Resource ID */
	UB	dsname[8];	/* Object name */
#if TA_GP
	void	*gp;		/* Global pointer (gp) */
#endif
} T_CTSK;
```

### 1.3 Атрибуты (SMP, `mptk_syscall.h`)
| Константа | Значение | Строка |
|---|---|---|
| TA_ASM | 0x00000000 | 39 |
| TA_HLNG | 0x00000001 | 41 |
| TA_SSTKSZ | 0x00000002 | 43 |
| TA_USERSTACK | 0x00000004 | 44 |
| TA_TASKSPACE | 0x00000008 | 45 |
| TA_RESID | 0x00000010 | 46 |
| TA_DSNAME | 0x00000040 | 47 |
| TA_RNG0..TA_RNG3 | 0x000 / 0x100 / 0x200 / 0x300 | 49-52 |
| TA_COP0..TA_COP3 | 0x1000 / 0x2000 / 0x4000 / 0x8000 | 54-57 |
| TA_ASSPRC | 0x00020000 | 59 |
| TP_PRC1..TP_PRC32 | битовая маска 1<<(n-1) | 62-95 |
| TA_DOMID | 0x00010000 | 256 |
| TA_ONAME | 0x00000040 | 257 |
| PRC_SELF | 0 | 259 |
| TA_PRIVATE / TA_PROTECTED / TA_PUBLIC | 0x40000 / 0x80000 / 0 | 262-264 |
| TA_FPU | `TA_COP0` если определён ENABLE_NEON, иначе 0 | 268-275 |
| TSK_SELF | 0 | 35 |
| TPRI_INI / TPRI_RUN | 0 | 36-37 |

Примечание: в SMP-заголовке `TA_DSNAME` и `TA_ONAME` имеют одинаковое значение 0x40 и повторяются в нескольких блоках (это не ошибка компиляции, но означает, что одно и то же имя используется для разных смыслов).

Также TA_HLNG необходим, если обработчик/таск написан на C; без TA_HLNG ожидается ассемблер.

### 1.4 Реальный пример (SMP): таблица задач
Файл: `Z:\proshivka\mv10\sources\m10v_ca7_rtos\target\if_tkernel\tk_usercustom\src\usermain.c`
- строки 150-160: `typedef struct { INT idx; const CHAR* name; T_CTSK ctsk; } T_OS_USR_CTSK;` и `static const T_OS_USR_CTSK gOS_Tsk_Tbl[]` начинается со строки 158.
- строка 160 (пример записи, дословно):
  `{ TID_FS_RECEIVER_IDX, "FS_RECEIVER", { 0, (TA_FPU | TA_HLNG | TA_SSTKSZ | TA_RNG0 | TA_ASSPRC | TA_ONAME), (FP)&Fs_Receiver, PRI_FS_RECEIVER, 0, STK_TASK_FS_RECEIVER, NULL, NULL, 0, 0, 0, TP_PRC1, "FS_RECV" } },`
  Порядок инициализаторов соответствует полям T_CTSK: exinf, tskatr, task, itskpri, stksz=0, sstksz=STK_TASK_..., stkptr=NULL, uatb=NULL, lsid=0, resid=0, domid=0, assprc=TP_PRC1, oname.
- Создание: строки 1063-1086 (`tk_get_cfn(MPTK_CFG_TKERPRNUM, val, 1)` на 1063; цикл создания, копия в `wk_ctsk` на 1072-1076, вызов `id = tk_cre_tsk( (T_CTSK*)&wk_ctsk );` на 1076). Если `TKerPrNum == 1`, принудительно `wk_ctsk.assprc = TP_PRC1`.

### 1.5 Обёртка без обнуления структуры (замечание по безопасности)
Файл: `...\tk_usercustom\src\os_user_custom.c`, строки 64-78 (`OS_User_Acre_Tsk`): объявлен `T_CTSK ctsk;` без `memset`, заполняются только tskatr, exinf, task, itskpri, stksz, stkptr и (при D_OS_USER_KERNEL) assprc. Поля **sstksz, uatb, lsid, resid, domid, oname остаются неинициализированными**. Для своего кода: всегда `memset(&ctsk, 0, sizeof ctsk)` (как в TK2 sample: `MEMSET(&ctsk, 0, sizeof(ctsk));`, `TK2 kernel/sysmain/src/usermain.c`).

### 1.6 Минимальный пример из TK2 (эталон функций задач)
Файл: `Z:\proshivka\mv10\sources\tkernel\tkernel_2\kernel\sysmain\src\usermain.c`, строки 41-63 и 65-122.
Дословно (ключевые строки):
```c
LOCAL void test_tsk( INT stacd, void *exinf ) {
	...
	tk_dly_tsk(1000);
	...
	tk_wup_tsk(stacd);
	...
	tk_exd_tsk();
}
...
	MEMSET(&ctsk, 0, sizeof(ctsk));
	ctsk.tskatr = TA_HLNG | TA_RNG0;
	ctsk.task = test_tsk;
	ctsk.itskpri = 140;
	ctsk.stksz = 2 * 1024;
	ttskid = tk_cre_tsk(&ctsk);
	er = tk_sta_tsk(ttskid, tk_get_tid());
	...
	tk_slp_tsk(TMO_FEVR);
```
Тот же паттерн в TK2 `driver/tef_em1d/lowkbpd/src/main.c`, строки 44-57 (`kpCreTask`): `tk_cre_tsk` → `tk_sta_tsk(tskid, 0)` → при ошибке `tk_del_tsk`.

### 1.7 Прототипы (SMP, `mptk_syscall.h`)
| Функция | Прототип | Строка |
|---|---|---|
| tk_cre_tsk | `IMPORT ID tk_cre_tsk( T_CTSK *pk_ctsk );` | 746 |
| tk_del_tsk | `IMPORT ER tk_del_tsk( ID tskid );` | 747 |
| tk_sta_tsk | `IMPORT ER tk_sta_tsk( ID tskid, INT stacd );` | 748 |
| tk_ext_tsk | `IMPORT void tk_ext_tsk( void );` | 749 |
| tk_exd_tsk | `IMPORT void tk_exd_tsk( void );` | 750 |
| tk_ter_tsk | `IMPORT ER tk_ter_tsk( ID tskid );` | 751 |
| tk_slp_tsk | `IMPORT ER tk_slp_tsk( TMO tmout );` | 772 |
| tk_wup_tsk | `IMPORT ER tk_wup_tsk( ID tskid );` | 773 |
| tk_dly_tsk | `IMPORT ER tk_dly_tsk( RELTIM dlytim );` | 827 |
| tk_get_tid | `IMPORT ID tk_get_tid( void );` | 758 |
| tk_get_prc | `IMPORT ID tk_get_prc( void );` | 870 |

TMO/RELTIM: `Z:\...\include\mptk_typedef.h`: `TMO` = INT (строка 95), `RELTIM` = UINT (96). TMO_FEVR = -1 (строка 110 `mptk_typedef.h`, по TK2 `include/tk/typedef.h:56`); TMO_POL = 0.

Семантика `tk_sta_tsk(tskid, stacd)`: `stacd` попадает в `exinf`-параметр первой функции задачи (`void task(INT stacd, void *exinf)` в TK2 sample), в SMP-обёртке `OS_User_Sta_Tsk(taskid, stacd)` (`os_user_custom.c:86-89`).

Прототипы `tk_ext_tsk/tk_exd_tsk` и `tk_slp_tsk/tk_wup_tsk/tk_dly_tsk` в TK2 совпадают по сигнатуре: `include/tk/syscall.h:622-624, 652-653, 707`.

---

## 2. Синхронизация (семафоры, флаги, мьютексы, mailbox, буферы, пулы)

Все структуры `T_C*` (SMP, `mptk_syscall.h`); номера строк — закрывающие `} T_X;`.

| Объект | Создание (SMP) | Структура (SMP, строка `} T_..;`) | Основные вызовы (SMP) | TK2 создание |
|---|---|---|---|---|
| Семафор | `ID tk_cre_sem( T_CSEM *pk_csem );` (779) | T_CSEM: exinf, sematr, isemcnt, maxsem, domid, oname[8] (378) | tk_sig_sem(ID,INT) / tk_wai_sem(ID,INT cnt,TMO) (780-782) / tk_ref_sem / tk_del_sem | `tk_cre_sem(CONST T_CSEM*)` (`tk/syscall.h:659`) |
| Флаг событий | `ID tk_cre_flg( T_CFLG *pk_cflg );` (789) | T_CFLG: exinf, flgatr, iflgptn, domid, oname (418) | tk_set_flg / tk_clr_flg / tk_wai_flg(ID,UINT waiptn,UINT wfmode,UINT*,TMO) (793) | `tk_cre_flg` (669) |
| Мьютекс | `ID tk_cre_mtx( T_CMTX *pk_cmtx );` (784) | T_CMTX: exinf, mtxatr, ceilpri, domid, oname (398) | tk_loc_mtx(ID,TMO) (786) / tk_unl_mtx | `tk_cre_mtx` (664) |
| Mailbox | `ID tk_cre_mbx( T_CMBX* pk_cmbx );` (795) | T_CMBX: exinf, mbxatr, domid, oname (437); T_MSG (442), T_MSG_PRI (446) | tk_snd_mbx(ID,T_MSG*) (797) / tk_rcv_mbx(ID,T_MSG**,TMO) | `tk_cre_mbx` (675) |
| Буфер сообщений | `ID tk_cre_mbf( T_CMBF *pk_cmbf );` (800) | T_CMBF: exinf, mbfatr, bufsz, maxmsz, domid, oname (470) | tk_snd_mbf(ID,VP,INT,TMO) (802) / tk_rcv_mbf(ID,VP,TMO) (803) | `tk_cre_mbf` (680) |
| Rendezvous-порт | `ID tk_cre_por( T_CPOR *pk_cpor );` (805) | T_CPOR (494) | tk_cal_por / tk_acp_por / tk_fwd_por / tk_rpl_rdv | `tk_cre_por` (685) |
| Пул переменного размера | `ID tk_cre_mpl( T_CMPL *pk_cmpl );` (814) | T_CMPL: exinf, mplatr, mplsz, bufptr, domid, oname (529) | tk_get_mpl(ID,INT blksz,VP*,TMO) (816) / tk_rel_mpl | `tk_cre_mpl` (694) |
| Пул фикс. блоков | `ID tk_cre_mpf( T_CMPF *pk_cmpf );` (819) | T_CMPF: exinf, mpfatr, mpfcnt, blfsz, bufptr, domid, oname (553) | tk_get_mpf(ID,VP*,TMO) (821) / tk_rel_mpf | `tk_cre_mpf` (699) |

Замечание по TK2: в `T_CSEM`, `T_CFLG`, `T_CMBX`, `T_CMBF`, `T_CMPF`, `T_CMPL`, `T_CMTX` вместо `domid/oname` используется `UB dsname[8]` (`tk/syscall.h`, строки 323, 361, 379, 411, 488, 466, 342 — соответствующие `} T_X;`).

Реальные таблицы в SMP-SDK: `usermain.c` — `gOS_Sem_Tbl` (406), `gOS_Flag_Tbl` (641), `gOS_Mtx_Tbl` (803), `gOS_MemPool_Tbl` (816), `gOS_MemPoolFixed_Tbl` (842), `gOS_MailBox_Tbl` (871); создание в `OS_User_Ini`-цепочке: sem 981, flg 995, mtx 1009, mpl 1023, mpf 1037, mbx 1051.

Пример в TK2 (вызовы без таблиц): `driver/tef_em1d/lowkbpd/src/main.c`, строки 99-106: `tk_cre_mbf` (`cmbf.mbfatr = TA_TFIFO`, `bufsz`, `maxmsz`), `tk_cre_flg` (`cflg.flgatr = TA_WMUL`).

Константы ожидания (SMP `mptk_syscall.h`): TTW_SLP 0x1 (строка 105), TTW_DLY 0x2, TTW_SEM 0x4, TTW_FLG 0x8, TTW_MBX 0x40, TTW_MTX 0x80, TTW_SMBF 0x100, TTW_RMBF 0x200, TTW_CAL 0x400, TTW_ACP 0x800, TTW_RDV 0x1000, TTW_MPF 0x2000, TTW_MPL 0x4000, TTW_EV1..TTW_EV3 (до строки 120).

Атрибуты очереди ожидания: TA_TFIFO=0, TA_TPRI=1 (очередь FIFO или по приоритету), TA_NODISWAI=0x80 (SMP `mptk_syscall.h:180-...`).

---

## 3. Обработчики времени: циклические и тревожные

SMP (`mptk_syscall.h`):
- `T_CCYC` (567-579): `void *exinf`, `ATR cycatr`, `FP cychdr`, `RELTIM cyctim`, `RELTIM cycphs`, `ID domid`, `UW assprc`, `UB oname[8]`, [gp].
  Прототипы: `ID tk_cre_cyc( T_CCYC *pk_ccyc );` (828), `tk_sta_cyc(ID)` (830), `tk_stp_cyc`, `tk_del_cyc`, `tk_ref_cyc`.
  Флаги (`mptk_syscall.h`, блок «Cycle handler»): TA_STA 0x2 (строка 225, запуск при создании), TA_PHS 0x4 (226, сохранять фазу), TCYC_STP 0x00 (230), TCYC_STA 0x01 (231); TA_HLNG — в том же блоке.
- `T_CALM` (593-603): `void *exinf`, `ATR almatr`, `FP almhdr`, `ID domid`, `UW assprc`, `UB oname[8]`, [gp].
  Прототипы: `ID tk_cre_alm( T_CALM *pk_calm );` (833), `tk_sta_alm( ID almid, RELTIM almtim )` (835), `tk_stp_alm`, `tk_del_alm`, `tk_ref_alm`.

TK2 (`tk/syscall.h`): `T_CCYC` (502-512, поле `UB dsname[8]`), `T_CALM` (542-550). Прототипы `tk_cre_cyc` (708), `tk_cre_alm` (713).

Реальный пример обёртки cyc в SMP-SDK: `os_user_custom.c`, строки 620-650, функция с `ccyc.assprc = (UW)pk_ccyc->assprc;` под `#if D_OS_USER_KERNEL`.

Системное время: SMP `tk_set_tim(SYSTIM*)` (824), `tk_get_tim(SYSTIM*)` (825), `tk_get_otm`. TK2: `tk/syscall.h:704-705`.

Таймер тика в SMP-порте (см. раздел 4): `TTimPeriod` = 1 мс (SYSCONF).

---

## 4. Прерывания

### 4.1 API (SMP)
Файл `Z:\proshivka\mv10\sources\m10v_ca7_rtos\include\mptk_syslib_depend.h`:
- строка 53: `IMPORT void SetIntMode( INTVEC intvec, UINT mode );` с константами IM_LEVEL=0x00 (стр. 56), IM_EDGE=0x02 (57), IM_HI=0x00, IM_NN=0x00, IM_1N=0x01 (58-60).
- строка 75: `IMPORT void EnableInt( INTVEC intvec, INT level );` — `level` 0..15 (0 — наивысший, 15 — низший). Значение -1 — не менять уровень (комментарий «UPDATE: 4/19/2016»).
- строка 84 (UpdateIntLevel): `IMPORT void UpdateIntLevel( INTVEC intvec, INT level );`
- строка 90: `IMPORT void DisableInt( INTVEC intvec );`
- строка 96: `IMPORT void ClearInt( INTVEC intvec );`
- строка 103: `IMPORT BOOL CheckInt( INTVEC intvec );`
- строка 108: `IMPORT void EndOfInt( INTVEC intvec );`
- `typedef UINT INTVEC;` (в начале файла), `#define DINTNO(intvec) (intvec)` (строка 46).
- `DefineExceptionHandler( UINT excpno, FP excphdr, UINT index )` — тоже в этом файле.

Регистрация обработчика — `tk_def_int` (SMP `mptk_syscall.h:812`): `IMPORT ER tk_def_int( UINT dintno, T_DINT *pk_dint );`, `tk_ret_int` (813).

`T_DINT` (SMP, `mptk_syscall.h:510-517`):
```c
typedef struct t_dint {
	ATR	intatr;		/* Interrupt handler attribute */
	FP	inthdr;		/* Interrupt handler address */
	UW      assprc;		/* AssignProcessor */
#if TA_GP
	VP	gp;		/* Global pointer (gp) */
#endif
} T_DINT;
```

TK2 `T_DINT` (`tk/syscall.h:450-456`): только `intatr`, `inthdr`, [gp] — **нет assprc**. Прототип TK2: `IMPORT ER tk_def_int( UINT dintno, CONST T_DINT *pk_dint );` (`tk/syscall.h:692`).

### 4.2 Порт CA7 (SMP): GIC и таймер
Файл `Z:\proshivka\mv10\sources\m10v_ca7_rtos\target\if_tkernel\porting.h`:
- строка 67: `#define GIC_DIST_BASE (0x1D001000)`
- строка 68: `#define GIC_CPU_BASE (0x1D002000)`
- строка 70: `#define MAX_INTID 320`
- строки 75-80: TIMER_BASE 0x1E0000D0, TIMER_TMR +0x04, TIMER_TMRLR1 +0x08, TIMER_TMRLR2 +0x0C, `#define VECNO_TMR1 131`.

Таймер тика — `target/if_tkernel/tkdev_timer.c`:
- строка 41: `EXPORT void initialize_hw_timer( void )` — пишет напрямую в TIMER_BASE (`0x00000412`, `&= 0xFFFFFFF8`, TMRLR1 = `0x00001A5D` (строка 68, комментарий «6750 - 1: 1ms»), `|= 0x0B`). Это **активный** код.
- строки 76-103: блок `#if 0` (функция start_hw_timer) с `SetIntMode(VECNO_TMR1, IM_LEVEL)`, `define_inthdr(...)`, `EnableInt(VECNO_TMR1, TIMER_INTLEVEL)` — **не компилируется**, в SMP-порте настройка прерывания таймера выполняется ядром через `pi->timer_irq_id`.
- строка 116: `clear_hw_timer_interrupt` (сброс TIMER_BASE &= 0xFFFFFFFB), строка 129: `end_of_hw_timer_interrupt` (вызывает `OS_Task_Mointor()` при CO_TASK_MONITOR_ON).

`get_platform_interface` (`porting.c:172-186`) передаёт ядру: `gic_cpu_base_addr = GIC_CPU_BASE`, `gic_dist_base_addr = GIC_DIST_BASE`, `timer_irq_id = VECNO_TMR1`, `max_interrupt_source = MAX_INTID`, `lowmem_top`, `lowmem_limit`, указатель `usermain`.

### 4.3 Таблица прерываний приложения (SMP, пример использования)
Файл `...\tk_usercustom\src\interrupt_set.c`:
- строки 396-410: `typedef struct { UINT enable; UINT assprc; UINT trigger; UINT priority; } T_OS_USR_INTERRUPT_VER;` и `T_OS_USR_INTERRUPT { UINT dintno; T_DINT dint; ... tkernel_ver; linux_ver; tkernel_only; }`.
- строка 412: `static const T_OS_USR_INTERRUPT gOS_Int_Tbl[] = {...}`. Записи вида `{ 315,{ (TA_HLNG | TA_ASSPRC),(FP)BF_External_Ch32_Int}, {...}, ...}` (строка 1067).
- Таймер ch13 (VECNO 131) и др. заданы через `BF_Timer_Ch13_Int` (`target/cpu_tkernel/basefw/fj/system/src/interrupt.c:282`, в таблице по номеру INTID).
- Обработчики: макрос `DEF_INT_HANDLER_0(fn)` = `VOID fn(VOID) {}` и `DEF_INT_HANDLER_1(fn, body, arg)` с сохранением VFP-регистров (interrupt.c:530-532). Пример: `DEF_INT_HANDLER_1( BF_Timer_Ch2_Int, Dd_TMR32_Int_Handler, (2) )` (interrupt.c:959).
- Установка (interrupt_set.c:1089-1140, `Interrupt_Set_Enable`): читается `TKerPrNum` (1098), для каждой записи: `tk_def_int(dintno, &dint)` (1125), `OS_User_SetIntMode(dintno, trigger)` (1134-1139), `OS_User_EnableInt(dintno, priority)` (1146-1155). Значение `assprc == TP_PRC4` трактуется как «не назначать» (1108-1113).
- Перепривязка одного IRQ к конкретному ядру: `Interrupt_ReSet_Enable` (interrupt_set.c:1162-1177, `tk_def_int` на строке 1174): `dint.assprc = cpu_target; tk_def_int(...); OS_User_EnableInt(...)`.

Обёртки SMP-SDK (`os_user_custom.c`): `OS_User_EnableInt` 1387, `OS_User_DisableInt` 1392, `OS_User_EndOfInt` 1397, `OS_User_ClearInt` рядом с 1400-1405, `OS_User_SetIntMode` 1407; `tk_def_int` в обёртке — 939.

### 4.4 Как оформляется обработчик на C (TA_HLNG)
- В SMP: `T_DINT.intatr = TA_HLNG | TA_ASSPRC` (см. gOS_Int_Tbl), функция `VOID handler(VOID)` без аргументов; внутри обычно вызывается `ClearInt` в начале и `EndOfInt` в конце (см. комментарии в `tkdev_timer.c:108-115`: «clear at the beginning / end depending on hardware»).
- В TK2 (em1d): `_tk_def_int` (`kernel/sysdepend/cpu/em1d/cpu_calls.c:77-120`): `CHECK_RSATR(pk_dint->intatr, TA_HLNG)`; для TA_HLNG `hll_inthdr[dintno] = inthdr;` и `define_inthdr(dintno, inthdr_startup)`; FIQ не может быть TA_HLNG (`CHECK_PAR(!(dintno == EIT_FIQ && (intatr & TA_HLNG)))`). Назначение `hll_inthdr[]` — `cpu_calls.c:63`.
- Пример регистрации из TK2: `kernel/sysdepend/device/tef_em1d/patch.c:35-45`: `dint.intatr = TA_HLNG; dint.inthdr = ignore_interrupt; tk_def_int(DINTNO(IV_IRQ(95)), &dint);`.

### 4.5 Порт TK2 (em1d) — что отличается
Файл `include/tk/sysdepend/tef_em1d/syslib_depend.h`: `SetIntMode` (102), `EnableInt(INTVEC)` **без уровня** (118), `DisableInt` (124), `ClearInt` (131), `EndOfInt(intvec)` — макрос-пустышка (146).
Т.е. на EM1-D512 нет приоритетного уровня (нет GIC), в CA7 SMP уровень 0..15 передаётся в `EnableInt`.

GIC на Cortex-A7 (SMP): реализация `EnableInt/DisableInt/...` НЕ входит в SDK (libkernel.a). По `porting.h` видно адреса распределителя и CPU-интерфейса; по `interrupt_set.c` — приоритеты выставляются через `D_INT_PRI00..31` (значения 0x00..0xF8, шаг 0x08, строки 354-381 `interrupt_set.c`).

---

## 5. Драйверы устройств T-Kernel/SM и GDI

### 5.1 Что есть в SMP-SDK
`tk_def_dev`, `tk_opn_dev`, `tk_rea_dev`, `tk_wri_dev`, `tk_srea_dev`, `tk_swri_dev`, `tk_wai_dev`, `T_DDEV`, `T_DEVREQ`, `GDefDev`, `GDefDevice` **в SMP-SDK не найдены** (поиск по `include/` и `target/if_tkernel`, а также по `target/cpu_tkernel/system`; `fj/`-драйверы используют собственные API).

### 5.2 Что есть в TK2 (полная модель)
Файл `Z:\proshivka\mv10\sources\tkernel\tkernel_2\include\tk\devmgr.h`:

Структура регистрации (строки 171-186, дословно):
```c
typedef struct t_ddev {
	void	*exinf;		/* Extended information */
	ATR	drvatr;		/* Driver attribute */
	ATR	devatr;		/* Device attribute */
	INT	nsub;		/* Number of subunits */
	INT	blksz;		/* Specific data block size (-1: Unknown) */
	FP	openfn;		/* Open function */
	FP	closefn;	/* Close function */
	FP	execfn;		/* Execute function */
	FP	waitfn;		/* Completion wait function */
	FP	abortfn;	/* Abort function */
	FP	eventfn;	/* Event function */
#if TA_GP
	void	*gp;		/* Global pointer (gp) */
#endif
} T_DDEV;
```
Сигнатуры функций (комментарий, строки 188-201):
- `ER openfn( ID devid, UINT omode, void *exinf )`
- `ER closefn( ID devid, UINT option, void *exinf )`
- `ER execfn( T_DEVREQ *devreq, TMO tmout, void *exinf )`
- `INT waitfn( T_DEVREQ *devreq, INT nreq, TMO tmout, void *exinf )`
- `ER abortfn( ID tskid, T_DEVREQ *devreq, INT nreq, void *exinf)`
- `INT eventfn( INT evttyp, void *evtinf, void *exinf )`

Атрибуты драйвера (206-208): `TDA_OPENREQ 0x0001`, `TDA_TMO_U 0x0002`, `TDA_DEV_D 0x0004`.
`T_IDEV` (213-215): `ID evtmbfid`.

`T_DEVREQ` (222-236, дословно):
```c
typedef struct t_devreq {
	struct t_devreq	*next;	/* I:Link to request packet (NULL:End) */
	void	*exinf;		/* X:Extended information */
	ID	devid;		/* I:Target device ID */
	INT	cmd:4;		/* I:Request command */
	BOOL	abort:1;	/* I:When executing abort request, TRUE */
	BOOL	nolock:1;	/* I:When lock (resident) is not required, TRUE */
	INT	rsv:26;		/* I:Reserved (always 0) */
	T_TSKSPC tskspc;	/* I:Task space of request task */
	W	start;		/* I:Start data number */
	W	size;		/* I:Request size */
	void	*buf;		/* I:Input/output buffer address */
	W	asize;		/* O:Result size */
	ER	error;		/* O:Result error */
} T_DEVREQ;
```
`TDC_READ 1`, `TDC_WRITE 2` (256-257). `T_DEVREQ_D` (237-251) — 64-битная версия (`D start_d`).

Прототипы API приложения (строки 282-305):
- `ID tk_opn_dev( CONST UB *devnm, UINT omode );` (282)
- `ER tk_cls_dev( ID dd, UINT option );` (283)
- `ID tk_rea_dev( ID dd, W start, void *buf, W size, TMO tmout );` (284)
- `ER tk_srea_dev( ID dd, W start, void *buf, W size, W *asize );` (285)
- `ID tk_wri_dev( ID dd, W start, CONST void *buf, W size, TMO tmout );` (286)
- `ER tk_swri_dev( ID dd, W start, CONST void *buf, W size, W *asize );` (287)
- `ID tk_wai_dev( ID dd, ID reqid, W *asize, ER *ioer, TMO tmout );` (288)
- `ID tk_get_dev( ID devid, UB *devnm );` (290), `ID tk_ref_dev( CONST UB *devnm, T_RDEV *rdev );` (291), `INT tk_evt_dev( ID devid, INT evttyp, void *evtinf );` (294)
- `ID tk_def_dev( CONST UB *devnm, CONST T_DDEV *ddev, T_IDEV *idev );` (305)
- Вариант 64-бит: `tk_rea_dev_du`, `tk_srea_dev_d`, `tk_wri_dev_du`, `tk_swri_dev_d`, `tk_wai_dev_u` (297-301).

Драйвер TK2 задаёт тип `TDEvtTyp` и события (`T_DEVEVT`, `T_DEVEVT_ID`, строки 152-164).

### 5.3 GDI (General Driver Interface, библиотека libdrvif)
Файл `Z:\proshivka\mv10\sources\tkernel\tkernel_2\include\device\gdrvif.h`:
- `typedef struct GeneralDriverInterface * GDI;` (55).
- `GDefDev` (60-95): поля `void *exinf`, `UB devnm[L_DEVNM+1]`, `UH maxreqq`, `ATR drvatr`, `ATR devatr`, `INT nsub`, `INT blksz`, `open`, `close`, `abort`, `event` (функции GDI-вида: `ER open(ID devid, UINT omode, GDI)`, `ER close(ID devid, UINT option, GDI)`, `ER abort(T_DEVREQ*, GDI)`, `INT event(INT evttyp, void*, GDI)`). Обработчик `exec/wait` в GDI заменяется `GDI_Accept` (см. ниже).
- Атрибуты: `TDA_OPENREQ 0x0001` (104), `TDA_LOCKREQ 0x8000` (106), `TDA_LIMITEDREQ 0x4000` (107).
- Регистрация: `IMPORT ER GDefDevice( const GDefDev *ddev, T_IDEV *idev, GDI* );` (126). Внутри библиотеки вызывается `tk_def_dev` (`lib/libdrvif/src/gdrvif.c:861`); определение `GDefDevice` — `gdrvif.c:880`. Удаление `GDelDevice` (128).
- Приём запросов: `IMPORT ER GDI_Accept( T_DEVREQ **devreq, INT acpptn, TMO tmout, GDI );` (192); `GDI_Reply( T_DEVREQ*, GDI )` (247); `GDI_SendCmd` (238); `GDI_devid` (135), `GDI_exinf` (136), `GDI_ddev` (137).
- Маски: `DEVREQ_ACPPTN(cmd) = 1<<(cmd)` (195), `DRP_READ`, `DRP_WRITE`, `DRP_NORMREQ` (197-199).

### 5.4 Самый простой драйвер для копирования (оценка)
Минимального GDI-драйвера в исходниках нет. Что реально есть:
- **sysdsk** (`driver/tef_em1d/sysdsk/src/main.c`, 235 строк): регистрация через GDI, полный пример. Инициализатор `GDefDev ddev = {...}` в `ExecTask`, строки 86-99; `GDefDevice(&ddev, &idev, &drv->Gdi)` строка 128; `sdSetUpAccFn(drv)` 132; `drv->DevId = GDI_devid(drv->Gdi)` 136. Цикл обслуживания запросов — `driver/tef_em1d/sysdsk/src/accept.c:484-522` (`sdAcceptRequest`): `for(;;) { GDI_Accept(&req, NORMAL_REQPTN, drv->ReqTmout, drv->Gdi); ...; GDI_Reply(req, drv->Gdi); }`.
- **console/main.c** (67 строк) и **clk/src/main.c** (169) и **kbpd/src/main.c** (205) — в них GDI не вызывается (по grep); console регистрирует сервисную подсистему через `tk_def_ssy` (`driver/tef_em1d/console/src/main.c`, функция `con_def_subsys`, строки 34-46).
- **lowkbpd/src/main.c** (178) — клиент: `kpStartUp` (строка 67) открывает `kbpd` через `tk_opn_dev` (83), создаёт mbf (99) и flg (106), две задачи через `kpCreTask` (44) на строках 111 и 117.

Рекомендация для каркаса «свой драйвер» на TK2 — структура sysdsk (GDefDev + GDefDevice + цикл GDI_Accept/GDI_Reply в своей задаче). Для SMP-SDK этот путь **не применим**: там нет GDI.

### 5.5 Драйвер для SMP-SDK (что есть вместо GDI)
Практический способ в SMP-SDK — не API устройств T-Kernel, а прямой доступ к регистрам (как `tkdev_timer.c`) и обработчик прерывания через `tk_def_int` (раздел 4). Блоки UART/ISP/сенсора — в `target/cpu_tkernel/board/` и `target/cpu_tkernel/basefw/fj/device_driver/include/` (`uart.h`, `i2c.h`, `spi.h`, `timer32.h`, `wdog.h`, `pwm.h`, `gyroif.h`, `pmu.h`, `sio.h`, ...). Прототипы этих драйверов не смотрел подробно; упомянул только файлы.

---

## 6. Подсистемы и системные вызовы (SVC)

### 6.1 Подсистемы (tk_def_ssy)
- SMP: `T_DSSY` (`mptk_syscall.h:639-651`):
  ```c
  typedef struct t_dssy {
  	ATR	ssyatr;		/* Subsystem attribute */
  	PRI	ssypri;		/* Subsystem priority */
  	FP	svchdr;		/* Extended SVC handler address */
  	FP	breakfn;	/* Break function address */
  	FP	startupfn;	/* Startup function address */
  	FP	cleanupfn;	/* Cleanup function address */
  	FP	eventfn;	/* Event function address */
  	INT	resblksz;	/* Resource management block size (byte) */
  #if TA_GP
  	VP	gp;		/* Global pointer (gp) */
  #endif
  } T_DSSY;
  ```
  Прототип: `IMPORT ER tk_def_ssy( ID ssid, ...)`: в SMP-заголовке строка 637 — только комментарий; **объявление `tk_def_ssy` в SMP-заголовке отсутствует**, есть только `TMaxSsyId`/`TMaxSsyPri` в SYSCONF. (Проверено grep: в mptk_syscall.h найдено только в комментарии, строка 637.)
- TK2: `T_DSSY` (`tk/syscall.h:591-603`), `IMPORT ER tk_def_ssy( ID ssid, CONST T_DSSY *pk_dssy );` (`tk/syscall.h:720`).
- Реальный пример регистрации: `driver/tef_em1d/console/src/main.c` (con_def_subsys), строки 34-46.

### 6.2 Как вызывается SVC (ARM, TK2)
- Инструкция: `swi SWI_SVC`, где `SWI_SVC = 6` (`include/tk/sysdepend/tef_em1d/sysdef_depend.h:136`); соседние: SWI_MONITOR=4 (131), SWI_RETINT=7 (137), SWI_DISPATCH=8 (138), SWI_DEBUG=9 (139), SWI_RETTEX=10, SWI_KILLPROC=11.
- Номер функции — в `ip`, значение `TFN_*` из `include/sys/svc/tkfncd.h` (например `TFN_CRE_TSK 0x80010100` (строка 19), `TFN_DEF_INT 0x80490200` (строка 91)).
- Стаб на сборке (дословно, `lib/libsvc/src/sysdepend/em1d/tk_cre_tsk.S`, строки 29-37):
  ```
  Csym(tk_cre_tsk):
  	stmfd	sp!, {r4}
  	add	r4, sp, #4
  	stmfd	sp!, {lr}
  	ldr	ip, =TFN_CRE_TSK
  	swi	SWI_SVC
  	ldmfd	sp!, {lr}
  	ldmfd	sp!, {r4}
  	bx	lr
  ```
- Вход в обработчик: `kernel/sysdepend/cpu/em1d/cpu_support.S`:
  - `call_entry` с регистрацией через `define_inthdr(SWI_SVC, call_entry)` (`cpu_init.c:66`).
  - Аргументы: при `lr`(код функции) `< 0` — системный вызов T-Kernel, `>= 0` — extended SVC (подсистема), строка ~629 (`bge l_esvc_function`).
  - Проверка уровня: `svc_call_limit` (строка 637) с `TSVCLimit` из SYSCONF; `bhi l_oacv_err` при превышении.
  - Номер системного вызова: `r10 = lr asr #16` (function number); число аргументов в байтах 8..15 кода (`lr lsr #8 & 0xff`) — копирование 5-го и далее аргументов со стека (строки ~640-660).
  - Таблица: `_svctbl` (строка 559), `#include <sys/svc/tksvctbl.h>` (562); вызов `ldr pc, [ip, r10, lsl #2]` (~строка 665).
  - Возврат: восстановление svc_ssp и taskmode, обработка DCT (строки ~690-700).
- Таблица системных вызовов: `include/sys/svc/tksvctbl.h` (генерируется, список `.int Csym(tk_xxx)`), `include/sys/svc/tdsvctbl.h` (для td_*), `include/sys/svc/fndevmgr.h`, `ifdevmgr.h` и т.п.
- Внутреннее ядро: `kernel/tkernel/src/isyscall.h` (объявления `_tk_*`, строка 197 — `_tk_def_int`). Реализации `_tk_cre_tsk` — `kernel/tkernel/src/task_manage.c:32`.

### 6.3 SVC в SMP (что известно)
- В SMP-SDK есть макро-маркеры `/*** DEFINE_TKSVC ***/` и `/* [BEGIN SYSCALLS] */ ... /* [END SYSCALLS] */` (`mptk_syscall.h`, строки 743-745 и 873). По ним генерируется библиотека-интерфейс (утилита `mktksvc`). Сами стабы и таблица `_svctbl` **не входят в SDK**.
- Константы функций для SMP не найдены (ни `TFN_*`, ни `tksvctbl.h` в m10v нет).
- Прикладные обёртки (`os_user_custom.c`) вызывают `tk_*` напрямую — значит, на стороне пользователя стаб генерится автоматически.

---

## 7. Память

### 7.1 Системная память (TK2, для описания механизма)
- `Kmalloc/Kcalloc/Krealloc/Kfree` — резидентная память (`include/tk/sysmgr.h:72-77`).
- `Vmalloc/Vcalloc/Vrealloc/Vfree` — нерезидентная (`sysmgr.h:64-69`).
- `tk_get_smb(void **addr, INT nblk, UINT attr)` и `tk_rel_smb(void *addr)`, `tk_ref_smb(T_RSMB*)` — системная блочная память (`sysmgr.h:103-105`).
- `Imalloc/Icalloc/Ifree`, `IAmalloc/IAcalloc/IAfree`, `GetSysMemBlk/RelSysMemBlk/RefSysMemInfo` — `include/sys/imalloc.h:40-71`.
- `LockSpace(CONST void *laddr, INT len)` — `include/sys/segment.h:56`, `include/tk/syslib.h:52`.
- `SetCacheMode(void *addr, INT len, UINT mode)` — `include/sys/segment.h:68`, `include/tk/sysext.h:37`. Режимы — `sysext.h:47`.
- SVC-стабы: `lib/libsvc/src/sysdepend/em1d/lockspace.S`, `setcachemode.S`, `flushmemcache.S`, `controlcache.S`, `setmemoryaccess.S`, `mapmemory.S`, `makespace.S`, `changespace.S`.
- Менеджер памяти TK2 `_tkm_init`, `_mem_malloc` и т.д. — `include/sys/memalloc.h:66-80`.

### 7.2 SMP (m10v): что найдено
- Прототипов `tk_get_smb`, `Kmalloc`, `Vmalloc`, `Imalloc`, `LockSpace`, `SetCacheMode`, `FlushCache`, `tk_rel_smb` **в SMP-заголовках нет** (`mptk_syscall.h` — полный список SYSCALLS см. строки 741-878). Есть только `tk_get_cfn`, `tk_get_tsp/tk_set_tsp`, `tk_cre_dom/tk_fnd_*`.
- `usermain.c:14-15` объявляет `extern void clean_dcache(void);` и `extern void clean_dcache_l2(void);` — определения в поиске не нашёл (поиск ограничен `target/if_tkernel`, найден только объявляющий файл).
- Память ядра и стеков: `porting.c:6-14`: `extern UW __kernel_memory_start; __kernel_memory_end;` (линкер-символы), `kernel_memory_length`. `init_stack(INT prid)` (`porting.c:64-127`): раскладка `abt_stack`, `und_stack`, `irq_stack`, `fiq_stack` по всем MAX_PROC=4 ядрам (`porting.h:4`), размеры из SYSCONF `TAbtStkSz/TUndStkSz/TIrqStkSz/TFiqStkSz`. Ядро №0 вычисляет адреса, остальные ждут (ветка `else`, строки 113-124).
- Трансляционная таблица MMU: `boot.S:93-95` — `LDR r0, =MMU_PageTable; MCR p15,0,r0,c2,c0,0` (запись TTBR0). Определение `MMU_PageTable` в SDK не найдено (в `boot.S:27` только `.extern`).
- Карта SDRAM: `target/cpu_tkernel/board/sdram/include/sdram_map_define.h` — константы вида `SDRAM_ADR_CH0_TOP 0x40000000` (строка 14), `SDRAM_ADR_LINUX_KERNEL 0x41000000` (20), `SDRAM_ADR_LINUX_RTOS_COMMON 0x4FE00000` (32), `SDRAM_ADR_LINUX_RTOS_COMMON_IPCU_BUFFER 0x4FE00000` (35). Это общая память с Linux-стороной (coop-режим).
- `RealMemEnd` (SYSCONF) = `0xDFFFFFFF` (`kernel_cfg.cfg:58`).

Перенос своего кода: доступ к памяти, которой не владеет ядро, нужно согласовывать с картой `sdram_map_define.h` и с RealMemEnd.

---

## 8. Отладка T-Kernel/DS: td_*, hook-и

### 8.1 SMP (`include/mptk_dbgspt.h`, 367 строк)
Структуры:
- `TD_ITSK` (`mptk_dbgspt.h:199-...`): `RELTIM stime; RELTIM utime;`
- `TD_RSYS` (`td_ref_sys`): `INT sysstat; ID runtskid; ID schedtskid;`
- `TD_HSVC` (219): `FP enter; FP leave;` — «Hook routine before/after calling» (system call / extended SVC).
- `TD_HDSP` (227-230): `FP exec; FP stop;` — dispatch-хуки.
- `TD_HINT` (235-238): `FP enter; FP leave;` — перед/после обработчика прерывания.
- `TD_DMI` (`td_dmi_xxx`): `ATR domatr; ID domid; ID kdmid; UB oname[8];`
- `TD_CALINF` (255): `VP ssp; VP r11;`

Прототипы (`mptk_dbgspt.h`):
- `td_lst_tsk( ID list[], INT nent )` — строка 272 (аналогично td_lst_sem..td_lst_dom, 273-284).
- `td_ref_tsk( ID tskid, TD_RTSK *rtsk )` — 299; `td_inf_tsk( ID tskid, TD_ITSK *itsk, BOOL clr )` — 301;
- `td_get_reg( ID tskid, T_REGS *regs, T_EIT *eit, T_CREGS *cregs )` — 302; `td_set_reg` — 303;
- `td_ref_sys( TD_RSYS *rsys )` — 306; `td_get_tim` — 307;
- `td_rdy_que` и очереди ожидания — строки 308-321;
- **`td_hok_svc( TD_HSVC *hsvc )` — 326; `td_hok_dsp( TD_HDSP *hdsp )` — 327; `td_hok_int( TD_HINT *hint )` — 328.**
- Имена: `td_ref_dsname/td_set_dsname` (331-332).
- Поиск ID по имени: `td_fnd_tsk(...)` (349) и далее.

Обёртки для пользователя в SMP-SDK: `os_user_custom.c`: `td_lst_tsk` — 1113; `td_hok_svc` — 1343; `td_hok_int` — 1353.

Что это даёт (по сигнатурам): перехват входа/выхода системных вызовов и SVC (`TD_HSVC`), смену задачи (`TD_HDSP`), вход/выход обработчиков прерываний (`TD_HINT`). Важно: в TK2 эти хуки реализованы в `cpu_support.S`, включаются макросом `USE_DBGSPT` (блоки `#if USE_DBGSPT` внутри `call_entry`, вызовы `hook_enter_jmp`/`hook_leave_jmp`). Наличие этих строк в SMP-ядре **не проверить**: ядро SMP в SDK нет.

### 8.2 TK2 (em1d) — те же функции
- `include/tk/dbgspt.h`: `TD_HSVC` (242), `TD_HDSP` (250), `TD_HINT` (258), `td_hok_svc/dsp/int` — строки 327-329.
- Реализации (только заглушки-SVC): `lib/libsvc/src/sysdepend/em1d/td_hok_svc.S`, `td_hok_dsp.S`, `td_hok_int.S`, `td_get_reg.S`, `td_lst_tsk.S` и т.д.
- Списки ID для диспетчеров: `include/sys/svc/tdsvctbl.h`.

### 8.3 Вывод по п. 8
Штатные хуки `td_hok_svc/dsp/int` **объявлены в SMP-заголовке** (`mptk_dbgspt.h:326-328`). Пригодность — проверить по бинарнику/`libkernel.a` (его нет в поставке).

---

## 9. T-Monitor: вывод в консоль

### 9.1 TK2
- Прототипы: `Z:\...\tkernel_2\include\tm\tmonitor.h`: `tm_monitor()` (81), `tm_getchar(INT wait)` (82), `tm_putchar(INT c)` (83), `tm_getline` (84), `tm_putstring(const UB *buff)` (85), `tm_command` (86), `tm_readdisk`/`tm_writedisk`/`tm_infodisk` (87-89), `tm_exit` (90), `tm_extsvc` (91), `tm_vprintf`/`tm_printf` (96-99).
- Номера вызовов: `lib/libtm/src/tmon.h`: `TM_MONITOR 0` (35), `TM_GETCHAR 1` (36), `TM_PUTSTRING 4` (39); продублировано в `monitor/include/tmonitor.h:99-103`.
- Вызов: `lib/libtm/src/sysdepend/tef_em1d/tmsvc.h` (макрос `_TMCALL`, строки 28-41): `stmfd sp!, {lr}; ldr ip, =\fno; swi SWI_MONITOR` — т.е. `swi 4`.
- Реализация на стороне монитора: `monitor/cmdsvc/src/svc.c` (ссылка на tm_extsvc в строке 161); вход SVC монитора — `monitor/hwdepend/tef_em1d/src/eitent.S:43` (`b svc_entry`), `svc_entry` в строке 222.
- Пример использования: `kernel/sysmain/src/usermain.c` (`tm_putstring("ConsoleIO - OK\n")` и др.) и `tm_getchar(-1)` (строка 165).

### 9.2 SMP (m10v)
- T-Monitor в SDK отсутствует. Вывод сделан собственным UART-кодом `target/if_tkernel/putc.S`: объявлены `uart_putc` (метка на строке 171), `uart_puts_core1` (строка 79), макросы `UART_THR/UART_LCR/...` (строки ~10-25), базовый адрес UART0 задаётся `UART0_BASE`.
- Также `target/if_tkernel/excep_ints.c` использует `uart_putc/uart_puts/uart_putx` (объявления в строках 24-26) и печатает регистры при исключениях (`show_regs`).
- Для нашего кода: вывод через `uart_puts`, объявленный в `excep_ints.c`, либо собственный драйвер UART.

### 9.3 RPI
- `monitor/hwdepend/rpi_bcm283x/src/sio.c` — SIO для мониторa; `driver/rpi_bcm283x/console/src/pl011.c` и `miniuart.c` — два варианта UART (PL011 и mini UART); выбор через `pl011sys.h` / `miniuartsys.h`.
- Загрузка: `_misc/etc/tftp-put-rpi` копирует `tmonitor.bin`, `rominfo-rom.bin`, `kernel-rom.bin` на TFTP-сервер (скрипт использует `${BD}/bin/rpi_bcm283x/...`).

---

## 10. SYSCONF / DEVCONF

### 10.1 Механизм
- В TK2 исходник — `config/src/sysdepend/tef_em1d/SYSCONF` (текст «ключ значение»). Ключи получаются через `tk_get_cfn(name, val, max)` / `tk_get_cfs(name, buf, max)` (`tk/sysmgr.h:97-98`).
- В SMP — `config/kernel_cfg.cfg` (исходник) и `config/kernel_cfg.c` (сгенерирован скриптом `cnvcfg.pl`). В `kernel_cfg.c`: `EXPORT const UB system_conf [] = { "TSysPrNum\t4\n" ... }` (строки 9-48).
- Имена ключей в SMP-коде определены в `include/mptk_cfg_label.h` (строки 8-60): `MPTK_CFG_TMAXTSKID ((UB*)"TMaxTskId")` и т.д. Эти макросы используются в `os_user_custom.c:1464-1521` и `usermain.c:1063`.
- Прототип SMP: `IMPORT INT tk_get_cfn( UB *name, INT *val, INT max );` (`mptk_syscall.h`, строка 871).

### 10.2 Значения SMP (`config/kernel_cfg.cfg`, строки 10-79) и смысл
| Ключ | Значение | Смысл (комментарий в cfg) |
|---|---|---|
| TSysPrNum | 4 | Число процессоров всей системы |
| TKerPrNum | 2 | Число процессоров, которыми управляет ядро |
| TMaxTskId | 300 | Макс. ID задачи |
| TMaxSemId | 300 | |
| TMaxFlgId | 500 | |
| TMaxMbxId | 50 | |
| TMaxMtxId | 200 | |
| TMaxMbfId | 100 | |
| TMaxPorId | 50 | |
| TMaxMpfId | 50 | |
| TMaxMplId | 20 | |
| TMaxDomId | 100 | |
| TMaxCycId | 80 | |
| TMaxAlmId | 40 | |
| TMaxResId | 60 | |
| TMaxSsyId | 50 | |
| TMaxSsyPri | 16 | |
| TSysStkSz | 16384 | Размер системного стека по умолчанию (байт) |
| TSVCLimit | 3 | Уровень защиты для SVC (макс. CPL, допущенный к вызову) |
| TOAPLimit | 0 | Минимальный уровень, с которого защита «эффективна» (label-файл: «lowest protection level that protection is effective») |
| TTimPeriod | 1 | Период тика, мс |
| TMaxRegDev | 32 | Регистрация устройств (T-Kernel/SM) |
| TMaxOpnDev | 64 | Открытых устройств |
| TMaxReqDev | 64 | Запросов к устройствам |
| TDEvtMbfSz | 1024 64 | Буфер событий устройств (байт) и макс. длина сообщения |
| TEV_MsgEvt | 1 | Номер task event: приём сообщения |
| TEV_MsgBrk | 2 | Прерывание ожидания сообщения |
| TEV_GDI | 3 | Интерфейс GDI |
| TEV_FFLock | 4 | Освобождение ожидания FIFO-блокировки |
| TRealMemEnd | 0xDFFFFFFF | Верхняя граница RAM (логический адрес) |
| TSmpcallIpiIrq | 1 | Номер IRQ межпроцессорного вызова (IPI) |
| TSmpcallIpiLevel | 0 | Уровень IPI |
| TAbtStkSz | 64 | Стек abort (MMU) |
| TUndStkSz | 64 | Стек undefined instruction |
| TIrqStkSz | 512 | Стек IRQ |
| TFiqStkSz | 128 | Стек FIQ |
| TMaxExcpHdr | 10 | Макс. число обработчиков исключений |
| TInitTskPri | 250 | Приоритет init-задачи |

### 10.3 Значения TK2 (`config/src/sysdepend/tef_em1d/SYSCONF`, строки 46-93) — отличия
- Ключи **без префикса T** для части параметров: `RealMemEnd` (строка 85), `AbtStkSz`, `UndStkSz`, `IrqStkSz`, `FiqStkSz` (90-93). В SMP-label-файле имена с `T` (`TRealMemEnd`, `TAbtStkSz`).
- Значения: TMaxTskId 150, TSysStkSz 2048, TSVCLimit 1, TTimPeriod **10**, TMaxCycId 20, TMaxMpfId 10, TMaxMplId 10; RealMemEnd 0x40000000 (EM1-D512).
- Версия: `SpecVer 0x7201`, `ProductVer 0x0202` (строки 38-39), используются в `tk_ref_ver` (`T_RVER`, `tk/syscall.h:569-576`).
- В TK2 нет `TSysPrNum/TKerPrNum/TOAPLimit/TSmpcall*`.

### 10.4 Значения RPI (`jr4qpv_rtk_kernel/tkernel_source/config/src/sysdepend/rpi_bcm283x/SYSCONF`)
TMaxTskId 150 (строка 50), TSysStkSz 2048 (65), TSVCLimit 1 (66), TTimPeriod **1** (67) — изменено с 10 на 1 в 2016/07/19 (комментарий в строке 104), RealMemEnd **0x20000000** (89) — изменено 2017/12/25 (строка 105).

### 10.5 DEVCONF
- TK2: `config/src/sysdepend/tef_em1d/DEVCONF`, строка 27: `DEBUGMODE 1` (1 — отладочный режим). Чтение через `GetDevConf` (пример `lowkbpd/src/main.c`: `GetDevConf("KBTYPE", w)`, `GetDevConf("LowKbPdDrvEnable", v)`).
- SMP: ключ `LowKbPdDrvEnable` и т.п. — у SMP DEVCONF в поставке не найден (только `config/kernel_cfg.*`).

---

## 11. Последовательность запуска ядра

### 11.1 SMP (m10v), что видно в SDK
1. Reset → `_c_start` (`target/if_tkernel/icrt0.S:37`). По MPIDR (`mrc p15,0,r5,c0,c0,5; and #3`, строки 39-40) определяется ядро: core0 (`core0_boot`, строка 48), core1 (83), core2 (101).
2. Стеки SVC/SYS на каждом ядре (`icrt0.S:50-74`, 84-95); `blx pre_start_kernel` (79, 97, 115).
3. `pre_start_kernel()` — `porting.c:142`: core0 → `init_stack(0)`; остальные → `init_stack(prid)`; затем **`start_kernel()`** (внешняя функция, в SDK не найдена, должна быть в `libkernel.a`).
4. Через `get_platform_interface(PLATFORM_INTERFACE *pi)` (`porting.c:172-186`) ядро получает: таймерные функции (`initialize_hw_timer` и др.), `usermain`, GIC/timer базы, `lowmem_top/limit`.
5. Инициализация таймера: `initialize_hw_timer` (`tkdev_timer.c:41`).
6. Инициализация пользователя: **`INT usermain(void)`** (`usermain.c:918`): `BF_Com_Buff_Ini` (условно), `myheap_init()`, `newlib_getreent_init_intr_tbl()`, `OS_User_Ini()` (925), `OS_Resource_ID_Init()`, **`Interrupt_Set_Enable()`** (927), запись `D_END_SET_GIC_FLAG` (0x123) в `SDRAM_ADR_START_LINUX_RESUME`, затем `SEV` и `CPSIE if`.
7. Создание ресурсов (`OS_User_Ini`, строка 968): sem → flg → mtx → mpl → mpf → mbx → **tsk (1076)**.
8. Прерывания: `Interrupt_Set_Enable` (`interrupt_set.c:1089`).

Порядок в usermain между 918 и 1076 видел по строкам; реальные вызовы `tk_cre_tsk` происходят в цикле 1063-1086.

### 11.2 TK2 (em1d), полный путь по исходникам
1. Entry: `icrt0.S` (в `kernel/sysdepend/device/tef_em1d/icrt0.S`) → `main()` — `kernel/sysinit/src/sysinit_main.c:112-122`.
2. `init_system()` — `kernel/sysinit/src/sysstartup.c:53-95`: `init_device()`, `init_subsystems()`, `init_segmgr()`, `init_memmgr()`, `init_Imalloc()`.
3. `t_kernel_main((T_CTSK*)&c_init_task)` — `kernel/tkernel/src/tkstart.c:78-141`:
   - `DISABLE_INTERRUPT`; `InitModule(cpu)` (строка 88), `InitModule(tkdev)`, затем `task`, `semaphore`, `eventflag`, `mailbox`, `messagebuffer`, `rendezvous`, `mutex`, `memorypool`, `fix_memorypool`, `cyclichandler`, `alarmhandler`, `subsystem`, `resource_group`, `timer` (до строки 128).
   - `init_task_startup(inittask)` (134) — `tkstart.c:29-55`: `_tk_cre_tsk` + `_tk_sta_tsk`.
   - `force_dispatch()` (строка 140) — переход в init-задачу.
4. Init-задача: `init_task()` — `kernel/sysinit/src/sysinit_main.c:80-103`: `start_system()` → `init_task_main()` → `shutdown_system(fin)`.
5. `init_task_main()` — `kernel/sysmain/src/inittask_main.c:36-60`: `ROMInfo->userinit` (если задан), затем `usermain()`.
6. `usermain()` — `kernel/sysmain/src/usermain.c:128-...`: запуск драйверов `ConsoleIO`, `ClockDrv`, `SysDiskDrv`, `ScreenDrv`, `KbPdDrv`, `LowKbPdDrv` (строки 130-165), затем `tm_getchar`.
- Структура init-таска `c_init_task`: объявлена как `IMPORT const T_CTSK c_init_task;` (`sysinit_main.c:107`); определение — `kernel/sysmain/src/inittask_def.c`, строка 28 (`EXPORT const T_CTSK c_init_task = {`).

---

## 12. SMP: домены, привязка к процессорам, межпроцессорное

### 12.1 Заголовки SMP (`mptk_syscall.h`)
- Привязка задачи/обработчика: поля `assprc` (`UW`) в `T_CTSK` (308), `T_DINT` (513), `T_CCYC` (574), `T_CALM` (598); флаг `TA_ASSPRC = 0x00020000` (59); константы `TP_PRC1..TP_PRC32` (62-95).
- Домены: `TA_DOMID = 0x00010000` (256), `TMaxDomId` (SYSCONF=100). Прототипы: `tk_cre_dom(T_CDOM*)` (841), `tk_del_dom`, `tk_fdel_dom`, `tk_fnd_dom(ID, UB*oname)`, `tk_ref_dom`, `tk_dmi_dom/_tsk/_sem/...`.
- Процессор: `ID tk_get_prc( void )` (870), `ID tk_get_kdm( ID prcid )` (846) — ядерный домен процессора; `PRC_SELF = 0` (259).
- Структуры: `T_CDOM` (665-670): `exinf, domatr, domid, oname[8]`; `T_RDOM` (675-679): `exinf, domid, objcnt`; `T_DMI` (684-689): `domatr, domid, kdmid, oname[8]`.
- Объектные имена: `TA_ONAME = 0x40` (257), `OBJECT_NAME_LENGTH 8` (258) — `oname[8]` во всех T_C*.
- Версия: `void GetReleaseVersion( UINT* relver );` (875) — `tk_ref_ver` (T_RVER, 617-624).
- Защита: `TA_PRIVATE`/`TA_PROTECTED`/`TA_PUBLIC` (262-264).

### 12.2 Что реально делает SMP-порт (из usermain.c / interrupt_set.c / icrt0.S)
- Количество ядер: `TKerPrNum` читается при старте (`usermain.c:1063`, `interrupt_set.c:1098`). Если 1 — все задачи и прерывания принудительно на `TP_PRC1` (`usermain.c:1072-1074`, `interrupt_set.c:1123-1124`).
- Значение `TP_PRC4` в таблице прерываний = «не назначать» (`interrupt_set.c:1108,1112`; сравнения).
- Ядро определяется регистром `MPIDR`: `get_prid_excep_ints` (`excep_ints.c:33-40`, `mrc p15,0,%0,c0,c0,5`, маска `& 0x03`).
- На каждом ядре свой набор стеков (ABT/UND/IRQ/FIQ) — `porting.c:64-127`.
- IPI: `TSmpcallIpiIrq = 1` (SYSCONF) и `TSmpcallIpiLevel = 0`. Сам код IPI-драйвера (`smpcall`) в SDK не найден.
- Межпроцессорные блокировки/спинлоки: в SDK не найдены (ищутся в libkernel.a).

### 12.3 TK2 (однопроцессорная)
В TK2 нет ни `assprc`, ни доменов, ни `tk_get_prc`; в `T_CTSK` вместо них — `dsname` (`tk/syscall.h:237`), в `T_DINT` нет assprc (`tk/syscall.h:450-456`). Поэтому переносить код с SMP на TK2 нужно удалять все `domid/assprc/oname` (как сделано в `lowkbpd/src/main.c`, где не используется ни один SMP-параметр).

---

## 13. Порт T-Kernel на Raspberry Pi (`jr4qpv_rtk_kernel`)

- Что это: независимый порт TK2 (2.02.00) на BCM283x (Pi Zero / Pi 1 B+ / Pi 2 B / Pi 3 B) + порт на RZ/T1 и SH7760 ([`README.md`](../../README.md), `tkernel_source/config/build/{rpi_bcm283x,app_rzt1,app_sh7760,tef_em1d}`). Автор — T.Yokobayashi (jr4qpv). Лицензия — T-License 2.x.
- Структура: `tkernel_source/` (ядро и драйверы), `doc/rpi/porting_rpi_ja.md` (49 строк, краткие заметки по моделям Pi и ссылки на wiki), `_misc/etc/` (скрипты toolenv.sh, tftp-put-rpi, msys2/macOS/cygwin-окружения).
- Сборка: переменные `BD` (путь к tkernel_source) и `GNU_BD` (путь к тулчейну ARM GCC) — [`README.md`](../../README.md) (раздел «コンパイルに必要な環境変数»); `_misc/etc/toolenv.sh` выставляет `BD=${PRJPATH}/tkernel_source`. Цель сборки — `config/build/rpi_bcm283x/Makefile` (`TYPE_RPI = 1` по умолчанию; варианты `rpi_bcm283x.rpi2`, `rpi_bcm283x.rpi3` — с `TYPE_RPI=2/3`). Выходные бинарники: `tmonitor.bin`, `kernel-rom.bin`, `rominfo-rom.bin`, `kernel-ram.bin` (`config/src/Makefile.common`: `%.bin` через `objcopy -O binary`).
- Запуск: образы грузятся по TFTP (`tftp-put-rpi`); T-Monitor работает через UART (PL011 или mini UART).
- Драйверы (`driver/rpi_bcm283x/`): clk, console, kbpd, lowkbpd, netdrv, screen, sysdsk (готовые каталоги с `src/`). `netdrv` и `inthdr.c` — пример обработчика прерывания сетевого драйвера.
- Примеры: `module/sample/src/main.c` — системная программа «Hello, system program» (через `tm_putstring`); `driver/...` и `module/test`, `module/test-sys`, `module/test-usr`.
- Поддержка на стенде: `monitor/hwdepend/rpi_bcm283x/src` (eitent.S, reset.S, startup.c, sio.c, setup_bcm283x.h, memattr.S — MMU/атрибуты).
- Годность как стенд для проб: полезен для **отладки логики задач, семафоров и драйверов GDI на T-Kernel 2.0** (та же базовая кодовая база, что и TK2), но **не повторяет SMP-API** (нет assprc/domid, нет GIC с уровнями; `EnableInt` в RPi-порте не найден в поиске). Для SMP-кода нужен стенд на m10v (через SDK), либо прямые эксперименты на камере.
- Ограничения: ветка 2016-2020, документация в основном в wiki (yokoweb.net) — в локальной копии wiki нет; README ссылается на внешние URL.

---

## 14. Что не найдено (по пунктам)

1. Исходники ядра SMP-T-Kernel (libkernel.a / tkernel/src SMP): **не найдены** в `m10v_ca7_rtos`. Нет реализации `tk_cre_tsk` для SMP, `start_kernel`, `EnableInt/DisableInt/SetIntMode/EndOfInt/ClearInt`, таблицы SVC, `_svctbl`, `td_*`-реализаций, `tk_def_ssy`.
2. Прототипы `tk_def_ssy` в SMP-заголовке: только комментарий (строка 637).
3. API устройств T-Kernel/SM (`tk_def_dev`, `tk_opn_dev` и т.д.) и GDI в SMP-SDK: **не найдены**.
4. T-Monitor в SMP-SDK: **не найден**. Вывод — собственный UART.
5. `MMU_PageTable` (определение таблицы): **не найдено**.
6. `clean_dcache`, `clean_dcache_l2` (определения): **не найдены** в `target/if_tkernel` (объявлены в `usermain.c:14-15`).
7. Прототипы `LockSpace`, `SetCacheMode`, `FlushCache`, `tk_get_smb/tk_rel_smb`, `Kmalloc/Vmalloc/Imalloc` в SMP-заголовках: **не найдены**.
8. `TFN_*` коды функций и `tksvctbl.h` для SMP: **не найдены**.
9. `init_stack`-формат `kernel_memory_start/end` — линкер-скрипт (`gcclink.via` и `.ld`) не просмотрен подробно.
10. Спецификации: `tkernel/SMP-T-Kernel-spec-1.00.01-ja.pdf` и `...1.00.00-en.pdf` есть в каталоге, но **не разобраны** (не читал PDF — нужен отдельный проход по страницам с описанием tk_cre_tsk / tk_def_int / td_hok_*).
11. `Ninals-GitHub_TRON` и `tron-forum_t2ex`: проверено только верхнее содержимое; вклад в API не проверялся.
12. μT-Kernel 3.0 (`tron-forum_mtkernel_3`): API другой, в справочнике не разбирался детально (только T_CTSK, строки 173-188 в `include/tk/syscall.h`).
13. Сигнатуры `tk_get_cfs`, `tk_ref_ver` в SMP: только в `mptk_syscall.h`, поведение не проверено.

---

## Приложение. Пути, по которым читался материал

- SMP: `Z:\proshivka\mv10\sources\m10v_ca7_rtos\include\{mptk_syscall.h, mptk_syslib_depend.h, mptk_dbgspt.h, mptk_cfg_label.h, mptk_typedef.h, mptk_errno.h}`; `...\config\{kernel_cfg.c, kernel_cfg.cfg}`; `...\etc\sysdepend\std_smp_ca7mpcore\makerules.sysdepend`; `...\target\if_tkernel\{icrt0.S, boot.S, porting.c, porting.h, excep_ints.c, tkdev_timer.c, putc.S, vector.S, Makefile}`; `...\target\if_tkernel\tk_usercustom\{src\usermain.c, src\interrupt_set.c, src\os_user_custom.c, include\TKernel_id.h}`; `...\target\cpu_tkernel\board\sdram\include\sdram_map_define.h`; `...\target\cpu_tkernel\basefw\fj\system\src\interrupt.c`; `...\target\cpu_tkernel\project\Makefile`.
- TK2: `Z:\proshivka\mv10\sources\tkernel\tkernel_2\include\tk\{syscall.h, devmgr.h, dbgspt.h, sysmgr.h, typedef.h, syslib.h, sysext.h}`; `...\include\sys\{imalloc.h, memalloc.h, segment.h, svc\tkfncd.h, svc\tksvctbl.h, svc\tdsvctbl.h}`; `...\include\tk\sysdepend\tef_em1d\{syslib_depend.h, sysdef_depend.h}`; `...\include\device\gdrvif.h`; `...\include\tm\tmonitor.h`; `...\kernel\tkernel\src\{tkstart.c, task_manage.c, isyscall.h}`; `...\kernel\sysinit\src\{sysinit_main.c, sysstartup.c}`; `...\kernel\sysmain\src\{usermain.c, inittask_main.c}`; `...\kernel\sysdepend\cpu\em1d\{cpu_support.S, cpu_calls.c, cpu_init.c}`; `...\kernel\sysdepend\device\tef_em1d\patch.c`; `...\lib\libsvc\src\sysdepend\em1d\{tk_cre_tsk.S, lockspace.S, setcachemode.S, td_hok_svc.S}`; `...\lib\libtm\src\{tmon.h, tm_putstring.S, sysdepend\tef_em1d\tmsvc.h}`; `...\lib\libdrvif\src\gdrvif.c`; `...\driver\tef_em1d\{sysdsk\src\{main.c, accept.c}, console\src\main.c, lowkbpd\src\main.c, clk\src\main.c, kbpd\src\main.c}`; `...\config\src\sysdepend\tef_em1d\{SYSCONF, DEVCONF}`.
- RPI: `Z:\proshivka\mv10\sources\jr4qpv_rtk_kernel\{README.md, doc\rpi\porting_rpi_ja.md, _misc\etc\{toolenv.sh, tftp-put-rpi}, tkernel_source\config\build\rpi_bcm283x\Makefile, tkernel_source\config\src\sysdepend\rpi_bcm283x\SYSCONF, tkernel_source\driver\rpi_bcm283x\, tkernel_source\module\sample\src\main.c}`.
- Прочее: `Z:\proshivka\mv10\sources\tkernel\t-kernel\` (только Documentation), `Z:\proshivka\mv10\sources\tron-forum_tkernel_2\include\tk\syscall.h` (идентичен TK2), `Z:\proshivka\mv10\sources\tron-forum_mtkernel_3\include\tk\syscall.h` (μT-Kernel 3.0).
