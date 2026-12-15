// SPDX-License-Identifier: GPL-3.0-or-later
// Z50TypeSeed.java — pre/post-analysis seeding of NAMES and TYPES for the whole-EG run.
// ЛОКАЛЬНАЯ КОПИЯ (scripts/local) — оригинал был на отвалившемся E:.
// Восстановлена 2026-11-07 + исправлен конструктор FunctionDefinitionDataType
// (в Ghidra 12.x нет конструктора от Function).
// Input (script arg 1): type_seed.json из scripts/gen_type_seed.py:
//   { base, entries:[{addr,name,kind}], signatures:[{addr,name,ret,args:[{type,name}]}],
//     structures:[{name,addr,size,count?,fields:[{off,type,name}]}], arm_entries:["0x..."] }
// @category Nikon
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.data.*;
import ghidra.program.model.lang.Register;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.SourceType;
import java.io.*;
import java.math.BigInteger;
import java.nio.file.*;
import java.util.*;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;

public class Z50TypeSeed extends GhidraScript {
    DataTypeManager dtm;

    DataType typeOf(String t) {
        switch (t) {
            case "u8": return ByteDataType.dataType;
            case "u16": return UnsignedShortDataType.dataType;
            case "u32": return UnsignedIntegerDataType.dataType;
            case "s32": return IntegerDataType.dataType;
            case "ptr": return new PointerDataType();
            default: return ByteDataType.dataType;
        }
    }

    // Сигнатурные типы (раздел "signatures"): скаляры T-Kernel -> примитивы,
    // указатели -> ptr_void/ptr_u32/ptr:ИмяСтруктуры (структура создаётся пустой).
    DataType sigType(String t) {
        switch (t) {
            case "void": return VoidDataType.dataType;
            case "int": return IntegerDataType.dataType;
            case "uint": return UnsignedIntegerDataType.dataType;
            case "u8": return ByteDataType.dataType;
            case "u16": return UnsignedShortDataType.dataType;
            case "bool": return BooleanDataType.dataType;
            case "float": return FloatDataType.dataType;
            case "ptr_void": return PointerDataType.dataType;
            case "ptr_u8": return new PointerDataType(ByteDataType.dataType);
            case "ptr_u16": return new PointerDataType(UnsignedShortDataType.dataType);
            case "ptr_u32": return new PointerDataType(UnsignedIntegerDataType.dataType);
            case "ptr_s32": return new PointerDataType(IntegerDataType.dataType);
            default:
                if (t.startsWith("ptr:")) {
                    String sn = t.substring(4);
                    DataType existing = dtm.getDataType("/" + sn);
                    if (existing == null) {
                        existing = dtm.addDataType(new StructureDataType(sn, 0),
                            DataTypeConflictHandler.KEEP_HANDLER);
                    }
                    return new PointerDataType(existing);
                }
                return IntegerDataType.dataType;
        }
    }

    void applySignature(JsonObject s) {
        long addr = Long.decode(s.get("addr").getAsString());
        Address a = toAddr(addr);
        try {
            Function f = getFunctionAt(a);
            if (f == null) f = createFunction(a, null);
            if (f == null) {
                println("  signature skipped (no function): " + s.get("name").getAsString());
                return;
            }
            // Ghidra 12.x API: setReturnType + replaceParameters(ParameterImpl...),
            // DYNAMIC_STORAGE_FORMAL_PARAMS сам раздаёт регистры r0..r3.
            f.setReturnType(sigType(s.get("ret").getAsString()), SourceType.USER_DEFINED);
            var params = new ArrayList<ParameterImpl>();
            int idx = 0;
            if (s.has("args")) {
                for (var p : s.getAsJsonArray("args")) {
                    JsonObject po = p.getAsJsonObject();
                    String pname = po.has("name") && !po.get("name").isJsonNull()
                        ? po.get("name").getAsString() : ("param_" + idx);
                    params.add(new ParameterImpl(pname,
                        sigType(po.get("type").getAsString()),
                        currentProgram, SourceType.USER_DEFINED));
                    idx++;
                }
            }
            f.replaceParameters(params,
                Function.FunctionUpdateType.DYNAMIC_STORAGE_FORMAL_PARAMS, true,
                SourceType.USER_DEFINED);
            println("signature: " + s.get("name").getAsString() +
                    " (" + params.size() + " args)");
        } catch (Exception ex) {
            println("  signature skipped " + s.get("name").getAsString() + ": " + ex.getMessage());
        }
    }

    void applyStructure(JsonObject s) throws Exception {
        String name = s.get("name").getAsString();
        if (!s.has("addr") || s.get("addr").isJsonNull()) {
            // definition-only: тип в менеджер, применения нет (напр., блоб вне EG)
            StructureDataType st = new StructureDataType(name, s.get("size").getAsInt());
            if (s.has("fields")) {
                for (var f : s.getAsJsonArray("fields")) {
                    JsonObject fo = f.getAsJsonObject();
                    DataType t = typeOf(fo.get("type").getAsString());
                    st.replaceAtOffset(fo.get("off").getAsInt(), t, t.getLength(),
                        fo.get("name").getAsString(), null);
                }
            }
            dtm.addDataType(st, DataTypeConflictHandler.REPLACE_HANDLER);
            println("structure defined (no addr): " + name);
            return;
        }
        long addr = Long.decode(s.get("addr").getAsString());
        int size = s.get("size").getAsInt();
        StructureDataType st = new StructureDataType(name, size);
        if (s.has("fields")) {
            for (var f : s.getAsJsonArray("fields")) {
                JsonObject fo = f.getAsJsonObject();
                int off = fo.get("off").getAsInt();
                String tname = fo.get("type").getAsString();
                DataType t = typeOf(tname);
                st.replaceAtOffset(off, t, t.getLength(), fo.get("name").getAsString(), null);
            }
        }
        DataType added = dtm.addDataType(st, DataTypeConflictHandler.REPLACE_HANDLER);
        Address a = toAddr(addr);
        try {
            if (s.has("count")) {
                createData(a, new ArrayDataType(added, s.get("count").getAsInt(), size));
            } else {
                createData(a, added);
            }
        } catch (Exception ex) {
            println("  data apply skipped @ " + Long.toHexString(addr) + ": " + ex.getMessage());
        }
        currentProgram.getSymbolTable().createLabel(a, name, SourceType.USER_DEFINED);
        println("structure applied: " + name + " @ " + Long.toHexString(addr));
    }

    public void run() throws Exception {
        Path seedPath = Paths.get(getScriptArgs()[0]);
        JsonObject root = JsonParser.parseString(Files.readString(seedPath)).getAsJsonObject();
        dtm = currentProgram.getDataTypeManager();
        var mem = currentProgram.getMemory();
        var st = currentProgram.getSymbolTable();

        Register thumb = currentProgram.getLanguage().getRegister("TMode");
        var ctx = currentProgram.getProgramContext();

        // ARM-режим для функций, скомпилированных в ARM [S: E92D4010 у memcpy].
        int armCount = 0, armSkip = 0;
        Set<Address> armSet = new HashSet<>();
        if (root.has("arm_entries")) {
            for (var e : root.getAsJsonArray("arm_entries")) {
                Address ad = toAddr(Long.decode(e.getAsString()));
                armSet.add(ad);
                try {
                    ctx.setValue(thumb, ad, ad, BigInteger.ZERO);
                    armCount++;
                } catch (Exception ex) { armSkip++; }
            }
        }

        // метки
        int nFunc = 0, nData = 0;
        for (var e : root.getAsJsonArray("entries")) {
            JsonObject o = e.getAsJsonObject();
            long addr = o.get("addr").getAsLong();
            String name = o.get("name").getAsString();
            String kind = o.get("kind").getAsString();
            Address a = toAddr(addr);
            if (!mem.contains(a)) continue;
            try {
                if (kind.equals("func")) {
                    // Thumb по умолчанию — но не поверх ARM-входа (memcpy_arm и fix_entries.py)
                    if (getInstructionAt(a) == null && !armSet.contains(a)) {
                        try { ctx.setValue(thumb, a, a, BigInteger.ONE); } catch (Exception ignored) { }
                    }
                    st.createLabel(a, name, SourceType.USER_DEFINED);
                    // post-analysis: метка не становится именем функции —
                    // переименование явно, только дефолтные FUN_/thunk_
                    Function fn = getFunctionAt(a);
                    if (fn != null) {
                        String cur = fn.getName();
                        // + метка модуля Z50FullSeed `<модуль>_<адрес>` (kernel_svc_10036334) [2026-11-10]
                        if (cur.startsWith("FUN_") || cur.startsWith("thunk_")
                                || cur.endsWith("_" + Long.toHexString(addr))) {
                            fn.setName(name, SourceType.USER_DEFINED);
                        }
                    }
                    nFunc++;
                } else {
                    st.createLabel(a, name, SourceType.USER_DEFINED);
                    nData++;
                }
            } catch (Exception ex) { /* дубль метки — пропускаем */ }
        }
        println("labels: " + nFunc + " func, " + nData + " data/reg, arm=" + armCount + " (skipped " + armSkip + ")");

        if (root.has("signatures")) {
            for (var s : root.getAsJsonArray("signatures")) {
                applySignature(s.getAsJsonObject());
            }
        }

        if (root.has("structures")) {
            for (var s : root.getAsJsonArray("structures")) {
                try {
                    applyStructure(s.getAsJsonObject());
                } catch (Exception ex) {
                    println("structure skipped: " + ex);
                }
            }
        }
    }
}
