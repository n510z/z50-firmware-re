# 16. Linux на Nikon Z50 через NKA-лоадер — детальный план

Дата: 2026-11-16 (развёртка дока 13 §2; агент-отчёт — `../tmp/research-2026-11-16/AGENT-LINUX-FULL.txt`).
Классы: **[К]** камера (HWPROBE), **[S]** статика, **[Р]** расчёт, **[Г]** гипотеза.

База: [`docs/13-OC-LINUX-AUTOLOADER-RU.md`](13-OC-LINUX-AUTOLOADER-RU.md) §2.2-2.3; измеренные факты [`docs/08-HWPROBE-AND-LINUX-RU.md`](08-HWPROBE-AND-LINUX-RU.md)
§7-8 + `evidence/camera/HWPROBE-3-2026-11-14.TXT`; mailbox `socionext-docs/CORES-2-OR-4-RU.md` §2;
шаблон выключения MMU `sources/m10v_ca7_rtos/.../system/src/init.s`; ядро `sources/linux-mainline-milbeaut/`
(platsmp.c, milbeaut_usio.c, timer-milbeaut.c, dtsi/evb.dts, sdhci-milbeaut.c, uniphier-sd.c);
USB-мост [`docs/10-VDLAB-RU.md`](10-VDLAB-RU.md) + `apps/usb/z50_console.py`; имена IRQ `evidence/irq-name-table-z50-z6-z30.txt`.

---

## A. Сборка ядра

**Версия:** все нужные драйверы в mainline с 5.1 (usio/clk/dtsi — 4.18, platsmp — 5.0,
sdhci-milbeaut — 5.1). Рекомендация: **6.1.x LTS** (5.10 LTS допустим).

**Конфиг** (поверх `multi_v7_defconfig`):

```
CONFIG_ARCH_MULTIPLATFORM=y
CONFIG_ARCH_MILBEAUT=y          # проверить имя символа в дереве (в части версий SOC_MILBEAUT)
# CONFIG_ARM_LPAE is not set     # обычная 32-бит MMU
CONFIG_VMSPLIT_2G=y              # КЛЮЧ: memory-узел 0xE0000000..0xF6FFFFFF должен быть lowmem
# CONFIG_HIGHMEM is not set      # при дефолтном сплите 3:1 всё выше 0xF0000000 уйдёт в highmem
CONFIG_AUTO_ZRELADDR=y           # zreladdr = старт memory-узла + 0x8000 = 0xE0008000
CONFIG_ARM_ATAG_DTB_COMPAT=y
CONFIG_ARM_ARCH_TIMER=y          # CNTFRQ=48 МГц уже выставлен ROM [К HWPROBE-1]
CONFIG_ARM_GIC=y
CONFIG_SERIAL_EARLYCON=y
CONFIG_SERIAL_MILBEAUT_USIO=y
CONFIG_SERIAL_MILBEAUT_USIO_CONSOLE=y
CONFIG_SERIAL_MILBEAUT_USIO_PORTS=2
# CONFIG_SMP is not set          # MVP; =y на шаге 6
CONFIG_BLK_DEV_INITRD=y
CONFIG_INITRAMFS_SOURCE="../rootfs.cpio.gz"
CONFIG_DEVTMPFS=y CONFIG_TMPFS=y CONFIG_PRINTK=y
CONFIG_MMC_SDHCI_MILBEAUT=y      # только шаг 7
CONFIG_MMC_UNIPHIER=y            # альтернатива шага 7; проверить точный символ
```

- usio-драйверу **нужны часы** (`devm_clk_get`, `milbeaut_usio.c:499`) — даём `fixed-clock` в DTB (B).
- Узел `socionext,milbeaut-timer` НЕ включать: arch-timer (PPI) достаточно, а timer-milbeaut требует
  CCU-часов, которых нет.
- `clk-milbeaut.c` **не используется**: его CCU 0x1D021000 на EXPEED 6 нет, PLL Z50 неизвестны
  (08-HWPROBE §8.2) — Linux считает часы выставленными загрузчиком.

**Размер [Р]:** Image ≈ 3,5-5 МБ; zImage ≈ 2-2,8 МБ; busybox-initramfs gzip 1,5-3 МБ →
**zImage+initramfs ≈ 4-6 МБ, DTB ≈ 3 КБ**; заливка ~2 МБ/с [К] ≈ 2-4 с.

**zImage, не Image**: позиционно-независим; условия входа при прыжке: SVC, **MMU выкл, I/D-кэш и
BP выкл, IRQ+FIQ замаскированы**, `r0=0`, `r1=0xFFFFFFFF` (магия «нет machine type, используй DTB»),
`r2=физ. адрес DTB`. Размещение: zImage 0xF8000000, DTB 0xF7F00000, паркинг-стаб 0xF7F80000 — всё в
доказанно свободном окне 0xF7000000-0xFFE00000 (запись доказана до 0xFFED3000 [К HWPROBE-2]; живые
области — док 13 §2.3, `12-MEMORY-POOLS`).

## B. Полный DTB для Z50

```dts
// SPDX-License-Identifier: GPL-2.0
/dts-v1/;
/ {
    model = "Nikon Z50 (EXPEED 6)";
    compatible = "nikon,z50", "socionext,sc2000a";
    #address-cells = <1>;
    #size-cells = <1>;
    interrupt-parent = <&gic>;

    chosen {
        /* у консоли нет внешних пин [S док 01 §4] — console= оставлен на день находки пада */
        bootargs = "earlycon console=ttyUSI0,115200 loglevel=8";
        stdout-path = "serial0:115200n8";
    };

    memory@e0000000 {
        device_type = "memory";
        /* [К HWPROBE-2]: RAM доказана записью 0x80000000..0xFFED3000;
           окно MVP 368 МБ держит область стейджинга (0xF7F00000+) ВНЕ memory-узла;
           позже: 0xE0000000 0x1E000000 (480 МБ) — док 13 §2.3 */
        reg = <0xe0000000 0x17000000>;
    };

    cpus {
        #address-cells = <1>;
        #size-cells = <0>;
        /* MVP: без enable-method — вторичное ядро остаётся в нашем паркинг-цикле навсегда.
           Шаг SMP: добавить  enable-method = "socionext,milbeaut-m10v-smp";  (см. D) */
        cpu@0 { device_type = "cpu"; compatible = "arm,cortex-a7"; reg = <0x0>; };
        cpu@1 { device_type = "cpu"; compatible = "arm,cortex-a7";
                reg = <0x1>;   /* [S]: второе ядро = MPIDR&0xF==1; Aff1 неизвестен (EG маскирует
                                  0xF) — паркинг-стаб пишет сырой MPIDR, приложение патчит reg */ };
    };

    timer {
        compatible = "arm,armv7-timer";
        interrupts = <GIC_PPI 13 (GIC_CPU_MASK_SIMPLE(2) | IRQ_TYPE_LEVEL_LOW)>,
                     <GIC_PPI 14 (GIC_CPU_MASK_SIMPLE(2) | IRQ_TYPE_LEVEL_LOW)>;
        /* [К HWPROBE-1]: CNTFRQ=0x02DC6C00 = 48 МГц (в mainline EVB 40 МГц — НЕ копировать) */
        clock-frequency = <48000000>;
        always-on;
    };

    clocks {
        /* предположение: измерить ДО прыжка чтением BGR UART по FEE2:
           uartclk = (BGR+1)*baud; драйвер считает quot = uartclk/baud-1 (milbeaut_usio.c:337) */
        uart_pclk: uart_pclk { compatible = "fixed-clock"; #clock-cells = <0>;
                               clock-frequency = <50000000>; };
    };

    soc {
        compatible = "simple-bus";
        #address-cells = <1>; #size-cells = <1>; ranges;

        gic: interrupt-controller@04300000 {
            compatible = "arm,cortex-a7-gic";
            #interrupt-cells = <3>; interrupt-controller;
            /* [К]: CBAR=0x04300000; dist=+0x1000, cpu-if=+0x2000; GICD_TYPER=0xFC27:
               2 CPU-интерфейса, 256 линий, security-расширения */
            reg = <0x04301000 0x1000>, <0x04302000 0x1000>;
        };

        uart0: serial@2c090000 {
            compatible = "socionext,milbeaut-usio-uart";
            /* [S док 01 §4]: консольный блок 0x2C090000; база порта-0 предположительно */
            reg = <0x2c090000 0x10>;
            /* [S irq-таблица]: UART_0_RX/TX = SPI 154/155; включены в GICD, ядро 0, level [К] */
            interrupts = <0 154 4>, <0 155 4>;
            interrupt-names = "rx", "tx";
            clocks = <&uart_pclk>;
            status = "okay";
        };

        /* только шаг SMP (см. D). База выбрана так, чтобы слот cpu1 попал точно в
           доказанный mailbox релиза ядра 0x04008FFC [S]. Записываемость доказана только
           для 0x04008FFC — патч ядра M10V_MAX_CPU 4->2 обязателен. */
        sram@04008f00 {
            compatible = "mmio-sram";
            reg = <0x04008f00 0x100>;
            #address-cells = <1>; #size-cells = <1>;
            ranges = <0 0x04008f00 0x100>;
            smp-sram@f8 { compatible = "socionext,milbeaut-smp-sram"; reg = <0xf8 0x8>; };
        };

        aliases { serial0 = &uart0; };
    };
};
```

## C. Приложение-прыгатель (LINUX.NKA) — C-уровень

Использует `app_api_t` v1 (док 07 §2.3) и мост S147-USBW (FEE3 ≤32 КБ/запрос, ~2 МБ/с).

```c
// ---- стейджинг-валидация (пейлоад записан заранее z50_console.py write/bwrite) ----
struct payhdr { u32 magic; u32 size; u32 crc32; u32 entry; };   // magic 'LNX1'
volatile struct payhdr *h = (void*)0xF8000000;                  // zImage
u32 *dtb = (u32*)0xF7F00000;
chk(h->magic=='LNX1' && h->size<0x00800000 && be32(dtb[0])==0xD00DFEED
    && be32(dtb[1])<0x10000);            // магия dtb + здравый totalsize
readback_cmp(h, h->size, 64);            // выборочная сверка каждые 64 КБ -> A:\LINUX.TXT

// ---- парковка ядра 1 ----
// 1. копируем park_stub (ниже) в 0xF7F80000 (там VA==PA — страница RAM идентична [К HWPROBE-4]);
//    cache_clean_inval; ICIALLUIS + BPIALLIS (правило двух ядер, док 07 §3).
// 2. tk_cre_tsk(park_task, prio 120, стек 4КБ) с полем привязки T_CTSK.assprc [S док 01 §2,
//    на камере не проверено]. park_task: mrc MPIDR; если aff0!=1 — tk_dly_tsk(1) и снова
//    (фолбек привязки); иначе свой cache_clean_inval и ((void(*)(void))0xF7F80000)(); без возврата.
// 3. ядро-0 опрашивает 0x04008FF8 на хендшейк 'PRK1'+сырой-MPIDR (таймаут 1 с);
//    при провале: ABORT, ui_resume, журнал "PARK_FAIL".
// 4. патчим /cpus/cpu@1/reg в DTB записанным MPIDR (libfdt).

// ---- паркинг-стаб (ARM, абсолютный, VA==PA) ----
park_stub:                       @ 0xF7F80000
    cpsid   if
    mrc     p15,0,r0,c1,c0,0     @ SCTLR
    bic     r0,r0,#0x1           @ M=0  \ ровно макрос disable_mem
    bic     r0,r0,#0x4           @ C=0  |  (init.s:53-60)
    bic     r0,r0,#0x800         @ Z=0  |
    bic     r0,r0,#0x1000        @ I=0 /
    mcr     p15,0,r0,c1,c0,0
    dsb     ; isb
    mov     r0,#0
    mcr     p15,0,r0,c8,c7,0     @ TLBIALL    (init.s:100)
    mcr     p15,0,r0,c7,c5,6     @ BPIALL     (init.s:101)
    mcr     p15,0,r0,c7,c5,0     @ ICIALLU    (init.s:102)
    ldr     r1,=0x04008FF8       @ хендшейк: отчитаться ядру-0 + сырой MPIDR
    mrc     p15,0,r2,c0,c0,5
    str     r2,[r1,#4]
    movw    r3,#0x5052 ; movt r3,#0x314B   @ 'PRK1'
    str     r3,[r1]
park_loop:
    wfe                          @ будят SEV и ЛЮБЫЕ прерывания, даже маскированные (ARMv7)
    ldr     r0,=0x04008FFC       @ релиз-mailbox Nikon [S]
    ldr     r1,[r0]
    ldr     r2,=0xBABEBABE
    cmp     r1,r2
    beq     park_loop            @ сток-магия — остаться
    ldr     r2,=0x12345678       @ KERNEL_UNBOOT_FLAG (platsmp.c:19)
    cmp     r1,r2
    beq     park_loop            @ ядровый яд — остаться
    ldr     r2,=0xE0000000       @ принимать только адреса входа из окна ядра
    cmp     r1,r2 ; blo park_loop
    ldr     r2,=0xF7000000
    cmp     r1,r2 ; bhs park_loop
    bx      r1                   @ -> secondary_startup PA, MMU уже выкл

// ---- останов на ядре-0 ----
log("STAGE OK ..."); file_sync();      // A:\LINUX.TXT слит ДО прыжка (карта пишется до)
ui_suspend();                          // док 07 §2.8; PC заранее послал PTP 920B (стоп записи)
                                       // и 9202 (конец живого вида) [К док 04 §2]
wdt = read_via_FEE2(...); log(...);    // см. E: адрес WDT неизвестен — дамп кандидатов
*(u32*)0x04301000 = 0;                 // GICD_CTLR=0 [К HWPROBE-3]
*(u32*)0x04302000 = 0;                 // GICC_CTLR=0 (бэнкованный на ядро)
asm("cpsid if");
api->cache_clean_inval(0xE0000000, 0x1F00000);   // пейлоад+окно на ядре-0
asm volatile("dsb; mcr p15,0,r0,c7,c5,6");       // BPIALL
disable_mem();                         // тот же макрос, что в стабе (M/C/Z/I выкл)
asm("mcr p15,0,r0,c8,c7,0; mcr p15,0,r0,c7,c5,0"); // TLBIALL, ICIALLU
asm("mcr p15,0,r0,c12,c0,0");          // VBAR=0
asm("mcr p15,0,r0,c2,c0,0; mcr p15,0,r0,c2,c0,2; dsb; isb"); // TTBR0=0, TTBCR=0
// ---- прыжок ----
asm volatile("mov r0,#0; ldr r1,=0xFFFFFFFF; ldr r2,=0xF7F00000; ldr pc,=0xF8000000");
// без возврата; аварийный откат — батарея (всё было только в ОЗУ [К док 07 §1])
```

Журнал `A:\LINUX.TXT` до прыжка: валидация пейлоада+DTB, хендшейк парковки и сырой MPIDR,
снимок GIC/WDT, стоковые ACTLR/SCTLR, размеры/контрольные суммы. «Мягкое» выключение T-Kernel
`shutdown_system(fin)` существует (`tkernel_2/kernel/sysinit/src/sysstartup.c:164-196`), но Nikon-сборка
из init_task не возвращается — потому жёсткий прыжок; shutdown_system остаётся для будущего AMP-варианта.

## D. Одно ядро (MVP) против SMP — точный разбор platsmp.c

- `m10v_smp_init` (platsmp.c:46-66) пишет `0x12345678` в **4 слота**: `base+cpu*4` = 0x04008FF8,
  **0x04008FFC**, 0x04009000, 0x04009004 при нашей базе. Конфликты: (1) слоты 3-4 **вне доказанно
  записываемого mailbox** (верх boot-SRAM 0x04009000 — территория ARM926/не отображено) → возможен
  abort в `smp_prepare_cpus`. **Лечение: однострочный патч ядра `#define M10V_MAX_CPU 2`** (он же —
  корректный предел для нашего 2-ядерного кристалла [К L2CTLR]). (2) Запись `0x12345678` в слот 1 —
  потому паркинг-стаб обязан её фильтровать (сделано).
- `m10v_boot_secondary` (platsmp.c:23-44) пишет `__pa(secondary_startup)` в слот **0x04008FFC — наш
  mailbox** — и шлёт `arch_send_wakeup_ipi_mask` (GIC SGI). Пробуждение — IPI, не SEV; но это и не
  нужно: GIC выключен только **в момент прыжка** — Linux сам включает дистрибьютор+CPU-интерфейс в
  `irqchip_init` (задолго до `smp_init`), SGI доставится штатно. А до доставки: сам факт pending-
  прерывания — событие WFE на ARMv7 (маскированные прерывания будят WFE), любой SEV ядра-0 — тоже.
  Паркованному ядру больше ничего не нужно, кроме `wfe; ldr; фильтр; bx`.
- **MVP (без enable-method):** `m10v_smp_ops` не регистрируется, ядро 1 остаётся в WFE навсегда —
  безвредно.
- Остаточное неизвестное: Aff1 MPIDR ядра 1 — стаб пишет сырой MPIDR, приложение патчит DTB.

## E. Что ломается и чем лечить

| Поломка | Основание | Лечение |
|---|---|---|
| ARM926 жив (SOFTUNE-цикл, BT/WiFi, IPCU) | док 13 §2.3; reset-бит в 0x2B000000 не размечен [S 08 §8.4] | (1) memory-узел с 0xE0000000 — выше всех его рабочих областей (код 0xC1000000-0xC1246EC0, IPCU 0x04250000) — он не затронет RAM Linux; (2) позже — останов командой IPCU, когда размечена группа clock/PM (образец `E_FJ_IPCU_SET_PLL1_FRQ_BUF=0x0B2`, док 13 §1.3); (3) НЕ трогать его reset до прыжка — может держать инициализацию DDR |
| WDT: IRQ 12 включён в GICD (prio F8, ядро 0) | [К HWPROBE-3]; имя `WATCH_DOG_TIMER`; док 01 §2 «WDT выкл» [S] — противоречие | GICD_CTLR=0 глушит доставку; до прыжка дамп кандидатов WDT по FEE2 (адрес неизвестен — искать по irq-таблице + Ghidra DSC BootLoader, `HWBOOT-3`); риск средне-низкий |
| LCD-scanout DMA продолжает читать | док 01 §6 | только чтение — безвредно; и даже полезно как канал «загрузился ли» |
| USB-сессия умирает на GIC=0 | PTP-задача на A7 | пейлоад заливается ЗАРАНЕЕ; консоль — только UART, у которого на Z50 нет внешних пин [S док 01 §4] |
| Наблюдаемость консоли | ↑ | Лестница «загрузился ли»: (1) статус на LCD/OSD до прыжка; (2) тест-прыжок в 200-байтный «кернел», мигающий цветом OSD-плана (F-3); (3) `/init` из initramfs рисуетheartbeat на уже сканируемом OSD-плане (контроллер 0x20144000: размер +0x204, адрес +0x210 [S]); (4) затем earlycon туда же; (5) GPIO/LED — блок пинов 0x2001xxxx [S 08 §8.2]; (6) USB-гаджет ядром — IP USB SoC не идентифицирован [Г]; (7) RAM-буфер earlycon + тёплое извлечение — **невозможно** (RAM теряется) |
| Нет NEON, нет L2, 400 МГц | [К HWPROBE-1/2] | без модулей crypto/NEON; ожидания занижены |

## F. Лестница опытов (безопасно → смело)

| # | Шаг | Наблюдаемое / зачёт | Диагностика провала | Откат |
|---|---|---|---|---|
| 1 | Сборка ядра+DTB на ПК; `dtc`; прогон того же zImage под `qemu-system-arm -M virt` (usio-earlycon не совпадёт — доказывает целостность образа); юнит-тест паркинг-стаба и стоп-последовательности в двухъядерном Unicorn-харнессе проекта ([`apps/test_hwprobe.py`](../apps/test_hwprobe.py) моделирует GIC, страницу, оба ядра [U]) | ядро до промпта в QEMU; стаб проходит Unicorn | ошибки конфига/dts на ПК | не нужен |
| 2 | Заливка пейлоада мостом (`z50_console.py write`, 32 КБ чанки), валидация+сверка, БЕЗ прыжка, ребут | readback == файлу; `A:\LINUX.TXT` — hdr ok | транспорт моста (таблица дефектов 10-док §0) | выключить |
| 3 | Прыжок в 200-байтный «кернел» на 0xF8000000, циклически меняющий цвет OSD-плана (прямые записи 0x20144000) — без Linux | экран мигает цветами → передача с выкл. MMU жива и LCD жив | нет изменений: неверна последовательность MMU/SCTLR или аргументы прыжка; завис среди стоп-шагов: GIC/кэш | батарея |
| 4 | То же + бит-бэнг «UART» на GPIO-паде или hex-коды цветом плана | читаемый паттерн | — | батарея |
| 5 | Настоящий zImage+DTB, `/init` из initramfs рисует стадии на плане | паттерн продвигается дальше передачи; свой на каждую раннюю стадию | паттерн 0: декомпрессор/DTB (проверить r1/r2, memory-узел); встал: earlycon-путь, таймер (CNTFRQ), GIC-инициализация | батарея |
| 6 | Включить SMP: патч `M10V_MAX_CPU 2`, enable-method + smp-sram-узел, DTB reg из записанного MPIDR | паттерн проходит вторичный старт; два разных индикатора | завис после smp_init: фильтр слота/MPIDR; abort в smp_prepare: запись 0x04009000 — откат к №5 | батарея |
| 7 | SD: узел 0x2A100000 (IRQ 198/199 SD_0 [S]), сначала `sdhci-milbeaut`, затем `uniphier-sd`; раскладка регистров не сверена | initramfs монтирует карту; LINUX.TXT читается после прогона | abort probe → другой compatible; зависание шины → стоп, блэклист | батарея |

## G. Трудоёмкость и неизвестные

| Пункт | Объём [Р] | Риск |
|---|---|---|
| Конфиг+сборка ядра, DTB | 1-2 дня | низкий |
| Приложение-прыгатель (парк/стоп/прыжок) | 3-5 дней с харнессом | средний (стоп-последовательность на живой системе) |
| Шаги 2-5 (одногдерный загрузочный демо-обсервебл) | 1-2 недели камерного времени | средний; худший случай — батарея (всё только в ОЗУ) |
| Включение SMP | 2-4 дня | средне-высокий (слоты/MPIDR) |
| SD-драйвер | 1-3 недели | высокий (раскладка неизвестна) |
| «Полезный» Linux (ввод, USB, питание) | месяцы [Г] | высокий |

**Открытые неизвестные → как закрыть:** раскладка SD 0x2A100000 (FEE2-дамп при карточном I/O +
Ghidra `SdDriver.c` из дампа DSC BootLoader `HWBOOT-3`); блок WDT (FEE2-скан 0x04xx/0x2Bxx +
строки BootLoader); часы UART (вывести из живого BGR до прыжка); MPIDR Aff1 ядра 1 (стаб пишет);
записываемость 0x04009000 (обходится патчем 2-слота).
