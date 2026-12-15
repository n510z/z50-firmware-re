# A4: ассемблирует цикл парковки ядра-1 (выполняется из SRAM 0x04008C00 с выключенной MMU) и печатает
# машинные слова для встраивания в linuxapp.c. Совпадение слов проверяется test_linuxapp_unicorn.py.
# python -I -B park_stub.py
import struct
import keystone
PARK_ADDR = 0x04008c00
PARK_SOURCE = '''
    ldr r0, =0x04008ff8
    ldr r2, =0xbabebabe
wait:
    wfe
    dmb sy
    ldr r1, [r0]
    cmp r1, r2
    bne wait
    mov r1, #0
    str r1, [r0]
    dmb sy
    ldr r1, =0x04008ff0
    ldr r0, [r1]
    bx r0
    .ltorg
'''

def build():
    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    enc, _ = ks.asm(PARK_SOURCE, PARK_ADDR)
    return bytes(enc)

if __name__ == '__main__':
    code = build()
    print(len(code), 'bytes at %#x' % PARK_ADDR)
    print(', '.join('0x%08xu' % w for w in struct.unpack('<%dI' % (len(code) // 4), code)))
