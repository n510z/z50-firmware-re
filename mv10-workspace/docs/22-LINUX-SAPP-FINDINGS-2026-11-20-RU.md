# 22. Linux/SAPP/T-Kernel: что нашлось снаружи и внутри (сводка 20.11.2026)

Дата: 2026-11-20. Продолжение [16-LINUX-RU.md](16-LINUX-RU.md) (план), [17](17-SAPP-BOOTLOADER-RU.md)/[19](19-BRICK-RECOVERY-RU.md)/[20](20-SAPP-AUDIT-RU.md) (SAPP), [21](21-EMULATOR-BOOT-CHAIN-RU.md) (эмулятор).
Идеи и дорожная карта — отдельный [док 23](23-LINUX-Z50-IDEAS-RU.md). Классы достоверности как везде:
**[К]** камера, **[S]** статика, **[Р]** расчёт, **[Г]** гипотеза; **[В]** — внешний источник (ссылка).

Резюме пяти главных новостей:
1. **Linux на нашем же кремнии — серийная норма**: GoPro GP1/GP2 (SC2000 = M10V-класс) и Ricoh GR III/IV
   гоняют Linux и RTOS **одновременно**; Nikon сам так делает на EXPEED 7. Проблема «у нас 2 ядра, а не 4»
   решается двумя путями (SMP-Linux на обоих без T-Kernel, либо AMP 1+1).
2. **GPL-ядро GoPro GP2 (Linux 4.19, Milbeaut)** скачано в `sources/hypoxic_GP2-linux-4.19.124` — там все
   драйверы, которых нет в mainline: SDHCI, USB3-гаджет, I2C, CCU-часы, IPCU-связь с RTOS, cpu-hotplug.
3. **SAPP-путь доказан до конца**: resume-r12 загрузил камеру из RAM-копии (док 20) — т.е. «SAPP как
   загрузчик Linux» опирается на проверенные на железе шаги (DDR 2 ГиБ, оба ядра, прыжок).
4. У соседей появился **QEMU для нашего же EXPEED 6** (z30-qemu; плюс qemu-expeed Z6II, где DOOM работает
   на камере как задача T-Kernel) — ускоритель всех наших планов.
5. Открытого ARM-порта T-Kernel **нет** (проверено) — реверс-путь через наши дампы остаётся единственным;
   зато eSOL прямо заявляет AMP-конфигурации «даже на двух ядрах».

---

## 1. Прецедент GoPro GP1/GP2: T-Kernel + Linux на SC2000 в серии

GP1 = SC2000A, 4×A7@600 МГц + Cortex-M0-супервизор (LPDDR-init, старт A7, watchdog). Ядра 0–2 — T-Kernel,
**ядро 3 — Linux (AMP)**; загрузчик Linux — GPL **Stubby** с SD; подпись образов не проверяется.
Карта GP1: RTOS @0xA0000000, DTB/Stubby @0x41000000, rootfs @0x43000000, shared mem @0x31000000.
GP2 (HERO11): «Linux на одном ядре, T-Kernel на остальных трёх», два UART-консоли (Linux и RTOS), JTAG,
подписанные BootROM→bootstrap. [В] https://gethypoxic.com/blogs/technical/socionext-gp1-sc2000a-study ,
https://gethypoxic.com/blogs/technical/socionext-gopro-gp2-research

Уже локально: `sources/stubby-1.60.1` (GPL-загрузчик Stubby для GP1/SC2000/Milbeaut, доработан под SD) и
`sources/GoPro-Research` (исследования HERO6–11). Новое: **`sources/hypoxic_GP2-linux-4.19.124`** — полное
GPL-ядро 4.19.124 для SC2000:

| Есть в GP2-ядре (mainline НЕТ или урезано) | Файл | Зачем нам |
|---|---|---|
| SDHCI Milbeaut (`milbeaut-m10v-sdhci-3.0/4.0`) | `drivers/mmc/host/sdhci-milbeaut.c` | шаг 7 лестницы 16-F: драйвер SD готов (адреса EVB 0x1b00xxxx, у Z50 база 0x2A100000 — перегенерить DTS) |
| USB3-гаджет `f_usb30dr_fp_m10v` (dwc3) | DTS + драйверы dwc3 | tethering/PTP-гаджет под Linux, наш USB-C |
| I2C | `drivers/i2c/busses/i2c-milbeaut.c` | сенсор/PMIC/звук |
| CCU-часы с реальными PLL | `drivers/clk/clk-milbeaut.c` | регистровая документация CCU — в т.ч. для разгона (док 13); проверить базу на Z50 |
| **IPCU** | `drivers/block/ipcu.c`, `drivers/snidsp/sni_dsp_ipcu_comm.c` | готовая модель связи Linux↔RTOS-сосед по IPCU (у нас карта команд ARM926: `evidence/arm926-ipcu-*.txt`) |
| pinctrl полный | `drivers/pinctrl/pinctrl-milbeaut.c` | GPIO/пады |
| SMP + **cpu hotplug** | `arch/arm/mach-milbeaut/{platsmp.c,milb_cpu_hotplug.c}` | выпуск/убийство ядер на M10V; hotplug — инструмент AMP-схем |
| reset/exsint/misctop/NoC/timer64 | `drivers/{reset,platform,mfd,iio,clocksource,bus}/…` | обвязка SoC |
| DTS/defconfig M10V (evb, bsp_evb, vbd) + arm64 M20V/Karine | `arch/arm{,64}/boot/dts/` | референс-описание кристалла; наш DTB из 16-B сверить и дополнить |

[В] https://github.com/hypoxic/GP2-linux-4.19.124 ; GPL-тарболлы GoPro:
https://community.gopro.com/s/article/Open-Source-Software

## 2. Прецедент Ricoh GR III/IV: Linux 4.4 + RTOS на Milbeaut в серии (локальные репо)

Прошивка GR III (тот же SC2000, судя по всему — «best guess… based on kernel config» [В gr3x-fw-hack])
содержит разделы **BOOTPARA, DRAMPARA, PARTPARA, M0, BOOT, LINUX, INITFS, ICONBIN, FDRVPARA** + RTOS:
т.е. серийно сосуществуют **Linux (Poky 2.2, ядро 4.4.15) + RTOS + M0-раздел**. Локально:
`sources/gr3x-fw-hack` (разбор, `docs/system.md`), `sources/cqkking_ricoh-gr4-4k-mod` (аудит корня),
`sources/zhaoo_m10v` + [`notes/zhaoo-m10v.md`](../notes/zhaoo-m10v.md) (приёмы перехвата).

Что делает Linux-сторона GR IV (из `cqkking_ricoh-gr4-4k-mod/analysis/linux_rootfs_summary.md`):
- демоны `camctld` (камера-контроллер, 2125 экспортов, gRPC+protobuf!), `sysmgrd`, `netmgrd`, `bled`,
  `webapid` (Crow-веб-сервер — **управление камерой по HTTP**), `usbd`, `mtpd`;
- `libshmem_manager.so` (os_map_physical_memory, shmem_alloc…) и `libcmfwk.so` с **`FJ_IPCU_Open/Send/
  SetReceiverCB`** — тот же IPCU-стиль, что у нашего ARM926 (evidence/arm926-ipcu-command-map.txt);
- Yocto-слои Ricoh: meta-ricoh-dpf, meta-ricoh-eg1, `camera-ipcu-spec`, `sdk` (ревизии в /etc/revisions).

Вывод: вендорская архитектура «фото-логика в RTOS, приложения/сеть/USB в Linux, IPCU+shmem между ними» —
проверенное изделие на нашем классе SoC. Плюс образец того, что GUI не обязателен: webapid — интерфейс
через браузер.

## 3. Nikon сам использует RTOS+Linux: EXPEED 7

`WonderLantern/z63-qemu` (Z6III): **RTOS на трёх Cortex-A53 + Linux 4.14 на четвёртом ядре** + отдельный
STM32F4 в корпусе (родня нашего EX MCU). Т.е. AMP-схема — заводская норма Nikon на старших чипах.
[В] https://github.com/WonderLantern/z63-qemu

Соседние эмуляторы (новое с 15.11, склонированы): `WonderLantern_z30-qemu` — **Z30 = наш EXPEED 6**
(dual-core, MAIN @0x10020000, assisted emulation: вызов родных функций прошивки на чекпоинтах задач,
рабочий путь ISP→LCD); `abaeyens/qemu-expeed` (уже был) — Z6II, настоящий cold-boot, и **DOOM, портированный
как задача T-Kernel и работающий на самой камере** (16.11.2026, https://arnebaeyens.com/blog/2026/doom-on-nikon-z6ii) —
живое доказательство, что свой код в T-Kernel-среде Nikon исполняется на железе.

## 4. T-Kernel и 2 ядра: что подтверждено, чего нет

- Открытые исходники T-Kernel (tron-forum/tkernel_2, mtkernel_3) **не содержат ARM Cortex-A порт** — только
  референс em1d; стартовый код Nikon-овского SMP T-Kernel 1.00.01 (MMU, инициализация ядер) в открытом
  доступе отсутствует [В — проверено по деревьям]. Наш реверс EG (док 19 §6, `CORES-2-OR-4-RU.md` §2)
  остаётся единственным источником; SDK `m10v_ca7_rtos` (SC2000, TSysPrNum=4) — конфигурационный референс.
- **eT-Kernel Multi-Core Edition** (eSOL): SMP+AMP в одной ОС, 4 режима; прямо заявлены смешанные
  конфигурации «даже на двух ядрах» [В] https://www.esol.com/embedded/product/et-kernel_mce.html —
  коммерческий аналог нашей будущей схемы «T-Kernel ядро 0 / Linux ядро 1».
- MP T-Kernel (TRON Forum) — открытый мультиядерный T-Kernel с межъядерным PLink [В]
  https://www.tron.org/tron-project/what-is-t-kernel/mp-t-kernel (исходники после согласия с T-License).
- Гипотеза «4 ядра нужно, чтобы совмещать ОС» снимается: GoPro/Nikon/Ricoh выделяют под Linux **одно**
  ядро; вторые 2–3 ядра — RTOS. При 2 ядрах варианты: (а) Linux забирает оба (T-Kernel не грузится вовсе —
  SAPP-путь); (б) AMP 1+1 (GoPro-модель в миниатюре); (в) Linux 1 ядро + второе в паркинге (MVP из 16-D).
- `shutdown_system` (полное выключение TK) в исходниках tkernel_2 есть (`sysstartup.c:164-196`), но
  Nikon-сборка из init_task не возвращается (16-LINUX §C) — «мягкая выгрузка» T-Kernel остаётся гипотезой [Г].

## 5. Что находки меняют в плане дока 16 (по пунктам)

| Пункт 16-LINUX | Новое состояние после 20.11 |
|---|---|
| §A конфиг, «5.1+ все драйверы» | верно для UART/timer/SMP; **SD/USB/I2C/CCU/IPCU брать из GP2 4.19** (§1) и бэкпортировать в 6.1 |
| §B DTB | сверить с `milbeaut-m10v-{evb,bsp_evb}.dts` из GP2 (узлы sdhci×3, dwc3, ipcu×2 @0x1c251000/0x1c252000, exsint, reset) |
| §C прыгатель изнутри прошивки | без изменений; альтернатива — SAPP-лоадер (док 23 §1), не требующий живого T-Kernel |
| §D SMP, M10V_MAX_CPU 4→2 | в GP2 `mach-milbeaut/platsmp.c` уже SMP=y в defconfig; наш патч предела остаётся (кремний Z50 2-ядерный [К L2CTLR]) |
| §E «ARM926 жив, не трогать» | для AMP-варианта появляется готовый IPCU-драйвер (GP2) + наша карта команд — ARM926 можно оставить работать и общаться с ним из Linux |
| §F лестница | шаг 7 (SD) упрощается: драйвер есть; см. модифицированную лестницу в доке 23 §5 |
| §G трудоёмкость | «полезный Linux — месяцы» сохраняется, но драйверная база и прецеденты срезают 1–2 месяца |

## 6. SAPP-статус на 20.11 (что уже доказано на железе)

Из [дока 20](20-SAPP-AUDIT-RU.md): кнопочный вход подтверждён; бюджет stage-1 **<511 байт** (DMA бута);
лестница filelog-r1…r3 (PIO-карта, побайтная копия 7 МиБ NOR→DDR, RAM-патчи) → recovery-r1 → resume-r1…r12:
**r12 КАМЕРА ВКЛЮЧИЛАСЬ** (экран/меню/USB, V2.60). Доказано исполнением: рестарт драйвера карты (0x588),
PIO-сектор, хвост 0xa838 (12 частей ROM, без 0x…C800), пролог WN, DDR-init прошивки `0x10020394` четырьмя
вызовами, **окна DDR 0x1002bdc4–0x1002be40 → все 2 ГиБ (32/32 точки)**, перенос в SRAM 0x04008000, выпуск
второго ядра через mailbox, MMU+прыжок. Открытое: resume-r13 не проверен; обновление через меню из
RAM-копии падало (map-back) — но теперь есть альтернатива §3 дока-скана: **пересобранный контейнер
C2.60 прошивается меню** (wonder-lantern-z50-firmware, ha1vk).

Вывод для Linux: все «аппаратные» шаги SAPP→(DDR 2 ГиБ, оба ядра, плоская память, прыжок) уже выполнялись
на камере в resume-серии; лоадеру Linux не хватает только FAT-чтения zImage/dtb/initrd и паркинга ядра-1 —
оба приёма отработаны (filelog-r2/r3 и док 16-C park_stub).

## 7. Обновления GitHub-сцены, полезные Linux-идее

- `JKWTCN/z7ii-extensions` — SD-плагины растут (pre-capture JPEG, subject tracking): их SDK (`sdk/*.h`) —
  референс API-слоя к фото-функциям из «соседней ОС» (в AMP-схеме — то, что будет фронтендом к T-Kernel).
- `sedirk/nikon-z-astro-firmware` — реконструкция ISP-конвейера Z6 на уровне патчей: карта «где что»
  в RAW-тракте EXPEED 6 — стартовая точка для ISP-части «всего железа» (док 23 §4).
- `YCX81/fenestra-z8` v38–v62 — нативный MOV-playback в камере: ещё один кейс «файловый движок с карты».
- Полный дельта-отчёт по GitHub: ../sources/GITHUB-NIKON-2026-11-20-RU.md (`../sources/GITHUB-NIKON-2026-11-20-RU.md`).

## 8. Открытые вопросы (обновлённый список)

Сняты новыми находками: «бывают ли Linux на Milbeaut» (§1–3); «где взять SD/USB/I2C-драйверы» (GP2);
«прошивается ли Z50 C2.60 модом через меню» (ha1vk).
Остаются: раскладка SD-блока Z50 0x2A100000 [S] — сверить с EVB-адресами GP2 на железе; адрес WDT; часы
UART (BGR до прыжка); MPIDR Aff1 ядра-1; записываемость 0x04009000; носитель NVRAM (док 21 §6.4);
PLL CPU (где ставится 400 МГц — теперь кандидат: CCU-драйвер GP2, `clk-milbeaut.c`); поведение EX MCU при
Linux (питание-машина рассчитана на диалог с WN — нужен наш драйвер-«собеседник», протокол снят в 19 §9/21 §3).
