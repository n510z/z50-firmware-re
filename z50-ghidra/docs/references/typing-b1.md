# TYPING-B1 — typing the decompile tree: what blocked compilation and what was done

[Русская версия](typing-b1.ru.md)

> Archival document. Original: [`Z:\proshivka\firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), 2026-11-09.
> The `tools/<name>.py` paths in the text are the `scripts/<name>.py` scripts of this repository;
> `tools/ghidra-server/` and `tools/arm926/` are `scripts/local/` here.

Date: 2026-11-09. Tier B1 of the [GAPS-AND-IMPROVEMENT-PLAN-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/GAPS-AND-IMPROVEMENT-PLAN-RU.md) plan (document not included
in the repository). The metric is `tools/cc_check.py` (gcc `-fsyntax-only`, gnu89, sample of
500 files, seed 42). This is a metric of the syntactic integrity of the decompile, not of
"link readiness".

## 1. Diagnosis (audit before the changes)

`tools/cc_error_audit.py --n 500` on the tree from the `out4` export (2026-11-07):
**strict 52.2 %** (261/500). Error classes:

| Class | Count | Nature |
|---|---|---|
| too few arguments | 99 | Ghidra derived **a different number of parameters** of one function in the definition and at the call sites |
| too many arguments | 86 | same + indirect calls through the wrong `code` type (see §2) |
| undeclared | 18 | rare names (`uRam…`, `switchD_…`, local `_local_N`) |
| invalid use of void | 18 | a function without a return value whose result is used |
| conflicting types | 13 | prototype and definition disagree |

**Conclusion: the bottleneck is not data types.** Almost no undeclared `DAT_*` remain
(`build/data_decls.json` covers them). Error #1 is **function-signature desynchronisation**:
~3/4 of all errors. This cannot be fixed honestly by text editing. Ghidra itself must agree
the parameters across all call sites. That is what the **Decompiler Parameter ID** analyser
does, and in the previous runs (2026-11-01, 2026-11-07) it **did not run**: it is absent from
the auto-analysis time table of `headless.log`.

## 2. Fix 1 — the `code` type (without Ghidra) ✅

`firmware/include/ghidra_types.h` declared `typedef void (*code)(void);` — a POINTER to a
function without arguments. In Ghidra's output `code` is a **function type** of unknown
signature, and `code *` is a pointer to it:
`(**(code **)(obj + 0x18))(a, b)` means "take the function pointer from the field and call it".
The old typedef added an extra dereference level (the C text misrepresented the meaning of the
code) and forbade arguments.

Now: `typedef undefined4 code();` — a function without a prototype (gnu89), return in r0
(Ghidra writes `uVar1 = (*(code *)p)();`). Ghidra's byte artefacts `code cVarN;` / `(code)0x1`
(the way it types bytes from the code area) are fixed by `cc_check.prepare_text` **in a copy**
of the text → `undefined1`; the tree is not touched.

Effect: **52.2 → 55.2 % strict** (+15 files out of 500); "too many arguments" 86 → 69.
Regressions: src_check 19/19, the EG-RECON build, selftest PASS, diff-funcs 2692/2692.

## 3. Fix 2 — type seed: the resizer tables ✅

`tools/gen_type_seed.py` placed the structure of a T1 filter RECORD (0x178 bytes) at address
`0x1136e4dc`. The stock bytes show that there is a **table of 17 area descriptors
`{base, count}`** (the same for `0x1136e564` for T2 and for `0x1136e828` for T3), as in
[P4-TABLE-MAP-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/P4-TABLE-MAP-RU.md) (document not included in the repository). Ghidra complained
"Conflicting data 1136e4dc..1136e653". Now `Z50StageAreaDesc[17]` is placed at these
addresses, and `Z50ResizerT1Record`/`T2Record` are definitions without an address.
In the 2026-11-09 run all three tables applied without conflicts.

## 4. Fix 3 — Ghidra re-export with Decompiler Parameter ID

The `tools/reexport_typed.py` pipeline (seeds → auto-analysis → export → tree rebuild):
- `+ preScript Z50ParamIdOn.java` — enables Decompiler Parameter ID;
- 13 GB heap (`GHIDRA_HEADLESS_MAXMEM`; the default 2 GB was the cause of the multi-hour
  old runs);
- the Ghidra project, cache and temp files live in `%USERPROFILE%\z50-ghidra\` (outside `Z:`
  and outside `AppData`). From a packaged app (MSIX) writes to `AppData` are virtualised,
  and OSGi Felix fell with "The data file must be inside the data dir";
- the toolchain is looked up in `ori/.toolchain/reverse/{ghidra_12.2_PUBLIC, jdk-25…}`.

Run of 2026-11-09 (run2): analysis 3014 s, of which **Decompiler Parameter ID 2034 s**
(the row was absent from the time table in the previous runs). Result — §5.

## 4a. Arity map: where "too few/many arguments" come from

The new `tools/arity_report.py` compares the arity of the DEFINITION of each `FUN_x` with
the histogram of arities at ALL call sites (the bracket parser from `proto_consensus.py`).
The tree before the re-export (out4):

| Class | Functions | Wrong call sites |
|---|---|---|
| consistent (all calls = definition) | 18 501 | 0 |
| def_differs (calls agree with each other, definition differs) | 12 365 | 41 380 |
| spread (calls disagree among themselves) | 2 469 | 23 681 |
| **total** | 33 335 | **65 061 of 184 523 (35.3 %)** |

`def_differs` is cured by the signature in the Ghidra database (Parameter ID). The header of
every tree file shows there was no signature in the database: `Signature: undefined FUN_x(void)`
with a body `undefined4 FUN_x(undefined4 param_1)`. `spread` is analysed below.

## 4b. Variable-argument (printf-like) functions [STATIC]

The most-called "spread" functions have the ARM AAPCS variadic prologue: r(N)..r3 are spilled
to the stack right next to the stack arguments, and the address of the first one is passed on
as a `va_list`:

```c
void FUN_11a04a80(undefined4 param_1, undefined4 param_2, undefined4 param_3, undefined4 param_4) {
  uStack_c = param_2; uStack_8 = param_3; uStack_4 = param_4;
  FUN_11aec768(auStack_78, 0x60, param_1, &uStack_c);   /* vsnprintf(buf, 0x60, fmt, ap) */
  ...                                                   /* -> log output */
}
```

Ghidra treats such functions as 4-argument, while the call sites pass 1–16 arguments.
`tools/detect_varargs.py` looks for this pattern (`uStack_4 = param_4` + a step-4 chain +
`&first`), plus empty stub loggers (`return;` with a floating arity and a string as the first
argument) → `build/varargs.tsv`. **28** found (without functions that already have stack
parameters in the definition). Check at the call sites: no call passes fewer named arguments
than declared (except one). The main ones:

| Address | Name. | Call sites | Call arities | What it is |
|---|---|---|---|---|
| 0x11a04a80 | 1 + … | 740 | 1–16 | log-printf: vsnprintf(buf 0x60) → output |
| 0x10172e70 | 2 + … | 570 | 2–18 | sprintf(buf, fmt, …) (formatting core 0x101aea1e) |
| 0x11af081c | 1 + … | 418 | 1–9 | disabled logger (empty body) |
| 0x11a7d414 | 1 + … | 227 | 1–9 | printf → vsprintf(buf 260) → 0x11a04a80 |
| 0x102116d4 | 3 + … | 189 | 3–10 | variadic with 3 named |
| 0x11aac558 | 1 + … | 154 | 1–7 | log |
| 0x101aaf4a | 1 + … | 116 | 1–34 | settings log |

`Z50VarArgs.java` (postScript before the export) sets `named × undefined4 + ...` on these
functions with the USER_DEFINED source — the decompiler then prints the call sites with the
actual number of arguments, and in C that is a legal variadic call.

## 4c. ARM functions mislabelled as Thumb [STATIC]

The atlas (`eg_atlas.py`) only looks for Thumb entries. Of the 419 "Unable to resolve
constructor" messages in the Ghidra log most were ARM instructions decoded as Thumb:
`f9 ff ff 1a` = ARM `bne`, `ff eb …` = ARM `bl`. `tools/ghidra-server/fix_entries.py`
(here `scripts/local/fix_entries.py`) finds **129 entries** with an ARM prologue
(`push {…,lr}` = E92Dxxxx, 4-aligned, the next 4 words with ARM conditions): 36 — the
T-Kernel core 0x1003xxxx (cpu_support, cache: `mrc p15`), 90 — the library 0x11ab–0x11bf.

Why the old seed did not fix this: `Z50FullSeed` disassembled ALL entries as Thumb, and
`Z50TypeSeed` then tried to switch TMode. Where instructions already exist Ghidra throws
`ContextChangeException`, and the exception was swallowed: the log showed `arm=0 (skipped 1)`,
i.e. even `memcpy_arm` 0x10172FB4 went as Thumb. Now:
- `Z50FullSeed.java` takes a 3rd argument `arm_entries.txt` and disassembles ARM entries in
  ARM mode BEFORE the Thumb entries. Atlas Thumb entries that fall inside ARM code are false
  (23 of them) and are skipped;
- `Z50TypeSeed.java` no longer sets Thumb over an ARM entry or already decoded instructions;
- `gen_type_seed.py` adds `build/arm_entries.txt` to `arm_entries`.

A separate atlas defect (not fixed, ambiguous): ~80 entries sit 2 bytes before the function,
on the `bx lr`/`b.n` of the previous one (`70 47 | 2d e9 …`). Many have a BLX to them, and the
word `e92d4770` is a valid ARM push, so the automatic shift is disabled.

## 4d. Calls "into data": the 0x1197xxxx–0x11afxxxx area [STATIC] + hypothesis

~1 090 functions of the tree are `halt_baddata` or entries into the middle of a function
(`unaff_*`, `in_ZR`), with **~6 900 call sites** to them. Some are the ARM code of §4c. The
core of the rest are calls from module 0x11b0–0x11bf:
- `FUN_11974700` (816 BL) — at this address the image holds the table `{ptr, 1, 1}`, not code;
- `FUN_119f9394` (821 BL) — the middle of the Thumb function 0x119f9350;
- from 0x11bx: local targets land in a real prologue in 62 % of cases, while targets in
  0x119x land in 3 of 1 295, in 0x11ax in 15 of 1 358.

Checked and **refuted**: "module 0x11bx is linked under a different address". Scanning
offsets over 23 095 verified entries (with a `push` prologue) produced no peak: at most
24 targets out of ~1 300.

### 4e. Experiment E-04: the answer — it is the second processor's firmware, ARM926 [STATIC: emulator]

**Emulator** (`tools/e04_island_probe.py`, QEMU, stock C2.60, reads through the gdbstub with
translation over the live page tables; `build/e04-report-*.json`):
- 0x11960000–0x11c00000 during operation **matches the image byte for byte** (at the task
  0x100531bc checkpoint and after 20–30 s), everything is mapped → the hypothesis "during
  operation there is different code / remapping" is **refuted**;
- breakpoints on the "bad" targets (0x11974700, 0x119746b4, 0x11975578, 0x119840c4,
  0x119f9394) and on the "hot" functions of the area (0x11a04a80, 0x11aec768, 0x11b7f37c,
  0x11a7d414, 0x11aac558, 0x119f9350) — **not a single hit**: the main CPU never executes
  this code.

**Static analysis:**
- in the callgraph the main code 0x10020000–0x10560000 calls the 0x119a–0x11c0 area only
  6 times (references to the tables of double coefficients in 0x119a0000–0x119a9xxx), while
  inside the area there are thousands of edges: an isolated "island";
- strings inside: `Booted ARM926 Firmware[Ver.%02u.%02u.%02u].`,
  `**** !! ARM926 exception !! ****`, `Arm926IpcuService.c`,
  `CArm926IpcuService_SendToTheOther`, its own `SdDriver.c`, `GpioDriver.c`,
  `UartDriver.c`, `TimerDriver.c`, `I2cDriver.c`, `IpcuDriver.c`, WLAN/network
  (`<WLanSsid>`, `_ptp._tcp.local`, `TcpSocket.c`);
- **the ARM vector table at 0x119ec030** (`ldr pc,[pc,#0x18]` ×5, `b .`, literals reset
  `0xc1000060`, handlers `0xc11035f0…0xc11041a0`);
- **the loader in the main code is task 0x102f9874** (created at 0x102f98ec, flag `"AM926EF"`
  0xc1d49418):
  ```
  copy(0xc1000000, 0x119ec030, *(u32*)0x11c32ef0)   ; 0x101c364e, size 0x246ec0
  copy(0x04008000, 0x119ec030, 0x40)                ; vectors into the ARM926 boot SRAM
  ```
  then the flag and resource 0xe8 (releasing the reset, 0x101d961c/0x101d9616).

**Conclusion.** 0x119ec030–0x11c32ef0 (2.3 MB) is the firmware image of the ARM926, linked
under **0xc1000000–0xc1246ec0** in the ARM926 address space; the main CPU only copies it. In
the tree these ~10 900 functions (modules 0x119x-hi, `drivers/soc` 0x11ax, 0x11bx) were
analysed as Cortex-A code at the image addresses — therefore:
- the absolute literals `0xc1xxxxxx` inside them point nowhere (in the main CPU's address
  space 0xc1xxxxxx holds its own data);
- part of 0x11b00000–0x11b7ffff calls **1 030 addresses 0xc0e1485c–0xc0ffc464** of the ARM926
  space (4 460 `BL`, top `0xc0f886d0` — 816 times). This code is absent from EG; Ghidra
  recomputed the relative `BL` at the image addresses and they fell into the main CPU's
  tables (0x11974700 = 0xc0f886d0 at the ARM926). Where the ARM926 gets this code (ROM,
  another firmware partition) is not established;
- the variadic functions of §4b at 0x11a04a80/0x11a7d414/0x11aac558/0x11af081c are ARM926
  loggers, not main-CPU ones (the signatures are right, the ownership is different).

**Done (2026-11-09):** the blob was split out into a separate Ghidra program (base
0xc1000000) and a separate tree `firmware/auto-arm926/`; inside it another Thumb-2 section of
a different core was found. Details: ARM926-RU.md (document not included in the repository).
The main-CPU tree after the split-out: 37 539 functions, strict 94.6 %, arity mismatches 0,
`halt_baddata` 18.

## 5. Results

The metric is `cc_error_audit.py --n 500` (seed 42), strict = the file compiles together with
all prototypes (`all_protos.h`) and data declarations.

| Step | strict | too few/many args | Comment |
|---|---|---|---|
| original tree (out4, 2026-11-07) | 52.2 % | 99 / 86 | |
| + `code` type (§2) | 55.2 % | 100 / 69 | |
| + re-export with Parameter ID (run2), as is | 0 % | — | the common header did not compile (see below) |
| + fixed header generators | 82.2 % | **0 / 0** | 45 "invalid use of void" |
| + unknown return = `undefined4` | **92.6 %** | 0 / 0 | the remainder — artefacts (§6) |

The arity map after the re-export (`arity_report.py`): of **186 466** call sites with a
definition in the tree, **8** disagree. Before, tens of thousands disagreed (the figures of
§4a are inflated: the parser counted `f()` as one argument, fixed in `split_args`
`proto_consensus.py`; the order of magnitude is the same).

What had to be fixed in the generators so that the new export compiles:
- `ghidra_types.h`: `#include <stddef.h>` — Ghidra now writes `size_t` in signatures;
- `gen_type_seed.py` → `tk_defs.h`: full definitions of the seed structures (`Z50*`) with
  padding to the offsets and a size check; `ptr` is a 32-bit `unsigned int` (the syntax check
  runs with a host x86_64 gcc, where `void *` = 8 bytes);
- `import_ghidra.py`:
  - names that Ghidra gave to functions in different places (`caseD_4` — functions on `switch`
    labels) do not go into the common header: the prototype is ambiguous;
  - if the Ghidra database has return `undefined` (unknown) and the body is printed as `void`,
    both the definition and the prototype get `undefined4` ("r0 is read, the type is unset"):
    call sites read r0;
  - the thunk prototype takes the return type from the thunk definition, not always `void`.

Regressions: `check_tree` 47 749/0, `src_check` 19/19.

**Caveat about run2.** In it the loggers and `sprintf` were not yet marked variadic, and
Parameter ID "levelled" their call sites to 4 arguments. It compiles cleanly, but the
`printf` arguments after the 4th are lost in the text. This is fixed by run3b (§4b, §4c).

> **Result after the ARM926 split-out (§4e):** `firmware/auto` = run3b without the ARM926
> blob and without artefacts in data — 37 539 functions, strict **94.6 %**, arity mismatches
> **0**, `halt_baddata` 18. The table below is the state before the split-out.

### 5.1 Final run run3b

run3b = run2 + ARM entries (§4c) + variadic (§4b). Analysis 3990 s, export 47 791 functions
(42 more: the ARM functions), 4 threads.

| Metric | run2 | **run3b** |
|---|---|---|
| strict cc-check (500, seed 42)* | 92.6 % | **92.2 %** |
| call sites not matching the definition | 8 of 186 466 (but loggers truncated to 4) | **122 of 188 244**, loggers with the real argument counts |
| functions with "DECOMPILE FAILED / Unable to resolve constructor" | 136 | **46** |
| functions with `halt_baddata` | 957 | 963 (the 0x119x area, §4d, E-04) |

\* the sample depends on the file count (47 749 vs 47 791), so the 0.4 pp difference is
sample noise, not a regression.

Example: `FUN_11a04a80(undefined4 param_1, ...)` (log-printf), 798 call sites with 1–18
arguments. In run2 all of them were `FUN_11a04a80(a, b, c, d)`.

Of the 122 remaining mismatches almost all are functions in 0x119b0000–0x119bffff (the same
area as in §4d) and 0x11b2xxxx.

**The old tree** is kept next to it: `firmware/auto.prev-2026-11-07`,
`firmware/protos.prev-2026-11-07`. Delete when the new one is verified.

### 5.2 How to reproduce

```bash
python tools/reexport_typed.py --threads 8
```

(In this repository: `python scripts/reexport_typed.py --threads 8`.)

The script does it all itself: builds `entries.tsv` from the atlas → `fix_entries.py` (ARM
entries → `build/arm_entries.txt`) → `gen_type_seed.py` (structures, tk_*, ARM) → Ghidra
(Z50FullSeed + ARM, Z50TypeSeed, Z50ParamIdOn, analysis, Z50VarArgs over `build/varargs.tsv`,
Z50FullExport) → `import_ghidra.py --fresh`. After it: `gen_data_protos.py`, then the
measurement `cc_error_audit.py --n 500` and `arity_report.py`. Refresh the variadic list with
`detect_varargs.py` on the new tree. Time on this machine (8 threads, 19.7 GB): analysis
~50–65 min, export ~40–60 min.

## 6. What remains

- ARM926: module names from the driver strings, string labels, the base of the Thumb-2
  section — ARM926-RU.md (document not included in the repository) §5.
- The cc-check remainder (39 of 500): `undeclared` (`uRam000000xx`, `switchD_*`,
  `_local_N`, `register0x…`), dereferencing `undefined4`, unsized arrays — decompilation
  artefacts, point by point.
- Atlas entries 2 bytes before the function (~80, §4c) — to be resolved manually by BLX.
- The types of context fields (`ctx+0x…`) — next step: structures from
  `include/fw/contexts.h` into the seed (`STRUCTURES` in `gen_type_seed.py`), as already done
  for `Z50PtpSubcmdEntry` and others.
- C library: the names `sprintf` 0x10172e70, `vsnprintf` 0x11aec768,
  `vsprintf` 0x11aec744, log-printf 0x11a04a80/0x11a7d414 are still [STATIC] hypotheses from
  the body; after cross-checking — into `symbols/verified.json`.
