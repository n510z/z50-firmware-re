#!/usr/bin/env python3
"""name_tkernel_svcs.py — имена обёрток системных вызовов ядра Z50 (SMP T-Kernel 1.00.01).

[2026-11-10] Переписан. Старая версия сверяла коды `svc #6` с официальной таблицей
T-Kernel 2.0 (tkfncd.h) напрямую и дала 46 из 62 НЕВЕРНЫХ имён: нумерация ядра Z50
сдвинута (правило −6, docs/TKERNEL-Z50-SVC-MAP-RU.md). Теперь:

  svc #6, код 0x8NNNAA00   fn <= 0x0d        -> официальное имя tkfncd.h (совпадает)
                           fn >= 0x1b        -> официальное имя для fn + 6 (правило −6)
                           зона 0x0e..0x1a   -> только 0x100362c0, см. OVERRIDES
  svc #6, код >= 0         расширенный SVC подсистемы (младший байт = ssid), EXT
  svc #9                   T-Kernel/DS, нумерация официальная (tdfncd.h)
  svc #4                   T-Monitor, номер функции в ip (TM)
  + клей Nikon над флагами событий (Thumb, 0x10173136..0x10173284), GLUE
  + Thumb-переходники `bx pc; nop` перед ARM-обёртками (вызов из Thumb через b.w),
    имя thunk_<адрес>_<обёртка>; их входы — build/thumb_svc_entries.txt (для Гидры)

Обёртки — ARM-код; их входы дописываются в build/arm_entries.txt (иначе Гидра
разбирает их как Thumb или не создаёт вовсе: tk_set_flg 0x10036338, td_hok_int…).

Пишет:
  symbols/tkernel/z50-svc.json  — карта {addr, name, mode, svc, code, evidence, note}
  symbols/verified.json         — functions[addr] = [name, evidence, note]
  symbols/symbols.json          — те же записи (origin verified)
  build/arm_entries.txt         — + ARM-входы обёрток
Старые имена тех же адресов заменяются; более сильная оценка (K/Q/U) сохраняется,
если имя не изменилось.

Запуск: python scripts/name_tkernel_svcs.py [--dry-run]
"""
import json
import re
import struct
import sys
from pathlib import Path
try:
    from paths import EMU  # scripts/paths.py: env Z50_EMU_ROOT / ../emulator
except ImportError:
    from scripts.paths import EMU

ROOT = Path(__file__).resolve().parent.parent
STOCK = EMU / "firmware" / "extracted" / "z50-eg-stock.bin"
TK_INC = ROOT / "third_party" / "tkernel_2" / "include"
BASE = 0x10020000
KERNEL = (0x10035a00, 0x10053400)   # область ядра в EG (svc вне её — не обёртки)

# Доказанные исключения из правила −6 [S, разбор вызывающих 2026-11-10]
OVERRIDES = {
    # зона 0x0e..0x1a: вызывающие 0x101b9032/42/74 и 0x101d967a отдают буфер 0x30..0x34 Б
    # (стек `sub sp,#0x34`; 0xc1d44890 + имя на +0x30) — это T_RTSK, не T_RTEX (8 Б):
    # гипотеза A (вырезан блок исключений задач 0x18..0x1d)
    0x100362c0: ("tk_ref_tsk", "S", "fn 0x17: T_RTSK-буфер 0x30..0x34 у всех 4 вызовов (гипотеза A)"),
    # fn 0x7d: все 10 вызовов (0x10053204..0x1005333a) — (adr "TMaxTskId".."TMaxMplId", sp, 3),
    # затем td_lst_* и `max - n` — чтение SYSCONF; ни sta_alm_u, ни get_mpf_u
    0x10036108: ("tk_get_cfn", "S", "fn 0x7d: (имя SYSCONF \"TMax*Id\", INT *val, max 3) у всех 10 вызовов"),
}
EXT = {
    0x00210301: ("console_out", "S", "CONSIO_SVC(1) fn 0x21 argc 3 = офиц. CONSIO_CONSOLE_OUT_FN"),
    0x10000109: ("_GetKernelCommonArea", "S", "SYSTEM_SVC(9) fn 0x1000 argc 1 = офиц."),
    0x010a0411: ("seg_svc_010a", "S", "SEG_SVC(17) fn 0x010a argc 4: кэш по диапазону (addr, len, mode 1=записать/2=сбросить, 2); "
                                      "3 вызова в 0x1052 (0x1052840e/843e/84f8); офиц. 0x010a = FlushMemCache argc 3"),
    0x010b0211: ("seg_svc_010b", "S", "SEG_SVC(17) fn 0x010b argc 2: весь кэш (mode 3, 2) из lib/cache 0x101db008/044 через "
                                      "переходник 0x10035ad0, если диапазон > 0x45000; офиц. 0x010b = SetCacheMode argc 3"),
}
TM = {0: "tm_monitor", 1: "tm_getchar", 2: "tm_putchar", 3: "tm_getline", 4: "tm_putstring",
      5: "tm_command", 6: "tm_readdisk", 7: "tm_writedisk", 8: "tm_infodisk", 9: "tm_exit",
      255: "tm_extsvc"}
# Клей Nikon: объект флага {ID id; char name[8]}, функции берут указатель на объект.
# wfmode: TWF_ANDW 0x00, TWF_ORW 0x01, TWF_BITCLR 0x20; без таймаута — TMO_FEVR [S, дизасм]
GLUE = {
    0x10173136: ("nk_evf_create", "(obj, iflgptn, fifo, name): T_CFLG{0, TA_WMUL|(fifo==1?TFIFO:TPRI)|TA_ONAME?, iflgptn, -, name@+0x10} -> tk_cre_flg, obj->id"),
    0x10173180: ("nk_evf_set", "(obj, ptn) -> tk_set_flg(obj->id, ptn); камерный хук S27 [U]"),
    0x10173186: ("nk_evf_clr", "(obj, ptn) -> tk_clr_flg(obj->id, ~ptn): сбросить биты ptn"),
    0x1017318e: ("nk_evf_wait_or", "(obj, ptn, p_flgptn) TWF_ORW, TMO_FEVR; return 1"),
    0x101731ac: ("nk_evf_wait_or_clr", "(obj, ptn, p_flgptn) TWF_ORW|TWF_BITCLR, TMO_FEVR; return 1"),
    0x101731ca: ("nk_evf_twait_or", "(obj, ptn, p_flgptn, tmout) TWF_ORW; return ercd==E_OK"),
    0x101731ea: ("nk_evf_twait_or_clr", "(obj, ptn, p_flgptn, tmout) TWF_ORW|TWF_BITCLR; return ercd==E_OK"),
    0x1017320a: ("nk_evf_wait_and", "(obj, ptn, p_flgptn) TWF_ANDW, TMO_FEVR; return 1"),
    0x10173228: ("nk_evf_wait_and_clr", "(obj, ptn, p_flgptn) TWF_ANDW|TWF_BITCLR, TMO_FEVR; return 1"),
    0x10173246: ("nk_evf_twait_and", "(obj, ptn, p_flgptn, tmout) TWF_ANDW; return ercd==E_OK"),
    0x10173266: ("nk_evf_twait_and_clr", "(obj, ptn, p_flgptn, tmout) TWF_ANDW|TWF_BITCLR; return ercd==E_OK"),
}
# слова пролога ARM-обёртки, кроме stmdb sp!,{…} (E92Dxxxx): add r4,sp,#4 / mov r0,sp
PROLOGUE = {0xE28D4004, 0xE1A0000D}
VENEER = 0x46C04778          # Thumb `bx pc; nop` -> ARM-код по +4
RANK = {"K": 4, "U": 4, "Q": 3, "S": 2, "H": 1, "G": 1, "": 0}


def defines(path, prefix):
    return {m.group(1): int(m.group(2), 16) for m in re.finditer(
        r"#define\s+(%s\w+)\s+(0x[0-9a-fA-F]+)" % prefix, path.read_text(encoding="utf-8", errors="replace"))}


def scan(data):
    """[(start, site, svc, code)] — все ARM svc #4/6/9 в области ядра."""
    out = []
    for off in range(KERNEL[0] - BASE, KERNEL[1] - BASE, 4):
        w = struct.unpack_from("<I", data, off)[0]
        if (w & 0xFFFFFF00) != 0xEF000000 or (w & 0xFF) not in (4, 6, 9):
            continue
        code, start = None, off
        for back in range(1, 6):
            o = off - 4 * back
            i = struct.unpack_from("<I", data, o)[0]
            if (i & 0xFFFFF000) == 0xE59FC000:
                code = struct.unpack_from("<I", data, o + 8 + (i & 0xFFF))[0]
            elif (i & 0xFFFFF000) == 0xE3A0C000:
                rot, imm = (i >> 8) & 0xF, i & 0xFF
                code = ((imm >> (2 * rot)) | (imm << (32 - 2 * rot))) & 0xFFFFFFFF
            elif i not in PROLOGUE and (i & 0xFFFF0000) != 0xE92D0000:
                break
            start = o
        out.append((BASE + start, BASE + off, w & 0xFF, code))
    return out


def build(data):
    tfn = {c >> 16 & 0xFF: (n, c) for n, c in defines(TK_INC / "sys/svc/tkfncd.h", "TFN_").items()}
    tdfn = {c: n for n, c in defines(TK_INC / "sys/svc/tdfncd.h", "TDFN_").items()}
    rows = []
    for start, site, svc, code in scan(data):
        r = {"addr": start, "mode": "arm", "svc": svc, "code": code}
        if svc == 6 and code is not None and code & 0x80000000:
            fn, argc = code >> 16 & 0xFF, code >> 8 & 0xFF
            if start in OVERRIDES:
                r["name"], r["evidence"], r["note"] = OVERRIDES[start]
            else:
                off_fn = fn if fn <= 0x0D else fn + 6 if fn >= 0x1B else None
                if off_fn is None or off_fn not in tfn:
                    print(f"warn: 0x{start:08x} код 0x{code:08x} без имени", file=sys.stderr)
                    continue
                name, ocode = tfn[off_fn]
                r["name"] = "tk_" + name[4:].lower()
                r["evidence"] = "S"
                rule = "= офиц." if fn <= 0x0D else f"правило −6 (офиц. 0x{ocode:08x})"
                r["note"] = f"svc #6 0x{code:08x} fn 0x{fn:02x} argc {argc}: {rule}"
                if (ocode >> 8 & 0xFF) != argc:
                    r["note"] += f"; argc офиц. {ocode >> 8 & 0xFF}"
        elif svc == 6:
            if code not in EXT:
                print(f"warn: 0x{start:08x} расш. SVC 0x{code:08x} без имени", file=sys.stderr)
                continue
            r["name"], r["evidence"], r["note"] = EXT[code]
        elif svc == 9:
            name = tdfn.get(code)
            if not name:
                continue
            r["name"], r["evidence"] = "td_" + name[5:].lower(), "S"
            r["note"] = f"svc #9 0x{code:08x} = офиц. TDFN_{name[5:]}"
        else:
            if code not in TM:
                continue
            r["name"], r["evidence"], r["note"] = TM[code], "S", f"svc #4 ip={code}"
        rows.append(r)
        if struct.unpack_from("<I", data, start - 4 - BASE)[0] == VENEER:
            rows.append({"addr": start - 4, "mode": "thumb", "svc": None, "code": None,
                         # имя по соглашению танков дерева (import_ghidra.thunk_name)
                         "name": f"thunk_{start - 4:08x}_{r['name']}", "evidence": "S",
                         "note": f"Thumb `bx pc; nop` -> ARM 0x{start:08x} (вызов из Thumb через b.w)"})
    for addr, (name, note) in GLUE.items():
        rows.append({"addr": addr, "mode": "thumb", "svc": None, "code": None,
                     "name": name, "evidence": "S", "note": "клей Nikon " + note})
    rows.sort(key=lambda r: r["addr"])
    names = [r["name"] for r in rows]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise SystemExit(f"дубли имён: {sorted(dup)}")
    return rows


def main() -> int:
    dry = "--dry-run" in sys.argv
    data = STOCK.read_bytes()
    rows = build(data)
    by_mode = {}
    for r in rows:
        by_mode[(r["mode"], r["svc"])] = by_mode.get((r["mode"], r["svc"]), 0) + 1
    print(f"обёрток/клея: {len(rows)}; {by_mode}")
    if dry:
        for r in rows:
            print(f"  0x{r['addr']:08x} {r['mode']:5s} {r['name']:24s} {r['note']}")
        return 0

    mp = ROOT / "symbols" / "tkernel" / "z50-svc.json"
    mp.write_text(json.dumps([{**r, "addr": f"0x{r['addr']:08x}",
                               "code": None if r["code"] is None else f"0x{r['code']:08x}"}
                              for r in rows], ensure_ascii=False, indent=1), encoding="utf-8")

    vp = ROOT / "symbols" / "verified.json"
    sp = ROOT / "symbols" / "symbols.json"
    verified = json.loads(vp.read_text(encoding="utf-8"))
    symbols = json.loads(sp.read_text(encoding="utf-8"))
    vf, sy = verified["functions"], symbols["symbols"]
    ours = {f"0x{r['addr']:08x}" for r in rows}
    new_names = {r["name"] for r in rows}
    # прежние имена этого слоя на ЧУЖИХ адресах (tk_dly_tsk дважды и т.п.) не оставляем
    stale = [k for k, v in vf.items() if k not in ours and v[0] in new_names]
    stale += [k for k, v in sy.items() if k not in ours and v.get("name") in new_names
              and v.get("kind") == "func"]
    renamed = added = 0
    for r in rows:
        key = f"0x{r['addr']:08x}"
        ev = r["evidence"]
        old = vf.get(key)
        if old and old[0] == r["name"] and RANK.get(old[1], 0) > RANK.get(ev, 0):
            ev = old[1]           # камерная оценка при том же имени сохраняется
        if old and old[0] == r["name"] and old[2] and "tkernel-spec" not in old[2].split(" | ")[0] \
                and not old[2].startswith(("svc #", "клей Nikon", "Thumb `bx")):
            r["note"] = old[2].split(" | ")[0] + "; " + r["note"]   # ручная заметка (S27 и т.п.)
        renamed += bool(old and old[0] != r["name"])
        added += not old
        vf[key] = [r["name"], ev, r["note"]]
        s = sy.get(key, {"kind": "func", "module": ""})
        s.update({"name": r["name"], "kind": "func", "evidence": ev, "origin": "verified", "note": r["note"]})
        sy[key] = s
    for k in set(stale):
        old = vf.pop(k, None) or [sy[k]["name"]]
        sy.pop(k, None)
        print(f"  снято устаревшее имя {old[0]} @ {k}")
    symbols["count"] = len(sy)
    vp.write_text(json.dumps(verified, ensure_ascii=False, indent=1), encoding="utf-8")
    sp.write_text(json.dumps(symbols, ensure_ascii=False, indent=1), encoding="utf-8")

    ap = ROOT / "build" / "arm_entries.txt"
    arm = set(ap.read_text(encoding="utf-8").split()) if ap.exists() else set()
    n0 = len(arm)
    arm |= {f"{r['addr']:08x}" for r in rows if r["mode"] == "arm"}
    ap.write_text("\n".join(sorted(arm)) + "\n", encoding="utf-8")
    # Thumb-входы клея и переходников — строки entries.tsv для Z50FullSeed
    tp = ROOT / "build" / "thumb_svc_entries.txt"
    tp.write_text("".join(f"{r['addr']:08x}\tnone\t0\tkernel-svc\n" for r in rows if r["mode"] == "thumb"),
                  encoding="utf-8")
    print(f"verified.json/symbols.json: переименовано {renamed}, добавлено {added}; "
          f"arm_entries {n0} -> {len(arm)}; карта {mp.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
