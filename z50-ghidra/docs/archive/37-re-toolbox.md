# 37. Reverse-engineering toolbox: techniques, tools, lifehacks — a reference for workers

[Русская версия](37-re-toolbox.ru.md)

> Archival document. Original: [`Z:\proshivka\mv10\docs\37-RE-TOOLBOX-RU.md`](../../../mv10-workspace/docs/37-RE-TOOLBOX-RU.md), 2026-11-22.


Date: 2026-11-22. Compiled from a review of ALL downloaded repositories ([`mv10/sources/`](https://github.com/n510z/z50-open-gate/blob/main/collection/nikon-research-landscape/docs/sources-mirror-index.md)), our own tools, and the web. Format: "technique | path | gist | how to apply it to the Z50 | [NEW] — we have not tried this yet". Two source reports: `tmp/usb43-fix-2026-11-21/round2/re-tools/NOTES-round2-re-tools.md` (parsers/crypto/Ghidra/emulation) and `tmp/usb43-fix-2026-11-21/round2/re-hw/01…06*.md` (sensors/live debugging/channels/porting). The reference is self-sufficient: another worker can work from this file plus the paths in it alone.

## 0. Classification of "novelty"

- **[BASE]** — we already do this (container XOR/CRC/K8, literal-sweep, SAPP, S70L, Unicorn, QEMU model).
- **[PORT]** — the technique exists in our repos, it transfers to the Z50 almost directly.
- **[NEW]** — we have NOT tried this yet; the step-by-step application is given.

## 1. Firmware format parsers

| Technique/tool | Path | Gist / how | Z50 |
|---|---|---|---|
| eGON parser (Allwinner) | `keowu_sjcam/Reversing Scripts/AllWinner EGON - Firmware Parser/` | Header branch+magic+checksum@0x0C+length; checksum = sum of LE-u32 with STAMP; sections are found by magics at fixed offsets and by scan (squashfs 0x100000→0x800000 step 0x1000); a "gaps" report; `update_egon_checksum()` repairs | [BASE-reference] how to shape our container parser (gaps, per-partition metadata) |
| IMAGEWTY packer | `keowu_sjcam/allwinner_imgtwy/` | **The config file saves/restores ALL fields of the header and the file table** — repack does not lose the layout; "virtual" V*.fex files store the CRC of the first word, auto-fix `--update` | [PORT] the "original-as-template + config" technique for reassembling the Nikon container |
| Novatek BCL1 | `keowu_sjcam/novatek_bcl1/` | LZ: the escape byte = the first byte of the stream; varint 7 bits/shift; carving of JPEG (FFD8FFE0…FFD9)/RIFf by header; gaps → `N_firmCode.bin` | [PORT] script-based carving of modules/resources out of the decrypted EG |
| CIM container (Hasselblad) | `Soptik1290_Hasselblad-X1D-50c-Firmware-Toolkit/docs/` | AES-128-CBC, a static key, **IV=MD5(salt‖textual date of the header)**, **a CBC reset every 4096 B and at every ItemHeader**, a two-stage checksum (MD5(enc‖salt)→MD5(hash‖priv)); there is NO asymmetric signature → repack passes all checks | [NEW-pattern] if block ciphers appear in future Nikon firmware — look for a "per-block CBC reset"; lesson: the verifier lives in the firmware, do not brute-force |
| Bare Nikon modules | `11ly322_z5-fw-research/docs/flashing.md` | `EG1650??.BIN`: ?? = the minor version (a comparison by name, not by the Ver. string); the module CRC16 == 0; the root or firmware/; one firmware file on the card | [BASE] proven by wonder-lantern and on the Z50 |

## 2. Firmware cryptanalysis (reference methodologies)

| Method | Path | Step by step | Z50 |
|---|---|---|---|
| **5-stage derivation of the XOR tables** | `wonder-lantern-nikon-fw-key-tool/extract_key.py` | 1) repeating fill sectors, normalization by the first byte → T1^T1[0]; 2) brute force over 256 constants with "directory validity" scoring (ASCII names, chained extents) → T1; 3) constant sectors after subtracting T1 → observations T2[a]^T3[b]; 4) a bipartite graph + majority iteration (gauge T2[0]=0) → T2/T3; 5) repair of T3 by the histogram `argmax(cnt[c]+cnt[c^0xFF])` (printable scoring does NOT work — UTF-16LE deceives); acceptance: directory validation + both CRCs on all images; key.json stores the SHA-256 of the tables | [BASE] this is exactly how our T1/T2/T3 was obtained; reproducible for future generations |
| **K8 solvers** | same place `solve_signature_e7.py`; `LuoStickmin_Nikon-Expeed-4-and-5-firmware-tool/docs/k8-dslr.en.md` | K8=seed⊕k, `k[i]=(b+a*((i+1)*M+i(i+1)/2))&0xFF`; seed candidates in the 24 B BEFORE the SHA-1 IV literal `0123456789abcdef`; brute force over 131072 (a,b,M), the judge SHA1(body‖K8)==header; several revisions must agree. DSLR variant: **T1 itself lies in the decrypted image** (found by offsets), the raw constant in the ROM window; **a C solver with the SHA1 midstate of the body** (once + 65536 finalizations = seconds) | [BASE]+[NEW-tool] the midstate solver and "search for T1 in the body" — for future EX MCU images/generations |
| **KDF proof that the "seed is not in the firmware"** | `11ly322_z5-fw-research/docs/digest.md` | A full offline scan of all 8-byte windows of the image XOR the keystream → none of them yields SHA1 ⇒ the seed is outside the image (in the boot code). Plus: `b=T[fold(state)]`, `a=U[acc(model name)]` ("Z_5"→55) | [BASE] — explains why K8 is looked for in the HWBOOT dump |
| Cross-validation of the tables | `11ly322/keys/`, LuoStickmin `key_all.json` | A single T1/T2/T3 is validated by CRC on 12–15 models/22 versions; the JSON stores the SHA-256 of the tables and sources | [NEW] run our T1/T2/T3 on the Z5/Z6/Z30/Zfc packages — instant verification of the generation |
| Theta cryptanalysis | `trolldbois_theta/*.ipynb` | Notebooks: firmware-xor, key-bit-pattern, kt-attack (XOR of word 0 = the section key) | training material |

## 3. Diffing of versions/models

| Technique | Path | Gist | Z50 |
|---|---|---|---|
| **The cim-diffs pipeline** | `scanfsec_cim-diffs-public/` (cim-diffs.py: autodiff/scan/products/versions) | Version pairs → fetch (cache) → extract → a diff over 7 layers: items / OTA images / the FS tree / **ELF symbols (+funcs/−objs)** / strings / scripts+configs / lens firmware (hex regions); a README report with ADDED/REMOVED/CHANGED/SUSPECT badges + result.json.gz | [NEW] build the same one for `Z_50_*.bin` (C2.10→2.50→2.60): a diff of the eg/ex/vr/li modules by SHA-256 + strings + literal pools → a map of "where the USB/the functionality lives" |
| UTF-16 diff of features | `noahengelking_nikon-d7500-firmware-notes/FINDINGS.md` | Exact phrases from the decrypted bodies of sibling cameras → "the feature is present / not dormant" | [PORT] look for the Z6II/Z30 feature strings in the Z50 |
| compare_versions.py | `Findefor_Z6ModKit/scripts/` | A scripted comparison of versions | [PORT] |

## 4. The Ghidra workflow

| Technique | Path | Gist | Z50 |
|---|---|---|---|
| Our pipeline (the base) | [`firewere/tools/`](../../scripts/) | [`import_ghidra.py`](../../scripts/import_ghidra.py) (a Ghidra export → a tree `<module>/<addr8>_<name>.c` + protos + INDEX.csv), [`gen_type_seed.py`](../../scripts/gen_type_seed.py) (verified.json → type_seed; arm_entries by the E92D… signatures), [`reexport_typed.py`](../../scripts/reexport_typed.py) (analyzeHeadless, the Z50TypeSeed preScript BEFORE the analysis), [`merge_atlas_symbols.py`](../../scripts/merge_atlas_symbols.py) (47k functions, manual labels take priority), [`check_tree.py`](../../scripts/check_tree.py), [`cc_check.py`](../../scripts/cc_check.py) (gcc -fsyntax-only, strict/relaxed), `build_image.py`+`qemu_recon_evidence.py` | [BASE] |
| **Ghidra Version Tracking / FunctionID / BSim** | web (CHDK wiki workflow) | A correlation of functions between versions/models; BSim for nameless functions; SVD-Loader loads the peripherals from CMSIS-SVD | [NEW] VT between EG 2.60 and the decompiled code of the M10V neighbors (GR4/K3III — the same SoC!) will give names to the Nikon functions |
| movw/movt paired xref | `cqkking_ricoh-gr4-4k-mod/tools/rtos_analyzer.py` | A search for `MOVW lo; MOVT hi` in a ±8-word window with the mask 0x0FFF0FFF — more precise than literal-sweep | [NEW] add it to our EG sweep (ARM code; for Thumb2 — the movw/movt T3 forms) |
| Active vs GC-stripped strings | same place `rtos_decompilation_audit.md` | A "src/X.cpp" string can come from --gc-sections: count only the strings with an active xref | [NEW] an audit of the EG 2.60 strings (it is GC-stripped) |
| Signature-based auto-search of tables | `Soptik1290.../cim_emulator_loader.py::auto_find_qrc_offsets` | The base is found by a byte signature (magic+marker), works on any version when the code is shifted | [PORT] a universal technique for the auto-search of tables |

## 5. Emulation (QEMU/Unicorn)

| Technique | Path | Gist | Z50 |
|---|---|---|---|
| **D750-QEMU — a build-from-scratch tutorial** | `LuoStickmin_D750-QEMU/docs/architecture.en.md` + `qemu/nikon-d750-lab.c` | A catch-all MemoryRegionOps of 4 GiB with priority −1000 (a log of pc/addr/size/value; strict=on → a stop at the first unmodeled access, exit code 7); low-RAM 64K (the vectors); **a halt-window of 4 B @0xFF0 as the LR target** (a clean return is distinguishable from a fault); flash 8 MiB; the MPCore base **measured from the firmware's first MMIO**; the boot-mode stub/entry (SP=ram_top−0x100, LR=0xFF0); LCD: the host reads the guest RAM → PPM; `run.py` aggregates the log into **session.json** (address×direction×counter×first PC) | [NEW] add to our nikon-z50-display.c: strict-stop, halt-window, a session.json aggregator |
| **z8-lab — a mature model** | `WonderLantern_z8-qemu/qemu/nikon-z8-lab.c` (24k lines) + docs | Precondition properties ("X requires Y" error_report); NOR as a rom_device with command timers; **a separate accounting of the requested/active framebuffer banks** (the active bank after a valid fetch); capture: synthetic RGGB → Bayer/NV16 → JPEG; "retained requests do not establish DMA completion" — honest boundaries of the model | [NEW] a growth benchmark for our model (frame banks, honest boundaries) |
| **The 21-stage boot map** | `xtd1145_z6ii-fw-lab/Z62_QEMU_整合方案.md` | reset → early config → system config (58 stores) → completion/ack → platform init (360 stores/48 polls) → boot memory → GIC → counter → SMP → UART → pin-group → snapshot gate → kernel handoff svc#6 → idle → **timer tick** → dual-engine → GPU window | [NEW] a route for our QEMU Z50 up to the GUI |
| **The timer tick — the key to bringing it to life** | same place | The RTOS hangs in idle until the timer is built: the device (+0 chan-start, +4 period, +8 event mask, +0x10 status; tick-us 1000) → IRQ → the scheduler. The address is found with a GDB access watchpoint on the write of the mask 0x300 | [NEW-critical] if our EG run hangs in idle |
| Sparse register + completion/ack | same place | A sparse register container: the holes = unassigned; a write = publishing the completion bit0; a write-1-to-clear ack — more honest than a regfile for polling peripherals | [NEW] |
| Breakpoints on all cores | `xtd1145_z6ii-fw-lab/qemu-patches/` | A gdbstub patch: gdb_bp_all_cpus() via CPU_FOREACH — otherwise the "0 hits" on SMP is a lie | [PORT] |
| Pixel acceptance criteria | xtd1145 §8 | guest≥2.4s / rendered≥200 / non-black>30 / 10 runs PASS / the screenshot shas are unique | [PORT] |
| Synthetic input | `WonderLantern_wonder-lantern-z30/docs/ui-qemu.md` | Synthetic touch/key + a fixture SD; text slots of 300×51 B are read from QEMU | [PORT] |
| ARMv7 chroot | `Soptik1290.../arm_emulator/` | rootfs.tar.bz2 → chroot; qemu-armhf runs the vendor binaries; patch_libm.py fixes GLIBC for Mesa; mock_hardware_dbus.py substitutes D-Bus | [NEW] chroot+qemu-arm for the li/NISI stack of the Z50 (a reverse of the userland without hardware) |
| Unicorn harnesses | `noahengelking.../tools/m0_unicorn.py` | A mapping of the modules onto hypothetical bases, SP/LR markers (0xDEADBEEF), a trace of up to 4000 instructions; "every base is a hypothesis until the code has been executed" | [BASE] |
| EX peripherals via Unicorn | `Findefor_Z6ModKit/scripts/analyze_ex_peripherals.py` | A run of the ORIGINAL EX config code with recording stubs of I2C/GPIO; a SHA-256 pin; the RAM state before/after | [PORT] strengthen our exemu2 by "running the real code" |
| A mini-assembler with verification | `PIPA12344_NikonFirmwarePatch-04.18/z8prores/a64.py` | A manual encoder; **every word is disassembled back with Capstone** — an error is visible at once; labels/relative fixes | [NEW] the same Thumb-2 assembler for the SAPP insertions (instead of raw bytes) |
| The FR30 precedent | `Pinksert_D300-emulator-analysis/emu/` | A Python emulator of a non-ARM core (the CPU description from binutils fr30.cpu) + T-Kernel services + selftests | reference |
| Qiling | web (qilingframework) | An emulation of Linux binaries with a syscall layer; ql.hook_syscall — a run of the camera daemons without hardware | [NEW] for the userland of the M10V server/QT-host |

## 6. Live debugging through patches (the sample — wonder-lantern)

| Technique | Path | Gist | Z50 |
|---|---|---|---|
| The SD module host (ZMOD/Fenestra) | `wonder-lantern-z30/docs/modules.md`, Fenestra `.wlm` | A host with a fixed ABI; a module = Thumb PIC ≤16 KiB, a 64-B header (platform+ABI+entry+CRC32), loaded from SD; Fenestra v2/v3: a 128-B header, SHA-256, R/W/X segments (W+X is forbidden), relocations, a capability bit | [PORT] a pattern for the Z50 EG 2.60 (the area before the CRC — append) |
| **af_log — a logger of RAM windows** | `wonder-lantern-z30/modules/af_log/af_log.c` | WINDOWS[][2]={address,length}; a hook on the periodic stock task (tick 50 ms); it writes a record only upon a change; a 4 MB ring buffer via the stock POOL_ALLOC; save(): DMB → the stock cache-clean RANGE_SERVICE → FS_WRITE to the card; a self-documenting header; the iterations LOG1..LOG12 — the windows are added around the already found structures | [NEW-main template] replace "reading the registers only" with reading the live EG structures (LCD/buttons/USB) |
| Dormant hook cell | `wonder-lantern features/imu_hook.py` | 8 bytes of a stock site (bl+cmp+bne) → a trampoline; the stub: the stock call → `ldr CELL; cbz → stock; blx r3`; CELL = a free page-0 menu record (5 cells); at 0 — the stock behavior | [NEW] we look for the free RAM records of EG 2.60 |
| Hook the data flow, not the dispatch tables | wonder-lantern 3d-tracking v1 vs v2 | A hook on the dispatch table did not work; a hook on the function writing the result (always 10-20 Hz) — worked | [NEW-rule] |
| An injection of a result into a stock structure | cqkking stage3 | Fill m_DetectedFaceResult + face_count=1 → the stock UpdateFaceDetectionResult draws the frame itself | [PORT] for the LCD/AF |
| "Buffer doors" | `xtd1145/AF_FINDINGS` §7 | A buffer = 2 access points (memset+getter); the lifetime is 1 frame → an injection every frame | [PORT] |
| A rebuild with the expected bytes | wonder-lantern `docs/build.md` | Every patch = {offset, expected, replacement} with a check of the original; the XOR mask is recovered from the zero paddings (equations!); a JSON report; the camera_verified:false field | [PORT] into our SAPP pipeline |
| Triple verification | wonder-lantern `docs/verification.md` | Unicorn on the assembled image → QEMU → hardware; a registry of the retracted conclusions | [BASE-discipline] |
| **kprobe modules + kheaders** | `scanfsec_hasselblad-x-unleashed/hasselblad_monitor/kernel_runtime/` | The kheaders.ko are extracted offline (without loading them on the camera); CONFIG_MODVERSIONS off → the vermagic matches; sizeof(struct module)/arm64 module.lds are cross-checked; the kprobe pre_handler reads the regs and substitutes upon a signature match; iso_recover zeroes the −EXDEV status; the supervisor loads the guards BEFORE the USB setup; "Armed=false" by default | [NEW-USB-relevant] when there is a shell on the Z50-Linux: a kprobe guard on the dwc3 function instead of a reflash |
| The cmd65 root shell (factory daemon) | `derrickyau9_Hasselblad-X2DII-ADB-Enable/x2dii_protocol.py` | A frame of 257 B: cmd/func/cookie(0x4842)/CRC16-XMODEM(body)/data+0x14; cmd=65 → a root shell at testd (the limit is 232 B); a read-only discipline until the first write | [NEW-pattern] look for a factory/test daemon of the Z50 on the TCP/USB channel |
| The PTP vendor "service wrap" = loading code into the stock firmware | `abaeyens_qemu-expeed/scripts/usb/load_doom.py` | Z6II 1.70 ON STOCK: PTP 0x94FE SEND/0x94FF RECV (the subopcodes 0xF001/0xF036/0xF037) write a binary to 0xD0000000; a GIC SGI hook: the ISR table 0xC2B47260+4n, a launch by writing 0x02000000‖n into GICD_SGIR | [NEW-critical] check EG 2.60 for 0x94FE/FF and the F0xx subopcodes; a snapshot of the runtime PTP table from a QEMU RAM dump (175×28 B, handler==0 = a stub) |
| PTP diff reverse engineering | `haotiandi1011-lgtm_1dlut-z30-filters/真机发现-载荷结构.md` | A read-only script → controlled-change-then-diff (we change a menu parameter → diff the payload) → a byte map; WinUSB via Zadig | [NEW] a property/LUT map of the Z50 without flashing |
| The FX3 analogy | Hasselblad X1D-50c | USB 3.0 is not on the SoC: an external Cypress EZ-USB FX3 with its own RAM, the firmware `fx3_wedge-*.bin` in the container | [NEW-architectural fallback] if the RAM DWC3 does not come alive |
| The interface ledger | `s3lemming_z9-firmware-patch/docs/z8-porting.zh-CN.md` | A table of contracts: the version, the module SHA, the address space, the window hash, callers, parameters, the owner, the evidence; anchors of someone else's firmware — for search only | [NEW-discipline] for the EX MCU/resource system |
| gdb-RSP function calls | xtd1145 PTP doc | The G packet carries BYTES in the target endianness (`v.to_bytes(4,'little')`, not a hex string!) | [NEW-pitfall] |

## 7. Camera debug channels

| Technique | Source | Gist | Z50 |
|---|---|---|---|
| **The SHELLCMD section = a ready-made symbol table** | cqkking GR4 `tools/rtos_analyzer.py` | The `10_SHELLCMD.bin` section — ASCII "name,0xADDR" line by line (651 commands in GR4, 958 in the K-3 III): DSP_load, CamCtl*, wlan_rf_test, CAF_Debug… | [NEW-critical] a scan of EG 2.60 for an analog (the pairs {pointer, ASCII name}) — it will give the names+addresses of the functions |
| cmd_dc.txt / cmd_cc.txt | Djoulzy K1II README | The K-1 II exports 425 DEV commands as text to A:\ | [NEW] look for it in the Z50 service menu |
| DEV/CS modes via a file+buttons | `ottokiksmaler_nx500_nx1_modding` | nx_dev.adj on the SD + a combination → SYSTEM PARAMETER; .adj scripts (shipment_country.adj) | [NEW] scout: the "*.adj" strings in the EG |
| PTP/WPD vendor unlock + KEY files | `NikonUnlock/` | The opcodes 0x94FD/0x94FE/0x94FF (service enter/exit/read), MAGIC 0x548B3FBA; 32-B KEY files on the card (HDMIRAW.KEY, SRF_FUNC.KEY) as a "license" | [NEW] extend S70L: a service entry via the vendor opcodes |
| gdbserver + poker + prefman | ottokiksmaler (Running-gmd.md, Poker.md, Prefman_tool.md) | gdbserver --multi from the SD; poker = /proc/pid/mem r/w with an expected-guard; prefman = the stock dumper of the settings banks (sys/cap/iq/vfpn/cs/dpc) | [PORT] for our Linux on the Z50 |
| netconsole/kprobes/kheaders/ttyGS0/earlycon | kernel.org/kernelnewbies | The standard debugging of Linux ports | [BASE→Z50-Linux] |
| T-Monitor as a model | tron-forum BSP (monitor/cmdsvc) | A command monitor with memory dumps — a model for our debugger | [PORT] |
| DualOS IPC reverse engineering | `ea_bosch_headunit_root/docs/rtos_interaction.md` | A T-Kernel RTOS+Linux: a process inventory, LibOSAL, message queues (app/service IDs, opcodes), nor0/processes/*.out (XOZL) | [PORT] the topology is ours (M10V) |

## 8. Sensor / ISP / pipeline reverse engineering

| Technique | Source | Gist | Z50 |
|---|---|---|---|
| Splitting the architecture by the vector table | `wonder-lantern-z30/docs/sensor-readout-locating.md` | The first 16 B of a module: `0x2000xxxx` SP + `0x08xxxxxx` reset = Cortex-M (the EX MCU!); a count of the 0x4000xxxx literals = STM32 peripherals; RTOS names (McuCmMtx, BatCmCyc) | [PORT] a classification of the EG/EX modules |
| A mode table → selector → consumers | same place | 1) a table of entries (w,h,timebase,fps,GOP,bitrate) → 2) the selector switch → 3) **a full scan of the BL instructions** (not the literal pool!) = the call graph of the consumers | [PORT] for the video/LCD modes of EG 2.60 |
| The pixel rate as the hardware ceiling | same place + cqkking 4k | Unicorn on the encoder constructor with synthetic data; a comparison of the peak rates of the stock modes with the limit of the standard: a multiple → "impossible in hardware" | [PORT] a discipline for the LCD/sensor |
| CIS modes via a jump table | cqkking `FEAT_4K_VIDEO.md` | SelectSensorDriveMode → a SensorMode→CISMode table; hijacking 4 bytes of a cell = changing the readout window | [PORT] |
| "One subsystem at a time" | cqkking 4k §1 | Do not change two blocks at once — after a WDT crash the cause cannot be told apart | [BASE-discipline] |
| ISP reconstruction from the frame artifacts | `sedirk_nikon-z-astro-firmware/docs/` | An artifact → a mechanism: the coefficients of the 2D shading polynomial, the Q12 multipliers (zero them → 1.0x); a diagnosis from the FFT comb of the RAW histogram | [PORT] for the color experiments |
| The property system as the menu API | sedirk docs/03 | PID → a RAM object; lock bits; a new option = a binding to a stock property + a check of the table slots | [PORT] for the Z50 features |
| A bit-exact reconstruction of a format | A2Sumie WaveletRawDec | The format is derived from the corpus of files and is validated bit-wise against the camera decoder (0 diff on 132 frames) | reference |
| **ptrace capture of the init chains** | OpenIPC ipctool `docs/sensor-driver-extraction.md` | `trace` = a ptrace interception of open/read/write/ioctl; it decodes /dev/i2c-*, SPI, GPIO into `sensor_write_register(addr,val)`; the phases are segmented by the stream-on signatures; `trace_to_driver.py` → a C skeleton of the driver; the AE mathematics is not recovered from the trace — a polling of the live registers is needed | [NEW-strong] when our Linux is up: capture the init chains of the buttons/touch/audio/sensor → ready-made drivers |
| MIPI/I2C sniffing | web | A logic analyzer on the connector; MIPI CSI-2 embedded data | hardware, when dissecting the board |

## 9. Driver porting / carrying over between cameras

| Technique | Source | Gist | Z50 |
|---|---|---|---|
| Cross-SoC feasibility tiers | cqkking `FEAT_K3_AF_PORT.md` | Tier1 = the same SoC + the driver lives in the target firmware (portable); Tier2 = it is better on the target; Tier3 = hardware-specific | [PORT] GR4/K3III ↔ Z50 are all on M10V |
| The EG↔EX command id chain | wonder-lantern sensor doc §4 | The EG-side service → the call sites → the command id ↔ the EX-side table next to the McuCm* objects | [PORT] for the EX MCU protocol |
| The peripheral literals as a map | wonder-lantern + Bosch | The statistics of the literals by ranges = which peripherals the module actually touches | [BASE+] |
| The DTB as a memory map | cqkking 4k §2.4 | The Device Tree in the Linux section of the firmware: shared_commem, fb nodes, ipcu channels — exact addresses without a disassembly | [NEW] look for a DTB in the EG/Z50 sections (fdt magic) |
| Mainline as a source of semantics | `linux-mainline-milbeaut/` | The drivers encode the bit values; platsmp — the boot protocol of core 1 | [BASE] |

## 10. THE REGISTER ROSETTA STONE: m10v_ca7_rtos MILB_API [NEW-critical]

`sources/m10v_ca7_rtos/target/cpu_tkernel/basefw/MILB_API/MILB_Header/` — **the complete register header of the M10V** (the RTOS T-Kernel 2.0 for the CA7!). This is the dictionary for reading all the Z50 blocks:

### 10.1 EXSTOP @ 0x1B110000 (`include/Exs/_jmlexs.h`)
- **RAM_PD = +0x40**: the bits `RAMPD_SD2=b0, SD3=b1, SD4=b2, NF=b3, RELC=b4, NETSEC=b5, **USB2=b6, USB3=b7**, PCIE0=b8, PCIE1=b9, EMMC=b10`; **1 = power-down, 0 = enable**. The implementation in `dd_exs.c`: `Dd_Exs_Set_RAM_PD_Ctrl_USB2/USB3` (a spinlock).
- **The USB2 sub-block from +0x200**: CKCTL 0x200 (HDC_HCLKEN b0, HO_HCLKEN b8), RCTL 0x204, **ANPD 0x208** (the analog power of the PHY), HFSEL 0x20C, FSEL 0x210, EHCI_SB/STRAP 0x214/218, OHCI_IF 0x21C, IDVBUSCTL 0x230, HDMAC1/2 0x238/23C, DMAFSM 0x240/244. **The USB3 sub-block from +0x280**.
- SOFTRESET 0x000C (NF/NETSEC/EMMC/RELC), **SOFTRESET2 0x0010 = DEBRSTX** (SD3 b1, SD4 b2, PCIE0/1 b3/b4, **USB2VBUS b5, USB2ID b6, USB3VBUS b7, USB3ID b8**), INTMSK 0x14, **SIGMON 0x18**, DEBEN 0x1C.
- **The Z50 mapping**: the page 0x04281000 = the Z50 EXSTOP analog (the layout is shifted, the semantics are the same). **0x04281000/04/08/0C/10/14 (our not-executed EG writes from the clock init 0x10053074) = the SOFTRESET/SOFTRESET2/INTMSK family!** ⚠️ **0x04281200-0x042812FF (the USB2 CKCTL/ANPD) and 0x04281280+ (the USB3 sub-block) were NEVER checked under SAPP** — a first-class candidate for the "switch" of the USB RAM: enabling = the CKCTL clocks → the RAM_PD bit → ANPD → udelay → the DEBRSTX release of VBUS/ID.

### 10.2 CHIPTOP @ 0x1D020000 (`include/Top/_chiptop.h`, 2046 lines)
- CLKSEL1..12 (0x1000-102C, the dividers: emmc/mclk400/mclk200/aclk400/aclk300/aclk/aclkexs/hclk/hclkbmh/pclk/uhs1/uhs2/rclk), PLLCNT1..9 (0x1030-1050), **CLKSTOP1..14 (0x1054-1088)**: CLKSTOP2 @0x1058: RCK b0-1, UHS1CK0/1/2 b2-7, UHS2CK b8-9, NFCK b10-11, EMMCCK b12-13, NETSECCK b14-15, **EXSAX b18-19**; CLKSTOP3: IIPCK/LCDCK/**HIFCK (the USB HIF!)**/MIFCK/DISP*/JPG*/PDM*; CLKSTOP14: STATAX/AH/AP, PERIAH/AP, **EXSAH/EXSAP**, BMH0/1, RDMA*. CRSWR 0x108C (SRREQ), CRRRS/CRRSM 0x1090/94 (the statuses of the CPU0-3 resets). **PERSEL1..4 0x0000-000C (pinmux) + PDR/DDR/EPCR/PUDER (pull)** — the Z50 analog = the 0x04280000 block (our 0x04280030/34/38/3C/40/44)! The Z50 CLKSTOP = 0x04280078+.
-Driver headers for everything: udc.h, i2c.h, uart.h, wdog.h, pwm.h, audio (buzzer/pdm), **disp (osd_*, mipi.h — these are the missing "jdsdisp" headers for the LCD task!)**, **the ISP jds* macros (jdspro/r2y/shdr/ltm/iip/jp7/disp3a/cnr)**, pmu.h, ipcu.h.

### 10.3 m10v_mono/linux-bsp (the DTS m8m)
usb2otg @0x2B020000 + 0x2B040000 (`socionext,f_usb20hdc_drc_lap`), the EXS base in the DTS **0x2B110000** (the RTOS header gives a virtual 0x1B110000 — confirm the physical base on the Z50 with S70L), the USB-related hdmac @0x2B050000, the genpd "socionext,m8m-pd" of 9 domains. ⚠️ A USB bit discrepancy: the Linux m8m code b5 vs the M10V header b6/b7 — **cross-check on a live Z50 with S70L before/after USB is enabled on stock**.

### 10.4 tron-forum BSP
There are NO Milbeaut specifics (RX65N/STM32H7 references); the value — T-Monitor as a model of a debug monitor.

## 11. TOP-20 "we have NOT tried this yet" (merged, by priority)

1. **The USB2/USB3 sub-blocks of the Z50 EXSTOP analog**: an S70L dump of 0x04281200-0x042812FF and 0x04281280+ (CKCTL/RCTL/ANPD/HFSEL/FSEL/IDVBUSCTL) on stock vs SAPP; then an SAPP write of the sequence "CKCTL → RAM_PD=0 → udelay(1) → DEBRSTX(VBUS/ID)" following the semantics of the M10V header (§10.1).
2. **The SHELLCMD table in EG 2.60**: a scan for the pairs {pointer, ASCII name} (an analog of the GR4 10_SHELLCMD.bin) — ready-made function names.
3. **The PTP service wrap in EG 2.60**: the opcodes 0x94FE/0x94FF + the F0xx subopcodes; a snapshot of the runtime PTP table (a QEMU RAM dump, entries of ×28 B).
4. **af_log on EG 2.60**: a hook on the periodic task + a ring buffer + a dump of the live RAM windows (the LCD/button/USB structures) to the card.
5. **A kprobe guard on dwc3** (when there is a shell) — USB debugging without a reflash.
6. **A diff pipeline of the Z50 versions** (cim-diffs style): C2.10/2.50/2.60 — a diff of the modules/strings/functions.
7. **Dormant hook cells + trampolines** in EG 2.60 (look for 5+ free cells following the wonder-lantern pattern).
8. **An arm_emulator chroot** of the Z50 li/NISI stack (qemu-arm + a mock D-Bus).
9. **A card-module SDK of the Z50** (the wonder-lantern-z5 sample): patching MAIN once — the functionality as a Z50APP.BIN card file.
10. **A Thumb-2 mini-assembler with Capstone verification** for the SAPP insertions.
11. **Strict-stop + halt-window + session.json** in nikon-z50-display.c (the D750 techniques).
12. **The timer tick following the 21-stage map** (xtd1145) if the EG emulation hangs in idle.
13. **ptrace capture of the init chains** (ipctool style) on our Linux → drivers of the buttons/touch/audio.
14. **Ghidra Version Tracking** EG 2.60 ↔ the decompiled code of the M10V neighbors (BSim/FunctionID).
15. **movw/movt xref + a GC audit of the strings** in the EG sweep.
16. **A PTP diff reverse engineering of the property/LUT channel of the Z50** (the haotiandi method).
17. **A cross-validation of T1/T2/T3** on the sibling firmware (Z5/Z6/Z30/Zfc).
18. **A DTB scan in the firmware** (fdt magic) — a memory map without a disassembly.
19. **gdb-RSP function calls** with a byte-wise passing of the arguments (the endianness pitfall).
20. **The `--selftest` discipline + expect profiles** in our patcher (the WonderLantern/LuoStickmin samples).

## 12. Our tools (a catalog for the workers)

| Tool | Path | Purpose / input→output | Limitations |
|---|---|---|---|
| build_sapp_linux.py | [`линукс/sapp/`](https://github.com/n510z/z50-open-gate/tree/main/collection/workspace-archive/linux-r1-r102/sapp) | SAPP.BIN <512 B (card→LNXSTG by 128-B requests), BOOTLOG PIO, the deinit order resume-r8..r12 | a payload limit |
| run_kernel_unicorn.py | same place | A real zImage+DTB+initramfs in Unicorn (the state after the SAPP linux-r2); the z50led=/z50log= markers | no interrupts — a stop at the first wait |
| klog_v2.py / z50_service.py / read_z50_card.py | same place | A decoder of KERNLOG.BIN v2; the boot-mark service (MAILBOX 0xA0001000); reading the card logs (stdlib only) | — |
| sapp1-layout.json | same place | The map: 0xA0000000-0xDFFFFFFF respond; zImage 0xa2000000, dtb 0xa8000000, initramfs 0xa8100000; the LCD plans @0xdfc00000 | — |
| exemu2/ex_feed.py | [`mv10/tmp/exemu2/`](../../../tools/research-scripts/exemu2/) | A co-simulator of the EX MCU (STM32F4): feeding frames into USART2 RX 0x40004400 (IRQ 38), CDSC_FLAG 0x2000F8C6, cmd landing zones | the watchpoints are manual; no timers |
| egdis/flow/boot_scan/ptrscan/xref.py | `mv10/tmp/` | A Capstone disassembly of the EG (VA=file+0x10020000); a recursive-descent flood ARM+Thumb; the HWBOOT scans; a search for the pointers to strings | the paths are hardcoded — copy and edit |
| firewere/tools | [`firewere/tools/`](../../scripts/) | The Ghidra pipeline: import_ghidra, gen_type_seed, reexport_typed, merge_atlas_symbols, check_tree, cc_check, build_image, qemu_recon_evidence | analyzeHeadless — not on the network drive |
| mv10/tools | [`mv10/tools/`](../../../mv10-workspace/tools/) | compare_irq_mb86s7x, dump_ranges, dump_sysconf, find_bl_xrefs, find_secondary_core_start, tron_media_inventory | for T-Kernel/M10V |
| nikon-z50-display.c + prepare_z50.py | [`emulator/emulator/`](https://github.com/n510z/z50-qemu-emulator/tree/main/workspace-2026-12-16/emulator) | The QEMU model (4945 lines): cortex-a15×2, catch-all z50_unknown_ops, SDHCI+SD, the Z50_BOOTLOADER mode from the HWBOOT dump, GPIO service-boot bit9 | no strict-stop/halt-window/session.json (see §5) |

## 13. Gaps

- The physical base of EXSTOP/CHIPTOP on the Z50 is not confirmed by S70L (the header gives the semantics; the layout is shifted); the USB bit discrepancy (b5 vs b6/b7) is not resolved.
- A SHELLCMD/service shell at Nikon — only an analogy (GR4/K3II/Sigma); a scan of EG 2.60 is needed.
- The service-wrap (0x94FE/FF) in EG 2.60 is not checked (confirmed on the Z6II 1.70; the set of the F0xx options changes between versions).
- The WonderLantern_z30-qemu/Fenestra host code is not analyzed in detail; Konamill-bot_x2d-cim-notes/PacoZhou1_Open-Hasselblad/duart38_Hazel-firmware — known by name only (text notes).
- The "34 stub islands" from AF_FINDINGS — the exact place is not found (a close match: 21 CLICOMM stubs of AO-RPC + 13 handlers out of the 175 PTP entries).
- A root on a stock Z50 without a reflash is not found in the public repos — only the SAPP/S70L direction and PTP-Unlock (NVRAM).

## 14. External sources (web)

OpenIPC ipctool (sensor-driver-extraction) — github.com/OpenIPC/ipctool; CHDK Ghidra Version Tracking — chdk.fandom.com;
Ghidra headless ARM issue #2293; kernel.org kprobes/kprobe_events; kernelnewbies KernelDebug;
Qiling — github.com/qilingframework/qiling; frida-gadget (pypi); RICOH OSS — ricoh-imaging.co.jp/english/products/oss;
binwalk/bingrep; CMSIS-SVD + cmsis-svd-data (SVD headers; for the EX MCU take STM32F4xx.svd); Sigma fpSup — github.com/ijigen/fpSup;
U-Boot USB gadget Kconfig; Bootlin debugging guides; ARM NIC-400 TRM DDI0475 (GPV/FN_MOD).
