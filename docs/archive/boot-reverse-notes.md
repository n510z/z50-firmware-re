# DSC BootLoader reverse notes (HWBOOT-4-2026-11-14.BIN)

[Русская версия](boot-reverse-notes.ru.md)

> Archival document. Original: Z:\proshivka\mv10\tmp\boot-reverse-notes.md, 2026-11-14.

Target: <workspace>/mv10/evidence/camera/HWBOOT-4-2026-11-14.BIN, 256 KiB, linked at base 0.
CPU: Cortex-A7 (MIDR 410FC075), GIC at 0x04300000 (dist) / 0x04008F00 (cpuif), NOR at runtime 0x10000000.

## Vector table (PROVEN)
- 0x00..0x18: `ldr pc,[pc,#0x18]` x7; 0x1c: `subs pc,lr,#4`
- Literals 0x20..0x38: reset=0x12650, undef=0x6c, SWI=0x68, pabt=0x70, dabt=0x74, IRQ=0x3c
- 0x6c/0x68/0x70/0x74/0x78 are `b .` loops; 0x3c = IRQ trampoline (vectors via table at 0x14000, VBAR=0x14000)
- Reset 0x12650 (ARM): if MPIDR!=0 -> core1 park loop 0x127ac (wfe on mailbox [0x04008ff8]==0xbabebabe, then clears it and jumps [0x04008ff0]).
- Primary: strap reg 0x0428201c bit 0x200 -> full init; else checks *0x10020000 (EG area) etc.
- Init: MMU/caches OFF first (0x1268c), later ON (0x126f8-0x12724: SCTLR M/C/I/branch-predictor), VBAR=0x14000,
  mode stacks from pool 0x127f8.. (SVC sp = 0x7f011248), mailbox 0x04008ff8, then bl 0x12ac0, bl 0xa8c8 (main).
- main 0xa8c8 -> body 0xb27c: calls 0xa908 (periph struct init), 0xab44, reg-init blocks, and 0xa244 = SD boot logic; returns OR of results.

## String references (PROVEN, method)
No absolute pointers and no MOVW. All refs are ARM ADR (`add rd,pc,#imm`). Full list (addr -> string):
0x9c40/9c68/9d54->0x9e54 "A:", 0x9d9c->0x9e58 ".BIN", 0x9de8->0x9e60 "\\", 0xa0b4->0xa3fc "0123456789ABCDEF",
0xa200->0xa424 "DSC-FW not exist..", 0xa210/0xa5ac->0xa438 "Deinit failed..", 0xa30c->0xa454 ",Card Initialize failed..",
0xa314->0xa470 "Card not exist..", 0xa328->0xa484 "SAPP", 0xa334->0xa48c "File Search failed..",
0xa348->0xa4a4 "File not exist..", 0xa35c->0xa4b8 "File Size invalid..", 0xa36c->0xa4d0 " : ",
0xa390->0xa4d4 " bytes.\n", 0xa3ac->0xa4e0 "File Open failed..", 0xa3f4->0xa4f4 "File Information Read failed..",
0xa530->0xa6e4 "Program Load to 0x", 0xa594->0xa6f8 " - failed..", 0xa59c->0xa708 " - done.",
0xa5cc->0xa714 "File Information invalid..", 0xa624->0xa730 "\n\n*** DSC BootLoader <Ver." etc.
Pools: 0xa410=0x00100040, 0xa414=0xffff0040 (record addr window), 0xa418=0x7f003860 (driver struct),
0xa41c=0x7f000000, 0xa420=0x10020000 (EG fw), 0xb38=0x7f002288 (SD driver obj).

## SD boot function 0xa244 (PROVEN, ARM)
- banner 0xa5d8; card init 0x9bd8 (0x9a0c + 0xc0b4); fail -> 0xa30c print + 0xa5d0/0xa6b4 LED blink loop forever
- gate: 0x18c8 = GPIO [0x2B000010] bit8: clear -> mount path (INFERRED: card-detect, 1 = no card)
- mount: 0x9c04(0): drive slot *(0x7f003850), f_mount "A:" via 0xe6e6 with work bufs 0x9b14/0x9b58/0x9b8c
- mount fail -> ",Card Initialize failed.." + blink; gate==0 -> [0x7f003860]==0 -> "Card not exist.." -> 0xa1ec (EG boot)
- FILE SEARCH 0x9d28(out=sp, pat="SAPP"(len4), out_size=&[sp+0x50]):
  opendir "A:" (root), readdir FILINFO{SFN +0, LFN(UTF16) +0xe, attrib +0x20e, fsize +0x214};
  match: strncmp(SFN,"SAPP",4)==0 && strcmp(SFN+strlen(SFN)-4,".BIN")==0 (case-sensitive, FatFs-style);
  first match wins; path = "A:"+"\"+(LFN low bytes if [sp+0xe]!=0 else SFN); size = fsize
- fail(rc<0) -> "File Search failed.." + blink; not found (name[0]==0) -> "File not exist.." -> EG boot (a1ec)
- size <= 0x10 -> "File Size invalid.." + blink (cmp #0x10; bls). size must be >= 17 (payload>=1)
- print path, " : ", decimal size, " bytes.\n"
- open (0xd2f4, mode 0); fail -> "File Open failed.." + blink
- seek(fh, size-0x10, SEEK_SET); read(fh, sp+0x54, 16, &br); fail -> "File Information Read failed.." + blink
- parse 0xa0e4(trailer=sp+0x54, payloadsize=size-0x10) -> loadaddr or 0

## Trailer record 16 bytes (PROVEN, parser 0xa0e4)
+0..3 : ASCII "SAPP" (exact bytes 53 41 50 50; compared byte-wise, case-sensitive)
+4..7 : word32 LE load/entry address (ldr r3,[r2])
+8    : byte, MUST == 3
+9    : byte, MUST be 0 or 3
+0xA..0xF: NOT CHECKED (padding/free)
Validity window for loadaddr A with payload size S (=filesize-16):
  if A < 0x40000000: valid only if A >= 0x00100040 AND A+S-1 > 0xFF000000 (practically impossible) => effectively INVALID
  if A >= 0x40000000: valid iff A+S-1 <= 0xFFFF0040 (and the first test also requires A+S-1 > 0xFF000000 OR ... see note)
  NOTE exact logic: early-return-loadaddr if (A>=0x00100040 AND A+S-1 > 0xFF000000) OR (A>=0x40000000 AND A+S-1 <= 0xFFFF0040); else return 0.
  Practical rule: 0x40000000 <= A and A+S-1 <= 0xFFFF0040.
No CRC/checksum anywhere in this flow. Size field: none (size comes from FAT directory entry).

## Load & jump (PROVEN)
- print "Program Load to 0x" + hex8 uppercase of loadaddr (0xa07c, digits 0xa3fc), newline
- seek(fh,0); read(fh, dst=loadaddr, len=S, &br); close
- if ret!=0 or br!=S -> " - failed.." + blink; else " - done."
- 0xa17c deinit: print \n, clean+inv D-cache (0x1293c), DISABLE MMU+D+I cache+branch pred (0x12a18: SCTLR bic 1,4,0x1000, ISB),
  TLBIALL (mcr c8,c3,0), unmount FS (0x9c60) if driver present, card deinit (0x9bf0->0xc0e8), fail -> "Deinit failed.."+blink
- 0x12a5c(loadaddr): [0x04008FF0]=loadaddr (core1 entry); 0x12bc0: [0x04008FF8]=0xbabebabe, DSB, SEV; bx r4 (ARM if bit0=0, Thumb if 1)
- Payload entered on BOTH cores (core0 via bx, core1 via mailbox); SVC mode, A/I/F masked, MMU/caches OFF, TLB invalid,
  VBAR=0x14000, GIC enabled, sp=0x7f011248-ish; r0/r1 clobbered; lr=0xa5bc (loader epilogue returns if payload returns)
- payload that RETURNS falls back to loader epilogue -> 0xa244 returns -> main -> reset path tail (bl 0x12a80 etc.)

## Failure/LED (PROVEN code / INFERRED LED pin)
0xa6b4: infinite loop toggling via 0x15f4(dev,1)/0x15f4(dev,0) with delay 0x740(0x6e) (timer at 0x02CDDC00). = LED BLINK FOREVER.
All "*failed.."/"invalid.." ends go print + 0xa6b4. "File not exist.." instead goes to EG normal boot (a1ec):
  a1ec: *0x10020000 (EG fw word): 0 or -1 -> "DSC-FW not exist.." + blink; else deinit then 0x12a5c(0x10020000) -> boots EG fw.

## Memory map info from HWPROBE-4
DRAM window 0x80000000-0xFFFFFFFF (sections attrs 14422/14426, mirrors; RAMWRITE OK at 0xD2AC9000/0xE2/E2/FFEC9000).
NOR runtime 0x10000000. Loader SRAM 0x7F000000..~0x7F030000. Valid+RAM-safe load address: e.g. 0x81000000.

## RECIPE (E)
File: root dir of FAT card, SFN "SAPP.BIN" (uppercase, 8.3, no LFN needed) - any "SAPP"+[0-4 more chars]+".BIN" works (case-sensitive).
Layout: [payload bytes (S)][trailer 16B]: "SAPP" + LE32(loadaddr) + 03 + 00 + 6x any.
Example loadaddr 0x81000000 -> trailer = 53 41 50 50 00 00 10 81 03 00 00 00 00 00 00 00
filesize = S + 16, S >= 1. Payload entered at loadaddr (ARM if even/Thumb if bit0 set), both cores, flat physical map.

## Provenance

- `<workspace>` — the research workspace [`Z:\proshivka`](https://github.com/n510z/z50-open-gate/blob/main/collection/README.md) (not part of the repository).
