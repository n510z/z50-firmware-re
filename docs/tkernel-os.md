# The OS inside EG: SMP T-Kernel, the "−6" rule, services and boot

[Русская версия](tkernel-os.ru.md)

What the operating system of the Z50 C2.60 EG module consists of, how that was proven,
and how to use it. Primary sources: [`firewere/docs/TKERNEL-Z50-SVC-MAP-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL-Z50-SVC-MAP-RU.md) (the full
svc map), [`TKERNEL2-MANUAL-RU.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/TKERNEL2-MANUAL-RU.md) (the manual), `tools/tk_svc_map.py` (generator, in the
workspace); the tables live in [`symbols/tkernel/` in the sibling repository
z50-ghidra](../z50-ghidra/symbols/tkernel/).

Evidence tags in this document: **[CAM]** — confirmed on the camera, **[STATIC]** —
from image bytes / decompiled C, **[STATIC/QEMU]** — derived from bytes, execution
checked in QEMU, **[HYP]** — hypothesis.

## 1. Which OS: SMP T-Kernel (proven against the specification)

The kernel is **SMP T-Kernel** of the 1.00.01 line (spec TEF021-S002, its text lives in
the workspace `firewere/third_party/tron_forum/`), extended with part of the T-Kernel 2.0
API (`_u` functions). The likely commercial vendor is eSOL eT-Kernel Multi-Core Edition
[HYP].

Key evidence (from the stock image + the camera):

| Observation on Z50 | SMP T-Kernel (TEF021-S002) | T-Kernel 2.0 |
|---|---|---|
| `T_CTSK`: after `resid` (+0x24) two words, name at +0x30 | `domid; assprc; oname[8]` → +0x28/+0x2c/+0x30 ✔ | `dsname[8]` at +0x28 ✘ |
| `tskatr \|= 0x20000`, word +0x2c = 1 or 2 (helper `0x10172c6a`) | `TA_ASSPRC=0x20000`, processor mask ✔ | absent ✘ |
| attribute 0x40 + unique name | `TA_ONAME=0x40` "duplicate → error" ✔ | `TA_DSNAME` (dupes OK) ✘ |
| error `0xffbb0000` on duplicate name (S26, [CAM]) | `E_ONAME = ERCD(-69,0) = 0xffbb0000` ✔ | no −69 code ✘ |
| `_u` functions, `td_*_u` | absent | present |

Useful SMP error codes: `E_DOMAIN −68 (0xffbc0000)`, `E_DACV −70 (0xffba0000)`,
`E_IPC −71..−73`. If they show up in dumps, read them as SMP.

## 2. The "−6" syscall numbering rule (the main pitfall)

Syscall wrappers are ARM functions of the form `ip = 0x80NNAA00` (NN = fn, AA = argc)
followed by `svc #6`. The Z50 numbering does **not** match official T-Kernel 2.0:

```text
fn(Z50) = fn(T-Kernel 2.0) − 6     for fn(Z50) ≥ 0x1b
fn(Z50) = fn(T-Kernel 2.0)          for fn(Z50) ≤ 0x0d
```

Six numbers between 0x0e and 0x1a are cut out — the task-exception block
(`tk_def_tex…tk_ref_tex`); everything above shifted down by 6. Of the 62 `svc #6`
wrappers in the tree, 46 originally carried wrong names (fixed on 2026-11-10 by
`name_tkernel_svcs.py`; the result is
[`symbols/tkernel/z50-svc.json`](../z50-ghidra/symbols/tkernel/z50-svc.json)).

Four independent proofs:
1. **argc [STATIC]**: for 50/50 shifted wrappers the argc byte matches fn+6 and for 20 of
   them disagrees with fn (example: `0x80300500` — five arguments = `tk_wai_flg`, not
   `tk_unl_mtx`).
2. **Link order alphabet [STATIC]**: the wrappers sit in name order (as `libsvc` lays
   them); the −6 rule makes the order perfect across all three groups.
3. **Glue [static]**: `nk_evf_set` calls `tk_set_flg`; `nk_evf_twait_or` passes five
   arguments to `tk_wai_flg`; glue with an inverted mask = `tk_clr_flg`.
4. **Camera [CAM]**: S27 — a task delay through `0x10036094` (`0x80520100` = `tk_dly_tsk`
   under the −6 rule, not `tk_get_mpf`).

Practice: your code/patches call the OS through the wrappers with a plain `blx` (AAPCS).
Address cheat-sheet (wrappers are ARM code):

| need | wrappers |
|---|---|
| tasks | `tk_cre_tsk 0x10035fdc` · `tk_sta_tsk 0x10036444` · `tk_del_tsk 0x10036048` · `tk_dly_tsk 0x10036094` |
| event flags | `tk_cre_flg 0x10035f04` · `tk_set_flg 0x10036338` · `tk_clr_flg 0x10035e98` · `tk_wai_flg 0x10036504` |
| semaphores/mutexes | `tk_cre_sem 0x10035fb8` · `tk_sig_sem 0x10036384` · `tk_wai_sem 0x1003652c` · `tk_cre_mtx 0x10035f94` · `tk_loc_mtx 0x100361e8` · `tk_unl_mtx 0x100364e0` |
| interrupts | `tk_def_int 0x10036000` (40,761 calls per boot) |
| debug (DS) | `td_lst_tsk 0x10035c94` · `td_get_reg 0x10035b28` · `td_hok_svc 0x10035b74` · `td_hok_dsp 0x10035b40` · `td_hok_int 0x10035b5c` (svc #9) |

Cache via the extended SVC: `seg_svc_010a(addr, len, mode, 2)` = `0x10035aac`
(mode 1=FLUSH / 2=INVALIDATE), `seg_svc_010b(mode, 2)` = whole cache `0x10035ad4`.
`tk_ret_int` (svc #7) returns from ASM interrupt handlers. The EG has no `svc #8/#10/#11`:
dispatch and task exceptions live only inside the kernel.

## 3. EG services: the registry and the PTP table

- Service registrar `0x102f8904`, group selector `0x102f8a18`; **group 2 = the PTP
  operation table `0x11387fe0`** [STATIC/QEMU] — the thing the USB channel runs through
  ([`docs/usb-debugging.md`](usb-debugging.md) §1).
- Boot tasks and interrupts — the data-driven table in [`firewere/docs/BOOT-SEQUENCE.md`](https://github.com/n510z/z50-open-gate/blob/main/collection/workspace-archive/firewere-docs/BOOT-SEQUENCE.md)
  (tk_cre_tsk/tk_sta_tsk sites; ~70 tk_def_int INTID registrations; known INTIDs:
  87/92 SDES, 99 RAW bursts, 106 encoder completion, 132/133 block 0x2016).

## 4. EG startup and the CPU environment

Entry `0x10020000` → `0x1002BC88` ([STATIC], details in
[ZF-STAGE8-CPU-ASICS-DRIVER.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.md)):

- SCTLR/MMU/caches via CP15 (`0x1002BCC4…0x1002BD18`); ACTLR: `orr #0x40; bic #0x6000`
  (`0x1002BCE0–E8`) — **stock firmware clears the L1 prefetch** (TRM reset L1PCTL=3;
  under Linux ACTLR=0x6040, prefetch on);
- vectors via VBAR `0x1002BD20–28`; MPIDR → core number; separate stacks with a
  `0x4000` stride; non-primary cores wait in WFE (`0x1002BF90`);
- `CNTFRQ = 48,000,000` (literal at `0x10020170`) — the timer frequency, **not** the CPU
  clock;
- CBAR read at `0x10020324/334`, GIC interfaces +0x1000/+0x2000 (CBAR=0x04300000 on the
  live camera [CAM]);
- the RAM copy of the firmware: the first 7 MB execute from 0xCC400000; 2 GiB RAM at
  0x80000000–0xFFFFFFFF.

## 5. Debug facilities already built into stock

- **35 T-Kernel/DS wrappers** (`svc #9`, `0x10035af8–0x10035e30`): `td_lst_*`, `td_ref_*`,
  `td_get_reg`, `td_hok_svc/dsp/int` — the wrappers exist; the kernel side is tested by
  calling (`E_RSFN`/`E_NOSPT` if missing).
- **T-Monitor** (`svc #4`, `0x10052180–0x100521bc`): `tm_monitor`, `tm_putchar`,
  `tm_putstring`, `tm_exit`. The "putstring → exit" pair is the fatal-error stop
  (`0x10038a14`).
- **console_out** (CONSIO, `0x100521d0`) + the kernel console task
  (`0x1003a80c/910/9a4/a70`): a mailbox `tk_snd_mbf`/`tk_rcv_mbf`, falling back to
  character-by-character `tm_putchar`. Where the output goes on the Z50 is unverified.
- **`_GetKernelCommonArea`** (`0x10052efc`) — the kernel common area.

## 6. How this was found (the method)

1. Scan **all ARM `svc #N` instructions** in the stock image (108 sites, all within the
   kernel area `0x10035a00–0x10053000`) + resolve the code from the `ldr ip,[pc,#..]`
   literal.
2. Cross-check against the official `tkernel_2/include` headers (tkfncd.h etc. — in the
   workspace `firewere/third_party/tkernel_2/`; a copy of the headers + the map is in
   [`symbols/tkernel/`](../z50-ghidra/symbols/tkernel) in z50-ghidra).
3. Discovering the −6 rule via the argc byte, link order and glue; confirming on the
   camera (S26/S27).
4. The generator `tk_svc_map.py` rebuilds the tables from the image reproducibly; the
   kernel-layer rename in the decompile tree is `name_tkernel_svcs.py`, signatures are
   `gen_type_seed.py` (109 signatures; ARM entries added to the seed so Ghidra would not
   lose the wrappers).

## 7. Applications on T-Kernel (short)

An app is a task (`NKAAPP`, priority 0x26, 16 KiB stack) created by the NKA1 loader via
`tk_cre_tsk`/`tk_sta_tsk`; the file is read from SD with the stock file API
(`0x102e37b8`, open mode 0) [CAM]; cache maintenance after copying is mandatory
(`cache_clean_invalidate`). Full app-platform documentation — the sibling repo
**z50-apps-menu**.

## Related documents

[how-it-was-found.md — in z50-ghidra](../z50-ghidra/docs/how-it-was-found.md) ·
[usb-debugging.md](usb-debugging.md) ·
[ZF-STAGE8-CPU-ASICS-DRIVER.md](references/ZF-STAGE8-CPU-ASICS-DRIVER.md)
