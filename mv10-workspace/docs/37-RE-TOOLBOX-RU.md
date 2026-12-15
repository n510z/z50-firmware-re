# 37. Тулбокс реверса: приёмы, инструменты, лайфхаки — справочник для воркеров

Дата: 2026-11-22. Составлен из ревизии ВСЕХ скачанных репозиториев ([`mv10/sources/`](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/docs/sources-mirror-index.ru.md)), наших собственных
инструментов и веба. Формат: «приём | путь | суть | как применить к Z50 | [НОВОЕ] — мы так ещё не пробовали».
Два источника-отчёта: `tmp/usb43-fix-2026-11-21/round2/re-tools/NOTES-round2-re-tools.md` (парсеры/крипто/Ghidra/
эмуляция) и `tmp/usb43-fix-2026-11-21/round2/re-hw/01…06*.md` (сенсоры/живая отладка/каналы/портирование).
Справочник самодостаточен: другой воркер может работать только по этому файлу + путям в нём.

## 0. Классификация «новизны»

- **[БАЗА]** — мы уже так делаем (контейнерный XOR/CRC/K8, literal-sweep, SAPP, S70L, Unicorn, QEMU-модель).
- **[ПОРТ]** — приём есть в наших репо, к Z50 переносится почти напрямую.
- **[НОВОЕ]** — мы так ещё НЕ пробовали; пошаговое применение указано.

## 1. Парсеры форматов прошивок

| Приём/инструмент | Путь | Суть / как | Z50 |
|---|---|---|---|
| eGON-парсер (Allwinner) | `keowu_sjcam/Reversing Scripts/AllWinner EGON - Firmware Parser/` | Заголовок branch+magic+checksum@0x0C+length; чексумма = сумма LE-u32 со STAMP; разделы ищутся магиями по фиксированным оффсетам и сканом (squashfs 0x100000→0x800000 шаг 0x1000); отчёт «gaps»; `update_egon_checksum()` чинит | [БАЗА-референс] как оформлять наш парсер контейнера (гэпы, per-partition метаданные) |
| IMAGEWTY-пакер | `keowu_sjcam/allwinner_imgtwy/` | **Конфиг-файл сохраняет/восстанавливает ВСЕ поля заголовка и file-таблицы** — repack не теряет layout; «виртуальные» V*.fex хранят CRC первого слова, авто-фикс `--update` | [ПОРТ] приём «шаблон-оригинал + config» для пересборки Nikon-контейнера |
| Novatek BCL1 | `keowu_sjcam/novatek_bcl1/` | LZ: escape-байт = первый байт потока; varint 7 бит/сдвиг; carve JPEG (FFD8FFE0…FFD9)/RIFf по заголовку; зазоры → `N_firmCode.bin` | [ПОРТ] скриптовый карвинг модулей/ресурсов из расшифрованного EG |
| CIM-контейнер (Hasselblad) | `Soptik1290_Hasselblad-X1D-50c-Firmware-Toolkit/docs/` | AES-128-CBC, статический ключ, **IV=MD5(salt‖текстовая дата заголовка)**, **сброс CBC каждые 4096 Б и на каждом ItemHeader**, двухэтапный checksum (MD5(enc‖salt)→MD5(hash‖priv)); асимметричной подписи НЕТ → repack проходит все проверки | [НОВОЕ-паттерн] если в будущих Nikon появятся блочные шифры — искать «CBC-ресет по блокам»; урок: верификатор лежит в прошивке, не брутить |
| Босые модули Nikon | `11ly322_z5-fw-research/docs/flashing.md` | `EG1650??.BIN`: ?? = минорная версия (сравнение по имени, не Ver.-строке); CRC16 модуля == 0; корень или firmware/; одна прошивка на карте | [БАЗА] доказано wonder-lantern и на Z50 |

## 2. Криптоанализ прошивок (эталонные методики)

| Метод | Путь | Пошагово | Z50 |
|---|---|---|---|
| **5-стадийный вывод XOR-таблиц** | `wonder-lantern-nikon-fw-key-tool/extract_key.py` | 1) повторяющиеся fill-сектора, нормировка по первому байту → T1^T1[0]; 2) перебор 256 констант, скоринг «валидность директории» (ASCII-имена, сцепленные extents) → T1; 3) сектора-константы после вычета T1 → наблюдения T2[a]^T3[b]; 4) двудольный граф + мажоритарная итерация (gauge T2[0]=0) → T2/T3; 5) ремонт T3 по гистограмме `argmax(cnt[c]+cnt[c^0xFF])` (printable-скоринг НЕ работает — UTF-16LE обманывает); приёмка: валидация директории + оба CRC на всех образах; в key.json — SHA-256 таблиц | [БАЗА] наша T1/T2/T3 так и добыта; воспроизводимо для будущих поколений |
| **K8-солверы** | там же [`solve_signature_e7.py`](../../tools/nikon-fw-key-tool/solve_signature_e7.py); `LuoStickmin_Nikon-Expeed-4-and-5-firmware-tool/docs/k8-dslr.en.md` | K8=seed⊕k, `k[i]=(b+a*((i+1)*M+i(i+1)/2))&0xFF`; seed-кандидаты за 24 Б ДО литерала SHA-1 IV `0123456789abcdef`; перебор 131072 (a,b,M), судья SHA1(body‖K8)==header; несколько ревизий обязаны сойтись. DSLR-вариант: **T1 сама лежит в расшифрованном образе** (ищется по оффсетам), raw-константа в ROM-окне; **C-солвер с SHA1-midstate тела** (один раз + 65536 финализаций = секунды) | [БАЗА]+[НОВОЕ-инструмент] midstate-солвер и «поиск T1 в теле» — для будущих EX MCU-образов/поколений |
| **KDF-доказательство «seed нет в прошивке»** | `11ly322_z5-fw-research/docs/digest.md` | Полный офлайн-скан всех 8-байтовых окон образа XOR keystream → ни один не даёт SHA1 ⇒ seed вне образа (в буте). Плюс: `b=T[fold(state)]`, `a=U[acc(имя модели)]` («Z_5»→55) | [БАЗА] — объясняет, почему K8 ищется в HWBOOT-дампе |
| Кросс-валидация таблиц | `11ly322/keys/`, LuoStickmin `key_all.json` | Одна T1/T2/T3 валидируется CRC на 12–15 моделях/22 версиях; JSON хранит SHA-256 таблиц и источников | [НОВОЕ] прогнать нашу T1/T2/T3 на Z5/Z6/Z30/Zfc-пакетах — мгновенная верификация поколения |
| Криптоанализ Theta | `trolldbois_theta/*.ipynb` | Ноутбуки: firmware-xor, key-bit-pattern, kt-attack (XOR(0-слово)=ключ секции) | учебный материал |

## 3. Диффинг версий/моделей

| Приём | Путь | Суть | Z50 |
|---|---|---|---|
| **cim-diffs пайплайн** | `scanfsec_cim-diffs-public/` (cim-diffs.py: autodiff/scan/products/versions) | Пары версий → fetch (кэш) → extract → diff по 7 слоям: items / OTA-образы / дерево ФС / **ELF-символы (+funcs/−objs)** / строки / скрипты+конфиги / прошивка линзы (hex-регионы); отчёт README с бейджами ADDED/REMOVED/CHANGED/SUSPECT + result.json.gz | [НОВОЕ] собрать такой же для `Z_50_*.bin` (C2.10→2.50→2.60): дифф модулей eg/ex/vr/li по SHA-256 + строки + литеральные пулы → карта «где живёт USB/функционал» |
| UTF-16 дифф фич | `noahengelking_nikon-d7500-firmware-notes/FINDINGS.md` | Точные фразы из расшифрованных тел sibling-камер → «фича присутствует/не дремлет» | [ПОРТ] искать в Z50 строки фич Z6II/Z30 |
| compare_versions.py | `Findefor_Z6ModKit/scripts/` | Скриптовое сравнение версий | [ПОРТ] |

## 4. Ghidra-воркфлоу

| Приём | Путь | Суть | Z50 |
|---|---|---|---|
| Наш пайплайн (база) | [`firewere/tools/`](../../z50-ghidra/scripts/) | [`import_ghidra.py`](../../z50-ghidra/scripts/import_ghidra.py) (экспорт Гидры → дерево `<module>/<addr8>_<name>.c` + protos + INDEX.csv), [`gen_type_seed.py`](../../z50-ghidra/scripts/gen_type_seed.py) (verified.json → type_seed; arm_entries по сигнатурам E92D…), [`reexport_typed.py`](../../z50-ghidra/scripts/reexport_typed.py) (analyzeHeadless, preScript Z50TypeSeed ДО анализа), [`merge_atlas_symbols.py`](../../z50-ghidra/scripts/merge_atlas_symbols.py) (47k функций, ручные метки приоритетны), [`check_tree.py`](../../z50-ghidra/scripts/check_tree.py), [`cc_check.py`](../../z50-ghidra/scripts/cc_check.py) (gcc -fsyntax-only, strict/relaxed), `build_image.py`+`qemu_recon_evidence.py` | [БАЗА] |
| **Ghidra Version Tracking / FunctionID / BSim** | веб (CHDK wiki workflow) | Корреляция функций между версиями/моделями; BSim для безымянных функций; SVD-Loader подгружает периферию из CMSIS-SVD | [НОВОЕ] VT между EG 2.60 и декомпилом M10V-соседей (GR4/K3III — тот же SoC!) даст имена Nikon-функциям |
| movw/movt-парный xref | `cqkking_ricoh-gr4-4k-mod/tools/rtos_analyzer.py` | Поиск `MOVW lo; MOVT hi` в окне ±8 слов по маске 0x0FFF0FFF — точнее literal-sweep | [НОВОЕ] добавить в наш sweep EG (ARM-код; для Thumb2 — movw/movt T3-формы) |
| Активные vs GC-stripped строки | там же `rtos_decompilation_audit.md` | Строка "src/X.cpp" может быть от --gc-sections: считать только строки с активным xref | [НОВОЕ] аудит строк EG 2.60 (он GC-шен) |
| Сигнатурный автопоиск таблиц | `Soptik1290.../cim_emulator_loader.py::auto_find_qrc_offsets` | База по байтовой сигнатуре (magic+маркер), работает на любой версии при сдвиге кода | [ПОРТ] универсальный приём автопоиска таблиц |

## 5. Эмуляция (QEMU/Unicorn)

| Приём | Путь | Суть | Z50 |
|---|---|---|---|
| **D750-QEMU — учебник построения с нуля** | `LuoStickmin_D750-QEMU/docs/architecture.en.md` + `qemu/nikon-d750-lab.c` | catch-all MemoryRegionOps 4 ГиБ priority −1000 (лог pc/addr/size/value; strict=on → стоп на первом немоделированном доступе, exit code 7); low-RAM 64К (вектора); **halt-window 4Б @0xFF0 как LR-цель** (чистый возврат отличим от фолта); flash 8 МиБ; MPCore-база **вымерена по первому MMIO прошивки**; boot-mode stub/entry (SP=ram_top−0x100, LR=0xFF0); LCD: хост читает guest RAM → PPM; `run.py` агрегирует лог в **session.json** (адрес×направление×счётчик×первый PC) | [НОВОЕ] добавить в наш nikon-z50-display.c: strict-stop, halt-window, session.json-агрегатор |
| **z8-lab — зрелая модель** | `WonderLantern_z8-qemu/qemu/nikon-z8-lab.c` (24k строк) + docs | Свойства-предусловия («X requires Y» error_report); NOR как rom_device с таймерами команд; **раздельный учёт requested/active framebuffer banks** (активный банк после валидного fetch); capture: synthetic RGGB → Bayer/NV16 → JPEG; «retained requests do not establish DMA completion» — честные границы модели | [НОВОЕ] ориентир роста нашей модели (банки кадров, честные границы) |
| **21-стадийная карта бута** | `xtd1145_z6ii-fw-lab/Z62_QEMU_整合方案.md` | reset → early config → system config (58 stores) → completion/ack → platform init (360 stores/48 polls) → boot memory → GIC → counter → SMP → UART → pin-group → snapshot gate → kernel handoff svc#6 → idle → **timer tick** → dual-engine → GPU window | [НОВОЕ] маршрут для нашего QEMU Z50 до GUI |
| **Timer tick — ключ оживления** | там же | RTOS висит в idle, пока не построен таймер: устройство (+0 chan-start, +4 period, +8 event mask, +0x10 status; tick-us 1000) → IRQ → планировщик. Адрес ищется GDB access-watchpoint на запись маски 0x300 | [НОВОЕ-критично] если наш EG-прогон висит в idle |
| Sparse register + completion/ack | там же | Разреженный контейнер регистров: дыры = unassigned; write = публикация completion bit0; write-1-to-clear ack — честнее regfile для polling-периферии | [НОВОЕ] |
| Брейкпоинты на все ядра | `xtd1145_z6ii-fw-lab/qemu-patches/` | Патч gdbstub: gdb_bp_all_cpus() через CPU_FOREACH — иначе «0 хитов» на SMP лжив | [ПОРТ] |
| Пиксельные критерии приёмки | xtd1145 §8 | guest≥2.4s / rendered≥200 / non-black>30 / 10 прогонов PASS / sha скриншотов уникальны | [ПОРТ] |
| Синтетический ввод | `WonderLantern_wonder-lantern-z30/docs/ui-qemu.md` | Синтетические touch/key + fixture SD; слоты текста 300×51B читаются из QEMU | [ПОРТ] |
| ARMv7-chroot | `Soptik1290.../arm_emulator/` | rootfs.tar.bz2 → chroot; qemu-armhf запускает вендорские бинари; patch_libm.py чинит GLIBC для Mesa; mock_hardware_dbus.py подменяет D-Bus | [НОВОЕ] chroot+qemu-arm для li/NISI-стека Z50 (реверс юзерленда без железа) |
| Unicorn-харнессы | `noahengelking.../tools/m0_unicorn.py` | Мап модулей на гипотетические базы, SP/LR маркеры (0xDEADBEEF), трейс до 4000 инструкций; «каждая база — гипотеза, пока код не исполнился» | [БАЗА] |
| EX-периферия через Unicorn | `Findefor_Z6ModKit/scripts/analyze_ex_peripherals.py` | Прогон ОРИГИНАЛЬНОГО конфиг-кода EX с recording-стабами I2C/GPIO; SHA-256-пин; RAM-state до/после | [ПОРТ] усилить наш exemu2 «запуском настоящего кода» |
| Мини-ассемблер с верификацией | `PIPA12344_NikonFirmwarePatch-04.18/z8prores/a64.py` | Ручной энкодер; **каждое слово обратного дизасмится Capstone** — ошибка видна сразу; метки/relative-фиксы | [НОВОЕ] такой же Thumb-2-ассемблер для SAPP-вставок (вместо голых байтов) |
| FR30-прецедент | `Pinksert_D300-emulator-analysis/emu/` | Python-эмулятор не-ARM ядра (CPU-описание из binutils fr30.cpu) + T-Kernel-сервисы + selftests | референс |
| Qiling | веб (qilingframework) | Эмуляция Linux-бинарей со syscall-слоем; ql.hook_syscall — прогон демонов камеры без железа | [НОВОЕ] для юзерленда M10V-сервера/QT-host |

## 6. Живая отладка через патчи (образец — wonder-lantern)

| Приём | Путь | Суть | Z50 |
|---|---|---|---|
| SD-модульный хост (ZMOD/Fenestra) | `wonder-lantern-z30/docs/modules.md`, Fenestra `.wlm` | Хост с фиксированным ABI; модуль = Thumb PIC ≤16KiB, 64-Б заголовок (платформа+ABI+entry+CRC32), грузится с SD; Fenestra v2/v3: 128 Б заголовок, SHA-256, сегменты R/W/X (W+X запрещён), релокации, capability-бит | [ПОРТ] паттерн для Z50 EG 2.60 (зона перед CRC — append) |
| **af_log — логгер RAM-окон** | `wonder-lantern-z30/modules/af_log/af_log.c` | WINDOWS[][2]={адрес,длина}; хук на периодическую стоковую задачу (tick 50 мс); пишет запись только при изменении; кольцевой буфер 4MB через стоковый POOL_ALLOC; save(): DMB → стоковый cache-clean RANGE_SERVICE → FS_WRITE на карту; самодокументирующийся заголовок; итерации LOG1..LOG12 — окна добавляются вокруг уже найденных структур | [НОВОЕ-главный шаблон] заменить «только чтение регистров» на чтение живых структур EG (LCD/кнопки/USB) |
| Dormant hook cell | `wonder-lantern features/imu_hook.py` | 8 байт стокового сайта (bl+cmp+bne) → trampoline; стаб: стоковый вызов → `ldr CELL; cbz → сток; blx r3`; CELL = свободная запись меню page-0 (5 ячеек); при 0 — поведение стоковое | [НОВОЕ] ищем пустые RAM-записи EG 2.60 |
| Хучить поток данных, не dispatch-таблицы | wonder-lantern 3d-tracking v1 vs v2 | Хук dispatch-таблиц не сработал; хук функции записи результата (10-20 Гц всегда) — сработал | [НОВОЕ-правило] |
| Инъекция результата в стоковую структуру | cqkking stage3 | Заполнить m_DetectedFaceResult + face_count=1 → стоковый UpdateFaceDetectionResult сам рисует рамку | [ПОРТ] для LCD/AF |
| «Двери буфера» | `xtd1145/AF_FINDINGS` §7 | Буфер = 2 точки доступа (memset+getter); время жизни 1 кадр → инъекция каждый кадр | [ПОРТ] |
| Пересборка с expected-байтами | wonder-lantern `docs/build.md` | Каждый патч = {offset, expected, replacement} с проверкой оригинала; XOR-маска восстанавливается из нулевых паддингов (уравнения!); JSON-отчёт; поле camera_verified:false | [ПОРТ] в наш SAPP-пайплайн |
| Тройная верификация | wonder-lantern `docs/verification.md` | Unicorn на собранном образе → QEMU → железо; реестр отозванных выводов | [БАЗА-дисциплина] |
| **kprobe-модули + kheaders** | `scanfsec_hasselblad-x-unleashed/hasselblad_monitor/kernel_runtime/` | kheaders.ko извлекаются офлайн (не загружая на камере); CONFIG_MODVERSIONS off → vermagic совпадает; сверяются sizeof(struct module)/arm64 module.lds; kprobe pre_handler читает regs, подменяет при сверке сигнатур; iso_recover обнуляет −EXDEV статус; супервизор грузит гварды ДО настройки USB; «Armed=false» по умолчанию | [НОВОЕ-в тему USB] когда будет shell на Z50-Linux: kprobe-гвард на dwc3-функции вместо перепрошивки |
| cmd65 root-shell (factory daemon) | `derrickyau9_Hasselblad-X2DII-ADB-Enable/x2dii_protocol.py` | Кадр 257 Б: cmd/func/cookie(0x4842)/CRC16-XMODEM(body)/данные+0x14; cmd=65 → root shell у testd (лимит 232 Б); дисциплина read-only до первой записи | [НОВОЕ-паттерн] искать у Z50 factory/test-демон на TCP/USB-канале |
| PTP vendor «service wrap» = загрузка кода в стоке | `abaeyens_qemu-expeed/scripts/usb/load_doom.py` | Z6II 1.70 СТОКОВО: PTP 0x94FE SEND/0x94FF RECV (сабопы 0xF001/0xF036/0xF037) пишут бинарник в 0xD0000000; хук GIC SGI: ISR-таблица 0xC2B47260+4n, запуск записью 0x02000000‖n в GICD_SGIR | [НОВОЕ-критично] проверить EG 2.60 на 0x94FE/FF и F0xx-сабопы; снапшот runtime PTP-таблицы из QEMU RAM-dump (175×28Б, handler==0 = стаб) |
| PTP diff-реверс | `haotiandi1011-lgtm_1dlut-z30-filters/真机发现-载荷结构.md` | read-only скрипт → controlled-change-then-diff (меняем параметр в меню → diff payload) → байтовая карта; WinUSB через Zadig | [НОВОЕ] карта property/LUT Z50 без прошивки |
| FX3-аналогия | Hasselblad X1D-50c | USB 3.0 не на SoC: внешний Cypress EZ-USB FX3 со своей RAM, прошивка `fx3_wedge-*.bin` в контейнере | [НОВОЕ-архитектурный запас] если RAM DWC3 не оживёт |
| Интерфейсный台账 | `s3lemming_z9-firmware-patch/docs/z8-porting.zh-CN.md` | Таблица контрактов: версия, SHA модуля, адресное пространство, хэш окна, callers, параметры, владелец, доказательства; якоря чужой прошивки — только для поиска | [НОВОЕ-дисциплина] для EX MCU/ресурсной системы |
| gdb-RSP вызов функций | xtd1145 PTP doc | G-пакет несёт БАЙТЫ в целевом endianness (`v.to_bytes(4,'little')`, не hex-строку!) | [НОВОЕ-ловушка] |

## 7. Отладочные каналы камер

| Приём | Источник | Суть | Z50 |
|---|---|---|---|
| **SHELLCMD-раздел = готовая таблица символов** | cqkking GR4 `tools/rtos_analyzer.py` | Раздел `10_SHELLCMD.bin` — ASCII «имя,0xADDR» построчно (651 команда GR4, 958 у K-3 III): DSP_load, CamCtl*, wlan_rf_test, CAF_Debug… | [НОВОЕ-критично] скан EG 2.60 на аналог (пары {указатель, ASCII-имя}) — даст имена+адреса функций |
| cmd_dc.txt / cmd_cc.txt | Djoulzy K1II README | K-1 II экспортирует 425 DEV-команд текстом на A:\ | [НОВОЕ] искать в Z50 сервис-меню |
| DEV/CS-режимы через файл+кнопки | `ottokiksmaler_nx500_nx1_modding` | nx_dev.adj на SD + комбинация → SYSTEM PARAMETER; .adj-скрипты (shipment_country.adj) | [НОВОЕ] scout: строки "*.adj" в EG |
| PTP/WPD vendor unlock + KEY-файлы | `NikonUnlock/` | Опкоды 0x94FD/0x94FE/0x94FF (service enter/exit/read), MAGIC 0x548B3FBA; 32-Б KEY-файлы на карте (HDMIRAW.KEY, SRF_FUNC.KEY) как «лицензия» | [НОВОЕ] развить S70L: сервис-вход через вендорные опкоды |
| gdbserver + poker + prefman | ottokiksmaler (Running-gmd.md, Poker.md, Prefman_tool.md) | gdbserver --multi с SD; poker = /proc/pid/mem r/w с expected-guard; prefman = штатный дампер банков настроек (sys/cap/iq/vfpn/cs/dpc) | [ПОРТ] для нашего Linux на Z50 |
| netconsole/kprobes/kheaders/ttyGS0/earlycon | kernel.org/kernelnewbies | Стандартная отладка Linux-портов | [БАЗА→Z50-Linux] |
| T-Monitor как образец | tron-forum BSP (monitor/cmdsvc) | Командный монитор с дампами памяти — образец для нашего отладчика | [ПОРТ] |
| DualOS IPC-реверс | `ea_bosch_headunit_root/docs/rtos_interaction.md` | T-Kernel RTOS+Linux: инвентаризация процессов, LibOSAL, message queues (app/service IDs, opcodes), nor0/processes/*.out (XOZL) | [ПОРТ] топология = наша (M10V) |

## 8. Реверс сенсоров / ISP / конвейера

| Приём | Источник | Суть | Z50 |
|---|---|---|---|
| Раздел архитектуры по векторной таблице | `wonder-lantern-z30/docs/sensor-readout-locating.md` | Первые 16 Б модуля: `0x2000xxxx` SP + `0x08xxxxxx` reset = Cortex-M (EX MCU!); счёт литералов 0x4000xxxx = STM32-периферия; RTOS-имена (McuCmMtx, BatCmCyc) | [ПОРТ] классификация модулей EG/EX |
| Таблица режимов → селектор → потребители | там же | 1) таблица записей (w,h,timebase,fps,GOP,bitrate) → 2) селектор-switch → 3) **полный скан BL-инструкций** (не literal pool!) = call-graph потребителей | [ПОРТ] для видео/LCD-режимов EG 2.60 |
| Пикс-рейт как потолок железа | там же + cqkking 4k | Unicorn на энкодер-конструкторе с синтетикой; сравнение пиковых скоростей стоковых режимов с лимитом стандарта: кратен → «аппаратно нельзя» | [ПОРТ] дисциплина для LCD/сенсора |
| CIS-режимы через jump-table | cqkking `FEAT_4K_VIDEO.md` | SelectSensorDriveMode → таблица SensorMode→CISMode; hijack 4 байт ячейки = смена окна считывания | [ПОРТ] |
| «Одна подсистема за раз» | cqkking 4k §1 | Не менять два блока одновременно — при WDT-краше не различить причину | [БАЗА-дисциплина] |
| ISP-реконструкция по артефактам кадра | `sedirk_nikon-z-astro-firmware/docs/` | Артефакт → механизм: коэфф. 2D-полинома shading, Q12-множители (обнулить → 1.0x); диагноз по FFT-гребёнке гистограммы RAW | [ПОРТ] для цветовых экспериментов |
| Property-система как API меню | sedirk docs/03 | PID → RAM-объект; lock-биты; новая опция = привязка к штатному property + проверка слотов таблицы | [ПОРТ] для Z50-фич |
| Bit-exact реконструкция формата | A2Sumie WaveletRawDec | Формат выводится по корпусу файлов и валидируется побитово против камерного декодера (0 diff на 132 кадрах) | референс |
| **ptrace-снятие init-цепочек** | OpenIPC ipctool `docs/sensor-driver-extraction.md` | `trace` = ptrace-перехват open/read/write/ioctl; декодирует /dev/i2c-*, SPI, GPIO в `sensor_write_register(addr,val)`; фазы сегментируются по сигнатурам stream-on; `trace_to_driver.py` → C-каркас драйвера; AE-математика из трейса не восстанавливается — нужен поллинг живых регистров | [НОВОЕ-сильно] когда наш Linux поднимется: снять init-цепочки кнопок/тача/звука/сенсора → готовые драйверы |
| MIPI/I2C сниффинг | веб | Лог-анализатор на разъёме; MIPI CSI-2 embedded data | аппаратно, при разборе платы |

## 9. Портирование драйверов / перенос между камерами

| Приём | Источник | Суть | Z50 |
|---|---|---|---|
| Cross-SoC feasibility tiers | cqkking `FEAT_K3_AF_PORT.md` | Tier1 = тот же SoC + драйвер жив в целевой прошивке (переносим); Tier2 = у целевой лучше; Tier3 = hardware-specific | [ПОРТ] GR4/K3III ↔ Z50 все на M10V |
| EG↔EX command id-цепочка | wonder-lantern sensor doc §4 | EG-side service → call-sites → command id ↔ EX-side таблица рядом с McuCm* объектами | [ПОРТ] для EX MCU протокола |
| Литералы периферии как карта | wonder-lantern + Bosch | Статистика литералов по диапазонам = какие периферии реально трогает модуль | [БАЗА+] |
| DTB как карта памяти | cqkking 4k §2.4 | Device Tree в Linux-разделе прошивки: shared_commem, fb-ноды, ipcu-каналы — точные адреса без дизасма | [НОВОЕ] искать DTB в EG/Z50-разделах (fdt magic) |
| Mainline как источник семантики | `linux-mainline-milbeaut/` | Драйверы кодируют значения бит; platsmp — протокол запуска ядра-1 | [БАЗА] |

## 10. РЕГИСТРОВЫЙ РОЗЕТТ-КАМЕНЬ: m10v_ca7_rtos MILB_API [НОВОЕ-критично]

`sources/m10v_ca7_rtos/target/cpu_tkernel/basefw/MILB_API/MILB_Header/` — **полный регистровый хедер M10V** (RTOS T-Kernel 2.0 для CA7!). Это словарь для чтения всех блоков Z50:

### 10.1 EXSTOP @ 0x1B110000 (`include/Exs/_jmlexs.h`)
- **RAM_PD = +0x40**: биты `RAMPD_SD2=b0, SD3=b1, SD4=b2, NF=b3, RELC=b4, NETSEC=b5, **USB2=b6, USB3=b7**, PCIE0=b8, PCIE1=b9, EMMC=b10`; **1 = power-down, 0 = enable**. Реализация `dd_exs.c`: `Dd_Exs_Set_RAM_PD_Ctrl_USB2/USB3` (спинлок).
- **USB2-подблок с +0x200**: CKCTL 0x200 (HDC_HCLKEN b0, HO_HCLKEN b8), RCTL 0x204, **ANPD 0x208** (аналоговое питание PHY), HFSEL 0x20C, FSEL 0x210, EHCI_SB/STRAP 0x214/218, OHCI_IF 0x21C, IDVBUSCTL 0x230, HDMAC1/2 0x238/23C, DMAFSM 0x240/244. **USB3-подблок с +0x280**.
- SOFTRESET 0x000C (NF/NETSEC/EMMC/RELC), **SOFTRESET2 0x0010 = DEBRSTX** (SD3 b1, SD4 b2, PCIE0/1 b3/b4, **USB2VBUS b5, USB2ID b6, USB3VBUS b7, USB3ID b8**), INTMSK 0x14, **SIGMON 0x18**, DEBEN 0x1C.
- **Z50-маппинг**: страница 0x04281000 = EXSTOP-аналог Z50 (раскладка смещена, семантика та же). **0x04281000/04/08/0C/10/14 (наши не-выполненные EG-записи из клок-инита 0x10053074) = SOFTRESET/SOFTRESET2/INTMSK-семейство!** ⚠️ **0x04281200-0x042812FF (USB2 CKCTL/ANPD) и 0x04281280+ (USB3-подблок) под SAPP НИКОГДА не проверялись** — первоклассный кандидат «выключателя» USB-RAM: включение = CKCTL-клоки → RAM_PD-бит → ANPD → udelay → DEBRSTX-снятие VBUS/ID.

### 10.2 CHIPTOP @ 0x1D020000 (`include/Top/_chiptop.h`, 2046 строк)
- CLKSEL1..12 (0x1000-102C, делители: emmc/mclk400/mclk200/aclk400/aclk300/aclk/aclkexs/hclk/hclkbmh/pclk/uhs1/uhs2/rclk), PLLCNT1..9 (0x1030-1050), **CLKSTOP1..14 (0x1054-1088)**: CLKSTOP2 @0x1058: RCK b0-1, UHS1CK0/1/2 b2-7, UHS2CK b8-9, NFCK b10-11, EMMCCK b12-13, NETSECCK b14-15, **EXSAX b18-19**; CLKSTOP3: IIPCK/LCDCK/**HIFCK (USB HIF!)**/MIFCK/DISP*/JPG*/PDM*; CLKSTOP14: STATAX/AH/AP, PERIAH/AP, **EXSAH/EXSAP**, BMH0/1, RDMA*. CRSWR 0x108C (SRREQ), CRRRS/CRRSM 0x1090/94 (статусы ресетов CPU0-3). **PERSEL1..4 0x0000-000C (pinmux) + PDR/DDR/EPCR/PUDER (pull)** — Z50-аналог = блок 0x04280000 (наши 0x04280030/34/38/3C/40/44)! Z50-CLKSTOP = 0x04280078+.
-Driver-хедеры на всё: udc.h, i2c.h, uart.h, wdog.h, pwm.h, audio (buzzer/pdm), **disp (osd_*, mipi.h — это недостающие «jdsdisp»-заголовки для LCD-задачи!)**, **ISP jds*-макросы (jdspro/r2y/shdr/ltm/iip/jp7/disp3a/cnr)**, pmu.h, ipcu.h.

### 10.3 m10v_mono/linux-bsp (DTS m8m)
usb2otg @0x2B020000 + 0x2B040000 (`socionext,f_usb20hdc_drc_lap`), EXS-база в DTS **0x2B110000** (RTOS-хедер даёт виртуальный 0x1B110000 — физическую базу на Z50 подтвердить S70L), hdmac USB-related @0x2B050000, genpd «socionext,m8m-pd» 9 доменов. ⚠️ Расхождение бита USB: m8m-код Linux b5 vs M10V-хедер b6/b7 — **сверить на живой Z50 S70L до/после включения USB в стоке**.

### 10.4 tron-forum BSP
Milbeaut-специфики НЕТ (RX65N/STM32H7-референсы); ценность — T-Monitor как образец отладочного монитора.

## 11. ТОП-20 «мы так ещё НЕ пробовали» (объединённо, по приоритету)

1. **USB2/USB3-подблоки EXSTOP-аналога Z50**: S70L-дамп 0x04281200-0x042812FF и 0x04281280+ (CKCTL/RCTL/ANPD/HFSEL/FSEL/IDVBUSCTL) в стоке vs SAPP; затем SAPP-запись последовательности «CKCTL → RAM_PD=0 → udelay(1) → DEBRSTX(VBUS/ID)» по семантике M10V-хедера (§10.1).
2. **SHELLCMD-таблица в EG 2.60**: скан на пары {указатель, ASCII-имя} (аналог GR4 10_SHELLCMD.bin) — готовые имена функций.
3. **PTP service wrap в EG 2.60**: опкоды 0x94FE/0x94FF + F0xx-сабопы; снапшот runtime PTP-таблицы (QEMU RAM-dump, записи ×28 Б).
4. **af_log на EG 2.60**: хук периодической задачи + кольцевой буфер + dump живых RAM-окон (LCD/кнопки/USB-структур) на карту.
5. **kprobe-гвард на dwc3** (когда будет shell) — отладка USB без перепрошивки.
6. **Дифф-пайплайн версий Z50** (cim-diffs-стиль): C2.10/2.50/2.60 — дифф модулей/строк/функций.
7. **Дормант hook-cell + trampoline** в EG 2.60 (5+ свободных ячеек искать по образцу wonder-lantern).
8. **arm_emulator-chroot** li/NISI-стека Z50 (qemu-arm + mock D-Bus).
9. **Card-module SDK Z50** (wonder-lantern-z5 образец): однажды патчнув MAIN — функционал карточкой Z50APP.BIN.
10. **Thumb-2 мини-ассемблер с Capstone-верификацией** для SAPP-вставок.
11. **Strict-stop + halt-window + session.json** в nikon-z50-display.c (D750-приёмы).
12. **Timer tick по 21-стадийной карте** (xtd1145) если EG-эмуляция висит в idle.
13. **ptrace-снятие init-цепочек** (ipctool-стиль) на нашем Linux → драйверы кнопок/тача/звука.
14. **Ghidra Version Tracking** EG 2.60 ↔ декомпилы M10V-соседей (BSim/FunctionID).
15. **movw/movt-xref + GC-аудит строк** в EG-sweep.
16. **PTP diff-реверс property/LUT канала Z50** (haotiandi-метод).
17. **Кросс-валидация T1/T2/T3** на сиблинг-прошивках (Z5/Z6/Z30/Zfc).
18. **DTB-скан в прошивке** (fdt magic) — карта памяти без дизасма.
19. **gdb-RSP вызов функций** с байтовой передачей аргументов (endianness-ловушка).
20. **`--selftest`-дисциплина + expect-профили** в нашем патчере (WonderLantern/LuoStickmin образцы).

## 12. Наши инструменты (каталог для воркеров)

| Инструмент | Путь | Назначение / вход→выход | Ограничения |
|---|---|---|---|
| build_sapp_linux.py | [`линукс/sapp/`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/linux-r1-r102/sapp) | SAPP.BIN <512Б (карта→LNXSTG по 128-Б запросам), BOOTLOG PIO, деinit-порядок resume-r8..r12 | пейлоад-лимит |
| run_kernel_unicorn.py | там же | Реальный zImage+DTB+initramfs в Unicorn (состояние после SAPP linux-r2); метки z50led=/z50log= | нет прерываний — стоп на первом ожидании |
| klog_v2.py / z50_service.py / read_z50_card.py | там же | Декодер KERNLOG.BIN v2; boot-mark сервис (MAILBOX 0xA0001000); чтение журналов карты (stdlib only) | — |
| sapp1-layout.json | там же | Карта: отвечают 0xA0000000-0xDFFFFFFF; zImage 0xa2000000, dtb 0xa8000000, initramfs 0xa8100000; LCD-планы @0xdfc00000 | — |
| exemu2/ex_feed.py | [`mv10/tmp/exemu2/`](../../tools/research-scripts/exemu2/) | Косимулятор EX MCU (STM32F4): подача кадров USART2 RX 0x40004400 (IRQ 38), CDSC_FLAG 0x2000F8C6, cmd landing zones | watch-точки вручную; нет таймеров |
| egdis/flow/boot_scan/ptrscan/xref.py | `mv10/tmp/` | Capstone-дизасм EG (VA=file+0x10020000); recursive-descent flood ARM+Thumb; сканы HWBOOT; поиск указателей на строки | хардкод путей — копировать и править |
| firewere/tools | [`firewere/tools/`](../../z50-ghidra/scripts/) | Ghidra-пайплайн: import_ghidra, gen_type_seed, reexport_typed, merge_atlas_symbols, check_tree, cc_check, build_image, qemu_recon_evidence | analyzeHeadless — не на сетевом диске |
| mv10/tools | [`mv10/tools/`](../tools/) | compare_irq_mb86s7x, dump_ranges, dump_sysconf, find_bl_xrefs, find_secondary_core_start, tron_media_inventory | под T-Kernel/M10V |
| nikon-z50-display.c + prepare_z50.py | [`emulator/emulator/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/emulator) | Модель QEMU (4945 строк): cortex-a15×2, catch-all z50_unknown_ops, SDHCI+SD, режим Z50_BOOTLOADER из HWBOOT-дампа, GPIO service-boot bit9 | нет strict-stop/halt-window/session.json (см. §5) |

## 13. Лакуны

- Физическая база EXSTOP/CHIPTOP на Z50 не подтверждена S70L (хедер даёт семантику; раскладка смещена); расхождение бита USB (b5 vs b6/b7) не разрешено.
- SHELLCMD/сервис-shell у Nikon — только аналогия (GR4/K3II/Sigma); нужен скан EG 2.60.
- service-wrap (0x94FE/FF) в EG 2.60 не проверен (у Z6II 1.70 подтвержден; набор F0xx-опций по версиям меняется).
- WonderLantern_z30-qemu/Fenestra host-код детально не разобран; Konamill-bot_x2d-cim-notes/PacoZhou1_Open-Hasselblad/duart38_Hazel-firmware — открыты только по именам (текстовые заметки).
- «34 stub-острова» из AF_FINDINGS — точное место не найдено (близкое: 21 CLICOMM-стаб AO-RPC + 13 handler'ов из 175 PTP-записей).
- Root на стоковой Z50 без перепрошивки не найден в открытых репо — только SAPP/S70L-направление и PTP-Unlock (NVRAM).

## 14. Внешние источники (веб)

OpenIPC ipctool (sensor-driver-extraction) — github.com/OpenIPC/ipctool; CHDK Ghidra Version Tracking — chdk.fandom.com;
Ghidra headless ARM issue #2293; kernel.org kprobes/kprobe_events; kernelnewbies KernelDebug;
Qiling — github.com/qilingframework/qiling; frida-gadget (pypi); RICOH OSS — ricoh-imaging.co.jp/english/products/oss;
binwalk/bingrep; CMSIS-SVD + cmsis-svd-data (SVD-хедеры; для EX MCU взять STM32F4xx.svd); Sigma fpSup — github.com/ijigen/fpSup;
U-Boot USB gadget Kconfig; Bootlin debugging guides; ARM NIC-400 TRM DDI0475 (GPV/FN_MOD).
