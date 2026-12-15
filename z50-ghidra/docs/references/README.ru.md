# Справочные записки: `docs/references/`

[English version](README.md)

Две архивных записки, перенесённые из рабочей среды: история первого полного прогона
Ghidra на арендованном сервере (2026-11-01) и записка о типизации дерева декомпилята
(2026-11-09, ярус B1) — что мешало компиляции декомпилята и как strict-метрика выросла с
52,2 % до 94,6 % после выноса ARM926. Обе сохранены с исходной формулировкой. Текущее
состояние инструментария и рецептов — в основных документах:
[ghidra-setup.ru.md](../ghidra-setup.ru.md), [pipeline.ru.md](../pipeline.ru.md) §5,
[how-it-was-found.ru.md](../how-it-was-found.ru.md).

Классы доказательности в записках: `[STATIC]`/`[S]` — выведено из байтов образа или
декомпилята; `[S + эмулятор]` — статика, подтверждённая прогоном в QEMU; `[HYP]` —
гипотеза. Полная легенда — в [корневом README](../../README.ru.md).

## Файлы

| Файл | Содержание |
|---|---|
| [ghidra-server.ru.md](ghidra-server.ru.md) / [ghidra-server.md](ghidra-server.ru.md) | «Полный анализ EG в Ghidra на арендованном сервере» (первоисточник 2026-11-01): управление прогоном, страница статуса, фазы, состав выгрузки, итог (47 052 функции), подводные камни машины и оговорка про SSH-ключ |
| [typing-b1.ru.md](typing-b1.ru.md) / [typing-b1.md](typing-b1.ru.md) | «TYPING-B1 — типизация дерева» (первоисточник 2026-11-09): аудит ошибок компиляции, тип `code`, сид типов таблиц ресайзера, Decompiler Parameter ID, variadic-функции, ARM-входы, опыт E-04 с выводом о прошивке ARM926, итоговые метрики run2/run3b |

## Использование

Записки — исторические источники: «как это было найдено и проверено». Рабочие рецепты — в
основных документах; пути `tools/…` в текстах соответствуют `scripts/…` этого репозитория
(примечание в шапке каждой записки). Повторить типизированный переэкспорт —
[typing-b1.ru.md](typing-b1.ru.md), §5.2.

## Зависимости

Записки ссылаются на те же инструменты, что и основной набор: Ghidra 12.2, JDK 25,
gcc-проверка ([`cc_check.py`](../../scripts/cc_check.py)), QEMU для опыта E-04 (модель — соседний репозиторий
[z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.ru.md)). Полная таблица —
[docs/dependencies.ru.md](../dependencies.ru.md), §1.

## Первоисточники

workspace: [`emulator\docs\research\GHIDRA-SERVER-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/GHIDRA-SERVER-RU.md), 2026-11-01
workspace: [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), 2026-11-09
