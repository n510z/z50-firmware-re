# How everything was found: tools, images, search techniques, verification

[Русская версия](how-it-was-found.ru.md)

This document is the story of how the Nikon Z50 (EXPEED 6, C2.60) firmware research was
built: which tools were installed, where the images came from, how functions were located
and how a claim turned into a proven fact. Specific recipes live in the topic documents;
this page carries the end-to-end logic and the lessons.

## 1. Starting points and the honest framing

- The subject: the main firmware module **EG1630** from package C2.60 (stock base
  `0x10020000`, sha256 of the decrypted image `57e834fa…`), 32-bit ARM/Thumb, ~2 million
  instructions, 47,052 functions in the decompile.
- Next to the EG module the container also carries: the EX MCU (Cortex-M4 /
  STM32F4-compatible, 512 KiB image, flash base `0x08000000`) and a second ARM926
  engine (image inside EG at `0x119ec030…0x11c32ef0`, linked at `0xc1000000`) — see
  [container-format](../../docs/container-format.md).
- Framing: a byte-exact rebuild of EG from C is impossible. What we build is (1) a
  systematic readable tree of the decompile, (2) a symbol/structure map with evidence
  classes, (3) a patch layer on top of the binary basis. Ghidra-C is reconstruction,
  not Nikon source; names are research annotations.

## 2. What was installed (tooling)

| Tool | Where | Purpose |
|---|---|---|
| **Ghidra 12.2 PUBLIC + Temurin JDK 25** | locally `%USERPROFILE%\z50-ghidra` and `toolchain\reverse` (Windows); `/opt/z50` on the server | decompilation; JDK 25 is a hard requirement of Ghidra 12.2 |
| **Python 3.12 + NumPy** | local | all container tooling (XOR, CRC, directories), the image atlas |
| **Capstone, Unicorn** | `pip` | disassembly and execution of code blocks without the camera (format checks, function matching, diff sweeps) |
| **GNU ARM Embedded gcc** (`arm-none-eabi-`) | `.toolchain` | building curated modules and host tests |
| **gcc (MSYS2 mingw64)** | local | syntax check of the decompile tree |
| **QEMU** (the project's native model, machine `nikon-z50-display`) | see the sibling repository [z50-qemu-emulator](https://github.com/n510z/z50-qemu-emulator/blob/main/README.md) | booting whole builds before touching the camera |
| **Windows WPD/MTP** | the stock Windows driver | PTP channel to the live camera, no custom driver |
| **T-Kernel 2.0 headers + SMP spec TEF021-S002** | four headers — in [symbols/tkernel](../symbols/README.md); the rest — the TRON Forum library of the working environment | syscall names/structures |

The Ghidra install and all headless command lines are dissected in
[ghidra-setup.md](ghidra-setup.md). The potholes that cost days: Ghidra 12.2 needs
JDK 25; `analyzeHeadless` silently uses a 2 GB heap unless `GHIDRA_HEADLESS_MAXMEM` is
set; the project directory must exist before the run; processor IDs are case-sensitive
(`ARM:LE:32:Cortex` works, `cortex` is rejected).

## 3. Where the images came from

1. **Nikon's official site** (downloadcenter.nikonimglib.com): Z50 C2.60, Z6, Z8, Z9,
   Zf, Z50II. The script `download_donors.py` of the sibling repository `z50-firmware-re`
   automates the download and saves the page + JSON with the source URLs. Every image is
   pinned by SHA-256 (`analysis.json` there as well).
2. **The control pair**: from day one the project had a "encrypted Z50 .bin → decrypted
   EG module" pair (produced by the stock updater path). It served as known plaintext for
   XOR-table recovery and as the byte-exact reference ([xor-and-keys](../../docs/xor-and-keys.md)).
3. **None of this enters the repository.** `*.bin/*.bi/*.payload` are gitignored.

## 4. How the container was solved (short)

A stock `.bin` is a 32-byte header (SHA-1 digest) plus a body encrypted by a byte-wise
repeating XOR built from three 256-byte tables T1/T2/T3. The key to recovery is the
**constant space fill**: the body has 32 ASCII spaces at a fixed offset, and the module
padding across four images (Z8 + Z7II + Z6 + Z50) covers all 256 T3 block indices.
Decryption is a one-line formula; afterwards the module directory and both CRC16 levels
validate the result. The full byte-level description is
[container-format](../../docs/container-format.md) and
[xor-and-keys](../../docs/xor-and-keys.md) in the sibling repository.

Lessons:
- CRC proves **integrity**, not a signature: the camera accepts the package if the module
  CRC16s match (hardware-proven by the community on the Z5; on our side — dozens of
  S78–S101 builds installed on the camera).
- The new packaging (Zf/Z50II/Z6III/ZR/Z5II) does not fall to the old tables — the
  "32 spaces" marker moved from body 0x20 to 0x260; that is a separate problem, not
  "the same scheme deeper".

## 5. How functions were located (the main working loop)

### 5.1 Atlas, decompile and index

**The atlas** ([eg_atlas.py](../scripts/eg_atlas.py)) is built before Ghidra, in seconds:
at every halfword of the code region Thumb-2 patterns are decoded — `BL`/`BLX` targets
(this yields the candidate function entries with the prologue type
`push`/`push.w`/`arm-stmdb` and the number of callers), tail `b.w`, pc-relative literal
loads, `adr`/`add rX,pc`, `movw`+`movt` pairs, ASCII strings of 6 characters or more. The
atlas is an index of candidates, not a proof: data inside code produces false hits,
indirect calls are visible only as literal values. It is used to build the seed for
Ghidra (~31k entries), to answer quickly "who calls", "who references a constant", and to
reconcile the decompile with the raw bytes (commands of [eg_query.py](../scripts/eg_query.py)).

**Decompilation.** A full Ghidra run on the EG produces: `c/<addr16>/<addr8>_<name>.c` per
function, `functions.jsonl` (entry, name, size, signature, callers/callees), `refs.jsonl`
(data references), `strings.jsonl`. Then [import_ghidra.py](../scripts/import_ghidra.py)
turns the export into a module tree and builds **INDEX.csv**:
`addr,module,file,name,origin,evidence,size,callers,callees,status,signature,…` (51,615
rows; the published copy is [INDEX.csv](../index/INDEX-FORMAT.md) in this repository).

**The iron rule of this workspace: look addresses up in INDEX.csv, never recursively
grep the `firmware/auto` tree.** Grepping 47k files on a network drive is slow, cache-
hostile, and pointless: the index already has module, size, signature and call links.

### 5.2 The techniques, in the order they were mastered

1. **Strings** (`strings.jsonl` + atlas search): `AHevcDriver`, `H264EV1`,
   `SOFTUNE REALOS/ARM`, `HevcSem0` give the first foothold. Lesson: a string is data,
   not code; never disassemble "string text", and a string name need not match function
   purpose (`H264EV1` is the name of an RTOS event-flag object, not a coder model).
2. **Xref expansion from the string/table** in `refs.jsonl` and the atlas
   (`eg_query.py xref`, `str`): who references the string → the using function → the
   operation table → the dispatcher.
3. **MMIO flow**: `Z50MmioFlow.java` collects all stores to register windows (example:
   stores to 0x24070000 — the H.264 encoder block) together with value sources — this is
   how the "firmware parameters → hardware registers" chains were found
   (see [ZF-STAGE3-REGISTER-TRACE](../../docs/references/ZF-STAGE3-REGISTER-TRACE.md)).
4. **OS svc codes**: `svc #N` wrappers are recognised by the code in the
   `ldr ip,[pc,#..]` literal (`0x80NNAA00` — NN=fn, AA=argc). The scripts
   [tk_svc_map.py](../scripts/tk_svc_map.py) and
   [name_tkernel_svcs.py](../scripts/name_tkernel_svcs.py) build the full map; the result
   is [z50-svc.json](../symbols/tkernel/z50-svc.json). Lesson: the syscall numbering of
   the Z50 kernel is shifted by 6 relative to the official T-Kernel 2.0 (the "−6" rule);
   checking against the official table directly gave 46 wrong names out of 62.
5. **Donor diffing**: decrypted EGs of sibling cameras (Z30/Z6/Z7/Z8/Z9) go through the
   same pipeline; functions are matched on normalized bytes
   ([match.py](../scripts/server/match.py)). Example result: the H.264 parameter-store
   procedure matched instruction-for-instruction between Z50 and Z6 after address
   normalization. For AArch64 donors — `a64_callers.py` (every `B`/`BL` to a given
   address in the donor image, base `0x40160000`) and `disasm_slice.py` (disassembly of
   an arbitrary fragment, modes `a64`/`thumb`/`arm`) from `z50-firmware-re/tools/container/`.
6. **Verification against the original bytes**: every decompile candidate is checked
   against the decrypted module bytes (the decompile has "function glue" and wrongly
   unrolled pieces; mid-function literal pools can render as instructions — the
   +0x2E…+0x37 region in the STAGE3 example).
7. **Gaps between functions** ([gap_entries_scan.py](../scripts/gap_entries_scan.py),
   [gap_entries_filter.py](../scripts/gap_entries_filter.py)): looks for Thumb function
   starts that Ghidra missed — a `push {..lr}` prologue, or an address that is referenced
   (a pointer `addr|1` or a `BL`), right after a terminator (`bx lr`, `pop {..pc}`, `b`,
   `ldr pc`, literal pool). What is found goes into the seed of the next run.
8. **The call graph** ([repair_callgraph.py](../scripts/repair_callgraph.py)): a static
   xref does not see indirect calls, therefore direct `bl`/`blx` (`static`), tail `b.w`
   (`tail`), function addresses taken as data (`fp` — a candidate, not a call), interrupt
   handlers (`irq`) and session facts (`runtime`) are merged into one "who calls whom" map.
9. **Targeted dissection** ([Z50Inspect.java](../scripts/targeted/Z50Inspect.java)): for
   a chosen function — C, disassembly and `calls.tsv` with `CALL`/`CALLIND`/`BRANCHIND`,
   i.e. direct and indirect calls with the target expression.
10. **Typed re-export**: when the tree must not only be read but also checked with a
    compiler, the run is repeated with types and names (`reexport_typed.py`: type seed,
    Decompiler Parameter ID, variadic functions, ARM entries). Lessons: the Thumb/ARM mode
    cannot be changed after disassembly — ARM entries are seeded first; without
    Parameter ID the definition and the call sites of one function disagree on the
    argument count.
11. **Discovering ARM926**: ~1,090 "functions" of the tree were `halt_baddata` or entries
    into the middle of functions, with ~6,900 call sites; the hypothesis that module
    `0x11bx` was linked for another address was tested and refuted; then in QEMU (reads
    through the gdbstub, breakpoints on the "bad" targets — not a single hit) and
    statically (the ARM vector table at `0x119ec030`, the strings
    `Booted ARM926 Firmware[Ver.%02u.%02u.%02u].`, `CArm926IpcuService_SendToTheOther`,
    the loader task `0x102f9874`) it was shown that `0x119ec030…0x11c32ef0` is the
    firmware of a second processor which the main CPU only copies [STATIC]. After the
    blob was extracted the main tree is 37,539 functions, strict check 94.6 %, arity
    mismatches 0, `halt_baddata` 18.
12. **Extending the symbol map**: RTTI names from the decompile; for ARM926 — names from
    string literals of open sources (iperf 2.0.2 and the Wi-Fi Test Suite DUT are built
    into the firmware), from the call graph of those sources and from the IPCU tables.

### 5.3 The halfword byte-order pitfall — mandatory

Image scanners (searching for Thumb instructions, VMRS/MRC patterns) must be run in
**both halfword orders**. The EG contains thousands of plain-ARM functions (kernel
veneers, crt0); a raw scan in Thumb halfword order alone missed, for example, the
ACTLR/CPACR writers. The same-class lesson: jumps into literal pools are not code; check
that an ADR literal really belongs to the function you think it does.

### 5.4 The symbol map and evidence classes

Every address gets a tag [CAM]/[QEMU]/[UNI]/[STATIC]/[HYP] and lands in
`symbols/verified.json` (416 functions, 22 RAM objects, 36 registers, 15 messages,
3 PTP operations); the merged map is `symbols/symbols.json` (3,147 names: verified + RTTI +
svc wrappers + CAM API names). Without a tag, a claim is not considered established.
"Dead" code can look alive in the decompile — before any patch, cross-check against the
disassembly and traces.

## 6. How a claim became a fact (the verification pyramid)

```
static (bytes, decompile, donor diff)
  -> Unicorn: code block on synthetic registers (selftest, memcpy fuzz-diff 62/62)
    -> QEMU: build boots on the native model, reaches the checkpoint (16/16 selftests)
      -> photo_safety_probe: photo path untouched, only the declared bytes changed
        -> camera: one build to the SD card, short session, log over USB
```

No level proves the next one: QEMU success does not prove camera behaviour (or vice
versa); a package CRC does not prove a signature; a string does not prove a function's
purpose. Example discipline: before enabling recording on the camera we read property
`D0A4` (MovRecProhibitCondition) first, and the "pink 4K" of early builds was caught by
the USB event `MovieRecordInterrupted` — not by pulling the battery.

## 7. Live debugging — why it changed everything

Before the USB channel every question cost an SD-card flash. After: `z50_probe.py` /
`z50_debug.py` read live camera RAM/MMIO (address whitelists), `z50_console.py`
(documented in the sibling repository [z50-apps-menu](https://github.com/n510z/z50-apps-menu/blob/main/docs/tools.md))
gives peek/poke/call behind the video gate, and the FEE0–FEE7 debug builds add custom
subcommands to the stock channel table. Resizer, IMP and encoder registers can be
snapshotted while 4K recording is running. Details in
[usb-debugging](../../docs/usb-debugging.md).

## 8. Where everything lives

- [INDEX.csv](../index/INDEX-FORMAT.md) — the decompile index of EG C2.60 (51,615 rows,
  73 modules); `index/functions-exm.jsonl` — the EX MCU export (1,664 functions).
- The decompile tree `firmware/auto/` (47k files) is never copied into the repository —
  `import_ghidra.py` regenerates it in minutes.
- [symbols/](../symbols/README.md) — symbol and module maps (main CPU and ARM926).
- Curated notes on hardware, USB debugging and donors — in `z50-firmware-re/docs/` and
  `z50-firmware-re/docs/references/`; two Ghidra notes — in [docs/references](references/ghidra-server.md)
  of this repository (the server run and tree typing).

## 9. Open gaps (honestly)

- Exact marking of the main ASIC and the CPU core model: the firmware never reads MIDR;
  Cortex-A7 r0p5 ×2 @400 MHz was measured on the live camera (see [z50-cpu-perf](https://github.com/n510z/z50-cpu-perf/blob/main/README.md))
  but is not confirmed statically.
- The new EXPEED 7 packaging (Zf/Z50II/Z6III/ZR) is not decrypted; only structural
  hypotheses exist (XOR differences of directory fields → pairs (4,5)/(5,4)).
- 4:2:2/10-bit H.264 on the Z50: capability is unproven in both directions; the
  DMA/ISP-path trace is not finished.
- Who sets the 400 MHz clock is unknown — bootloader and EG only write pin-mux words;
  page 0x04280000 contains no CLKSEL/PLL-like words.

## Related documents

[ghidra-setup.md](ghidra-setup.md) · [pipeline.md](pipeline.md) ·
[dependencies.md](dependencies.md) · [server-run.md](server-run.md)

Sibling repository `z50-firmware-re`: [container-format](../../docs/container-format.md) ·
[xor-and-keys](../../docs/xor-and-keys.md) ·
[module-pipeline](../../docs/module-pipeline.md) ·
[usb-debugging](../../docs/usb-debugging.md) ·
[tkernel-os](../../docs/tkernel-os.md)

## Provenance

workspace: [`emulator\docs\research\Z50-RECONSTRUCTION-BLUEPRINT-RU.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/research/Z50-RECONSTRUCTION-BLUEPRINT-RU.md) (reconstruction draft, sessions S0–S111), 2026-11
workspace: [`emulator\docs\AGENTS.md`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/docs/AGENTS.md) (build chronology S0–S122), 2026-11
workspace: [`firewere\docs\TYPING-B1-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TYPING-B1-RU.md), [AI-NAVIGATION-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/AI-NAVIGATION-RU.md), TREE-MAP.md, [TKERNEL-Z50-SVC-MAP-RU.md](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL-Z50-SVC-MAP-RU.md), 2026-11-09…2026-11-10
workspace: [`emulator\tools\eg_atlas.py`](https://github.com/n510z/z50-qemu-emulator/blob/main/workspace-2026-12-16/tools/eg_atlas.py), eg_query.py; [`firewere\tools\repair_callgraph.py`](../scripts/repair_callgraph.py), gap_entries_scan.py, 2026-11
repository: original text of this document — docs/methodology.md of the z50-firmware-re repository (moved here and extended), 2026-12-05
