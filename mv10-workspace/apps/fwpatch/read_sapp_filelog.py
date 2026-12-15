"""Decode the single-sector SAPP PIO journal; Python standard library only."""
import argparse
import json
import struct
import sys
from pathlib import Path

STAGES={
    0:'Лог ещё не записан камерой: это исходный файл-заготовка.',
    2:'Запись PIO началась; следующая операция — снимок CPU/PLL. Если это последняя отметка, возможен также отказ проверки записи.',
    0x12:'Снимок CPU/PLL получен; дальше — проверка исходных байтов WN.',
    3:'Байты WN совпали; дальше — копирование 7 МиБ NOR в DDR.',
    4:'Копирование завершилось; дальше — побайтовое по словам сравнение NOR и DDR.',
    5:'Все 7 МиБ копии совпали; дальше — применение RAM-патчей.',
    6:'RAM-патчи применены. Диагностика завершена; эта сборка намеренно не запускает прошивку.',
    7:'resume: лог закрыт перед передачей управления (в resume-r1 это последняя запись; в resume-r2 дальше отметки 8, 9, A, B, если карта ещё отвечает).',
    8:'resume: облегчённая деинициализация бутлоадера выполнена (TLB, счётчик остановлен, GIC выключен); карта ещё питается.',
    9:'resume: 0xa838 (передача контроллеров DDR) пройдена целиком. Дальше — пролог WN.',
    0x1f:'resume-r10: копия кода в загрузочной SRAM 0x04008000 не совпала — эта память не годится; остановка (диод: код 9).',
    0x13:'resume-r11: окна адресов DDR прошивки записаны (0x80000000 и 0xC0000000 по 1 ГиБ); дальше — проверка DDR.',
    0x11:'resume-r10: работа продолжается из загрузочной SRAM 0x04008000; дальше — хвостовые записи 0xa838.',
    0x5c:'resume-r10: хвост 0xa838, запись 1 из 4 ([0x20021004]=0) выполнена.',
    0x5d:'resume-r10: хвост 0xa838, запись 2 из 4 ([0x20041004]=0) выполнена.',
    0x5e:'resume-r10: хвост 0xa838, запись 3 из 4 ([0x20020000]=1) выполнена; дальше [0x20040000]=1 и отметка 9.',
    0x10:'resume-r8: 0x854 выполнена ([0x28000000]=0, как в штатном пути); лог пишется с временным возвратом 7. Дальше — 0xa838 по частям.',
    0xa:'resume-r2: пролог WN выполнен. PLL — перед 0x10020394.',
    0xb:'resume-r2: 0x10020394 вернулась. resume-r3: 0x100235d0(0,1) вернулась. PLL — после вызова.',
    0xc:'resume-r3: 0x10023cc4(1) — инициализация DDR канала 1 — вернулась. PLL — после вызова.',
    0xd:'resume-r3: 0x100235d0(0,2) вернулась. PLL — после вызова.',
    0xe:'resume-r3: 0x10023cc4(2) — инициализация DDR канала 2 — вернулась; 0x10020394 пройдена целиком. Дальше без записи: 0x854, питание карты, повторная копия, запуск.',
    0x40:'resume-r5: проверка DDR завершена; результат — в ddr_scan (good/bad: адреса точек).',
    0xee:'Не совпали исходные байты WN или данные копии DDR. Выполнение остановлено.'}
NAMES=['magic','stage','SCTLR','TTBR0','CPSR','ACTLR','PLL1_enable','PLL1_status',
       'PLL2_enable','PLL2_status','failure_r0','failure_r1','failure_r2','failure_r3','failure_r4','checksum']

def decode(data):
    if len(data)!=512:raise ValueError('Ожидается BOOTLOG.BIN размером 512 байт')
    words=struct.unpack('<16I',data[:64])
    if words[0]!=0x31474c53:raise ValueError('Неверная сигнатура SAPP filelog-r1')
    nonce=struct.pack('<4I',0xc7461e9a,0x40d258b3,0xb9a17562,0x8ec034df)
    if data[-16:]!=nonce:raise ValueError('Повреждена метка файла')
    stage=words[1]
    if stage and sum(words)&0xffffffff:raise ValueError('Контрольная сумма не совпала: запись могла оборваться')
    meaning=STAGES.get(stage,'Неизвестная отметка')
    if 0x50<=stage<0x50+len(A838_PARTS) and stage not in STAGES:
        i=stage-0x50;base,fn=A838_PARTS[i]
        meaning=(f'resume-r8/r9: часть {i+1} из {len(A838_PARTS)} 0xa838 вернулась (0x{fn:x} для 0x{base:08x}). '
                 'Если это последняя отметка — зависла следующая выполняемая часть '
                 '(r8: часть 7 на 0x2002c800 зависает; r9 пропускает части 7 и 12).')
    if 0x20<=stage<0x40:
        meaning=(f'resume-r5: проверка DDR, начата запись точки {stage-0x20} (0x{ddr_point(stage-0x20):08x}). '
                 'Если это последняя отметка — обращение к этой точке, вероятно, повесило шину.')
    result=dict(stage=stage,meaning=meaning,
                registers={n:f'0x{v:08x}' for n,v in zip(NAMES,words)},
                caveat='Последняя запись — нижняя граница прогресса. Остановка могла быть и на следующей записи/проверке SD.')
    if 0x50<=stage<0x60 or stage==9 or 0xa<=stage<=0xe or 0x20<=stage<=0x40:
        result['a838_timed_out']=[f'часть {i+1}: 0x{A838_PARTS[i][1]:x} для 0x{A838_PARTS[i][0]:08x}'
                                  for i in range(len(A838_PARTS)) if words[14]>>i&1]
    if stage==0x40 or stage in (7,8) and words[10]|words[11]:
        good,bad,first,value=words[10:14]
        result['ddr_scan']=dict(good=[f'0x{ddr_point(i):08x}' for i in range(32) if good>>i&1],
                                bad=[f'0x{ddr_point(i):08x}' for i in range(32) if bad>>i&1],
                                first_bad=f'0x{first:08x}',value_there=f'0x{value:08x}')
    return result


# 0xa838's ROM parts (build_sapp_filelog.A838_PARTS): (block, function); bit i of word 14 = timed out.
A838_PARTS=[(0x2002e000,0xa7f0),(0x2004e000,0xa7f0)]+[(c+o,0xa778) for c in (0x20020000,0x20040000)
                                                     for o in (0x8800,0x9800,0xa800,0xb800,0xc800)]

def ddr_point(i):
    return 0x80000100+(i<<26)

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path)
    args=parser.parse_args()
    print(json.dumps(decode(args.file.read_bytes()),ensure_ascii=False,indent=2))
