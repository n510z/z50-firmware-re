# Первичные записки (references)

[English version](README.md)

Курированные первичные записки, на которых построены основные документы репозитория
([`../container-format.ru.md`](../container-format.ru.md), [`../usb-debugging.ru.md`](../usb-debugging.ru.md), [`../tkernel-os.ru.md`](../tkernel-os.ru.md)). Это
архивные копии из рабочей среды: русский текст сохранён как есть — это исторический
первоисточник; английская версия — полный перевод. Рабочие пути внутри записок
(`reports/…`, `output/…`, `zf-research/…`) относятся к исходной рабочей среде, а не к
этому репозиторию; первоисточник каждой записки указан в её шапке и в таблице ниже.

| Записка | О чём она | Дата | Первоисточник (рабочая среда) |
|---|---|---|---|
| [PTP-DEBUGGER](PTP-DEBUGGER.ru.md) · [en](PTP-DEBUGGER.ru.md) | Открытие служебного PTP-канала 0x94FD/FE/FF, WPD-транспорт без своего драйвера, разбор диспетчера подкоманд, сборка S69-dbg (FEE0–FEE2), план USB-отладчика | 2026-11-02 | [`emulator/docs/research/PTP-DEBUGGER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/PTP-DEBUGGER-RU.md) |
| [ZF-DONORS-REPORT](ZF-DONORS-REPORT.ru.md) · [en](ZF-DONORS-REPORT.ru.md) | Прошивки-доноры для 10 бит/H.265: загрузка и проверка Zf/Z50II/Z8/Z9, HEVC/VPU-маркеры, выбор доноров, честная оценка переносимости | 2026-11-12 | [`zf-research/REPORT-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/REPORT-RU.md) |
| [ZF-STAGE2-Z6-Z8-Z9-422](ZF-STAGE2-Z6-Z8-Z9-422.ru.md) · [en](ZF-STAGE2-Z6-Z8-Z9-422.ru.md) | Прошивки Z6 / Z8 / Z9 как доноры 10 бит и 8-битного 4:2:2 для Z50 (статический разбор) | 2026-11-12 | [`zf-research/STAGE2-Z6-Z8-Z9-422-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE2-Z6-Z8-Z9-422-RU.md) |
| [ZF-STAGE3-REGISTER-TRACE](ZF-STAGE3-REGISTER-TRACE.ru.md) · [en](ZF-STAGE3-REGISTER-TRACE.ru.md) | Параметры H.264 прослежены до аппаратных регистров 0x2407xxxx; формула регистра E30; побайтовое сравнение с Z6 | 2026-11-12 | [`zf-research/STAGE3-REGISTER-TRACE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE3-REGISTER-TRACE-RU.md) |
| [ZF-STAGE4-BUFFERS-HEVC-LIMITS](ZF-STAGE4-BUFFERS-HEVC-LIMITS.ru.md) · [en](ZF-STAGE4-BUFFERS-HEVC-LIMITS.ru.md) | Углубление: входные кадры Z50, адреса HEVC в Z8/Z9, HDMI Z6 и новая упаковка | — | [`zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE4-BUFFERS-HEVC-LIMITS-RU.md) |
| [ZF-STAGE6-CAPABILITIES-ISP-HDMI](ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md) · [en](ZF-STAGE6-CAPABILITIES-ISP-HDMI.ru.md) | Источник флагов VPU (сопоставление с Wave5), привязка буфера записи Z50 к пулу и ISP-обработчику, входы HDMI Z6, ограничения гипотезы новой упаковки | 2026-11-12 | [`zf-research/STAGE6-CAPABILITIES-ISP-HDMI-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE6-CAPABILITIES-ISP-HDMI-RU.md) |
| [ZF-STAGE8-CPU-ASICS-DRIVER](ZF-STAGE8-CPU-ASICS-DRIVER.ru.md) · [en](ZF-STAGE8-CPU-ASICS-DRIVER.ru.md) | CPU и старт EG (CP15/VBAR/MPIDR/CNTFRQ), что реально означают AH264Driver/H264EV1/SOFTUNE, чтения H.264-регистров, EX-контроллер STM32F4-семейства | 2026-11-13 | [`zf-research/STAGE8-CPU-ASICS-DRIVER-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE8-CPU-ASICS-DRIVER-RU.md) |
| [ZF-STAGE10-LIVE-USB](ZF-STAGE10-LIVE-USB.ru.md) · [en](ZF-STAGE10-LIVE-USB.ru.md) | Первый живой USB-снимок памяти Z50: опознание камеры, выборочное совпадение с образом S138, подтверждение распределителя ресурсов живыми данными, каналы и размеры узлов типа 0 | 2026-11-13 | [`zf-research/STAGE10-LIVE-USB-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE10-LIVE-USB-RU.md) |
| [ZF-STAGE11-RECORDING-HARDWARE](ZF-STAGE11-RECORDING-HARDWARE.ru.md) · [en](ZF-STAGE11-RECORDING-HARDWARE.ru.md) | Реальный цикл записи на подключённой камере: режим 9 вместо прежнего кандидата, каналы и размеры во время записи, скачанный MOV-файл с разбором SPS (H.264 High@5.1, 4:2:0, 8 бит) | 2026-11-13 | [`zf-research/STAGE11-RECORDING-HARDWARE-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/zf-research/STAGE11-RECORDING-HARDWARE-RU.md) |

Классы доказательности внутри записок соответствуют легенде репозитория
([CAM]/[QEMU]/[UNI]/[STATIC]/[HYP] — см. [README](../../README.ru.md)).
