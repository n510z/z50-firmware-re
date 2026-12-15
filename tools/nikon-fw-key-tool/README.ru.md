# tools/nikon-fw-key-tool — ключи, расшифровка, пересборка контейнера

[English version](README.md)

Четыре скрипта и тест из серии исследований от 5 ноября 2026 года, которыми
работала вся расшифровка этого репозитория: восстановление/извлечение
XOR-ключей T1/T2/T3, расшифровка контейнера, пересборка legacy-образа с
корректными CRC и восстановление восьмибайтного ключа дайджеста заголовка.
Что за схемой стоит и как ключи восстанавливаются по пробелам — описано в
[`docs/xor-and-keys.ru.md`](../../docs/xor-and-keys.ru.md), устройство
контейнера — в
[`docs/container-format.ru.md`](../../docs/container-format.ru.md). Оригинал —
проект [WonderLantern/nikon-fw-key-tool](https://github.com/WonderLantern/nikon-fw-key-tool)
(см. благодарности в корневом README): пять файлов скопированы сюда дословно,
лицензия исходного проекта — GPL-3.0.

## Файлы

| Файл | Что это |
|---|---|
| [`decrypt_firmware.py`](decrypt_firmware.py) | Расшифровка контейнера; отклоняет существующий вывод, если замена не разрешена явно |
| [`extract_key.py`](extract_key.py) | Извлечение ключей: известное достаточное покрытие всех 256 блоков паддинга T3; используется в подсказках об ошибках |
| [`repack_firmware.py`](repack_firmware.py) | Пересборка legacy-образа Nikon с обновлёнными CRC и дайджестом заголовка |
| [`solve_signature_e7.py`](solve_signature_e7.py) | Восстановление восьмибайтного ключа дайджеста заголовка для legacy-образов Z 8 / Z 9 |
| [`tests/test_validation.py`](tests/test_validation.py) | Синтетические контейнеры; образы прошивки и восстановленные ключи не требуются |
| `LICENSE` | Текст GNU General Public License версии 3 из исходного проекта |

## Как запускать

Python 3, `numpy` — единственная внешняя зависимость (колонка импортов
`FILES.tsv`); тест импортирует `decrypt_firmware` и `repack_firmware` из
родительской папки.

```bash
python -m pip install numpy
python tools/nikon-fw-key-tool/decrypt_firmware.py --help
python -m pytest tools/nikon-fw-key-tool/tests/
```

**Пути рабочей станции:** ни один из 5 скриптов не несёт жёстко прописанных
путей — все пути передаются аргументами. **Образы прошивки:** ни один скрипт
не ссылается на включённые в репозиторий образы — расшифровка и пересборка
применяются к собственному стоковому файлу владельца камеры, которого в
репозитории нет и не будет.

## Статус

Исторические исследовательские скрипты: сохранены как запись того, как был
получен каждый результат (таблицы ключей, приём «голого» модуля по одному
module-CRC16, обход дайджеста); не сопровождаются. [`tests/test_validation.py`](tests/test_validation.py)
проверяет валидацию на синтетических контейнерах и не требует реальных
образов.

## Лицензии (факты)

Все пять файлов — дословные копии проекта WonderLantern/nikon-fw-key-tool
(<https://github.com/WonderLantern/nikon-fw-key-tool>, коммит
`33426e892afd329a3b366b73776bcf53b9ac4ee8`), распространяемого под GNU General
Public License версии 3; текст лицензии — `LICENSE` в этой папке. Своих заголовков
в скрипты не добавлялось. Лицензия репозитория — GNU GPL v3.0 или новее (файл [LICENSE](../../LICENSE) в корне репозитория);
эти пять файлов остаются под GPL-3.0.

| Файл | SHA-256 |
|---|---|
| [`decrypt_firmware.py`](decrypt_firmware.py) | `c569feeffc48d021e5875af96986b3a67681d3fa50890c7d183e5332159e8923` |
| [`extract_key.py`](extract_key.py) | `ac18d1ee37b58f248060f0e4e5782e472f0108c48a57d4ea4f7e130369bff654` |
| [`repack_firmware.py`](repack_firmware.py) | `97cc02da3d1fbf8f4ceb82c6d0e01ec45565e43294f9aa2f4a3018709bfc9909` |
| [`solve_signature_e7.py`](solve_signature_e7.py) | `c364d25d0bc25967a1219d2a08639ce4af470485994f5d300ac78bbb302524c5` |
| [`tests/test_validation.py`](tests/test_validation.py) | `80cf7a1451747f9a4bec310f50f53694f11f14e2c377a6486a9ae28f1211a535` |
| `LICENSE` | `230184f60bae2feaf244f10a8bac053c8ff33a183bcc365b4d8b876d2b7f4809` |

## Первоисточники

- workspace: [`z50-work`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/z50-work) — локальный клон
  `nikon-fw-key-tool`;
- даты файлов: 2026-11-05 (из `FILES.tsv`).
