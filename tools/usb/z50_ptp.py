# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows WPD transport for the Nikon Z50 PTP/MTP channel (host side, no firmware change).

Runs on Windows against the camera's existing MTP driver (camera USB setting = MTP/PTP);
no replacement driver is installed. Sends standard PTP operations and, behind an explicit
flag, the Nikon service channel. Constants are the exact values from the Windows SDK header
WpdMtpExtensions.h (category {4D545058-1A2E-4106-A357-771E0819FC56}) and PortableDevice.h.

Provenance: the three-phase WPD command/data flow and the raw-vtable workaround for device
enumeration and response iteration follow two MIT-licensed references read 2026-11-02:
Ekrynox/Nikon-Ekrynox-SDK (C++ WPD transport) and summershrimp/NikonUnlock (Python
wpd_transport.py, validated on Z6 C3.80). This is an independent implementation for the Z50;
see docs/references/PTP-DEBUGGER.ru.md. Nothing here writes camera memory or NVRAM.
"""
import ctypes as C
import os

MTPEXT = "{4D545058-1A2E-4106-A357-771E0819FC56}"   # WPD_CATEGORY_MTP_EXT_VENDOR_OPERATIONS
COMMON = "{F0422A9C-5DC8-4440-B5BD-5DF28835658A}"   # WPD_CATEGORY_COMMON
# Command ids inside MTPEXT (WpdMtpExtensions.h PIDs):
CMD_EXEC_NO_DATA, CMD_EXEC_READ, CMD_EXEC_WRITE = 12, 13, 14
CMD_READ_DATA, CMD_WRITE_DATA, CMD_END = 15, 16, 17
# Property ids inside MTPEXT:
P_OPCODE, P_PARAMS, P_RESP_CODE, P_RESP_PARAMS = 1001, 1002, 1003, 1004
P_CONTEXT, P_TOTAL, P_NUM_READ, P_NUM_READ_OUT = 1006, 1007, 1008, 1009
P_NUM_WRITE, P_NUM_WRITTEN, P_DATA, P_OPTIMAL = 1010, 1011, 1012, 1013
# COMMON property ids:
P_CMD_CATEGORY, P_CMD_ID, P_HRESULT = 1001, 1002, 1003
MAX_TRANSFER = 16 * 1024 * 1024
PTP_OK = 0x2001


class PtpError(RuntimeError):
    def __init__(self, code, params=()):
        self.code, self.params = code, tuple(params)
        super().__init__(f"PTP response 0x{code:04X}, params={list(self.params)}")


class WpdCamera:
    """One open WPD session to a camera. Use as a context manager."""

    def __init__(self, device_id=None, require_vid="vid_04b0"):
        self._load()
        ids = self.devices()
        nikon = [d for d in ids if require_vid in d.lower()] if require_vid else ids
        if device_id is None:
            if len(nikon) != 1:
                raise RuntimeError(f"Pick one device with --device. Found Nikon: {nikon}\nAll: {ids}")
            device_id = nikon[0]
        elif device_id not in ids:
            raise RuntimeError(f"Device not present: {device_id}")
        self.device_id = device_id
        self.dev = self.client.CreateObject(self.api.PortableDevice)
        self.dev.Open(device_id, self._client_info())
        self.identity = None

    # ---- COM / module loading ------------------------------------------------
    @classmethod
    def _load(cls):
        if hasattr(cls, "client"):
            return
        if os.name != "nt":
            raise RuntimeError("WPD is Windows-only; run this on the PC the camera is plugged into")
        import comtypes
        import comtypes.client
        cls.comtypes, cls.client = comtypes, comtypes.client
        system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        cls.api = cls.client.GetModule(os.path.join(system, "PortableDeviceApi.dll"))
        cls.typ = cls.client.GetModule(os.path.join(system, "PortableDeviceTypes.dll"))
        cls.ole = C.OleDLL("ole32")
        cls.ole.PropVariantClear.argtypes = [C.c_void_p]
        cls.ole.CoTaskMemFree.argtypes = [C.c_void_p]
        cls.ole.CoTaskMemFree.restype = None

    @staticmethod
    def _vcall(obj, slot, argtypes, *args):
        """Call COM method by vtable slot (avoids generated array marshaling)."""
        pointer = C.cast(obj, C.c_void_p)
        vtable = C.cast(pointer, C.POINTER(C.POINTER(C.c_void_p)))[0]
        fn = C.WINFUNCTYPE(C.c_long, C.c_void_p, *argtypes)(vtable[slot])
        hr = fn(pointer, *args)
        if hr < 0:
            raise OSError(f"COM slot {slot}: HRESULT 0x{hr & 0xffffffff:08X}")

    @classmethod
    def devices(cls):
        cls._load()
        manager = cls.client.CreateObject(cls.api.PortableDeviceManager)
        n = C.c_ulong(0)
        cls._vcall(manager, 3, [C.c_void_p, C.POINTER(C.c_ulong)], None, C.byref(n))
        buf = (C.c_void_p * n.value)()
        cls._vcall(manager, 3, [C.c_void_p, C.POINTER(C.c_ulong)], buf, C.byref(n))
        out = []
        for p in buf[:n.value]:
            if p:
                try:
                    out.append(C.wstring_at(p))
                finally:
                    cls.ole.CoTaskMemFree(p)
        return out

    def _client_info(self):
        info = self.client.CreateObject(self.typ.PortableDeviceValues)
        return info

    # ---- PROPERTYKEY / values helpers ---------------------------------------
    def _key(self, pid, category=MTPEXT):
        key = self.typ._tagpropertykey()
        fields = [f[0] for f in key._fields_]
        setattr(key, fields[0], self.comtypes.GUID(category))
        setattr(key, fields[1], pid)
        return key

    def _values(self):
        return self.client.CreateObject(self.typ.PortableDeviceValues)

    def _command_values(self, command_id, opcode=None, params=()):
        v = self._values()
        v.SetGuidValue(self._key(P_CMD_CATEGORY, COMMON), self.comtypes.GUID(MTPEXT))
        v.SetUnsignedIntegerValue(self._key(P_CMD_ID, COMMON), command_id)
        if opcode is not None:
            v.SetUnsignedIntegerValue(self._key(P_OPCODE), opcode)
            coll = self.client.CreateObject(self.typ.PortableDevicePropVariantCollection)
            for p in params:
                var = self.typ.tag_inner_PROPVARIANT()
                var.vt = 19  # VT_UI4
                getattr(var, var._fields_[4][0]).ulVal = p & 0xffffffff
                coll.Add(C.pointer(var))
            v.SetIPortableDevicePropVariantCollectionValue(self._key(P_PARAMS), coll)
        return v

    def _decode(self, buf):
        vt = C.c_ushort.from_buffer(buf).value
        if vt in (19, 10):                                   # VT_UI4 / VT_ERROR
            return C.c_uint32.from_buffer(buf, 8).value
        if vt == 21:                                         # VT_UI8
            return C.c_uint64.from_buffer(buf, 8).value
        if vt == 31:                                         # VT_LPWSTR
            p = C.c_void_p.from_buffer(buf, 8).value
            return C.wstring_at(p) if p else ""
        if vt == (0x1000 | 17):                              # VT_VECTOR|VT_UI1
            class Vec(C.Structure):
                _fields_ = [("count", C.c_uint32), ("data", C.c_void_p)]
            vec = Vec.from_buffer(buf, 8)
            if vec.count > MAX_TRANSFER:
                raise RuntimeError("Unreasonable WPD buffer size")
            return C.string_at(vec.data, vec.count) if vec.count else b""
        if vt == 13:                                         # VT_UNKNOWN (collection)
            p = C.c_void_p(C.c_void_p.from_buffer(buf, 8).value)
            n = C.c_ulong()
            self._vcall(p, 3, [C.POINTER(C.c_ulong)], C.byref(n))
            if n.value > 100000:
                raise RuntimeError("Unreasonable collection size")
            out = []
            for i in range(n.value):
                child = C.create_string_buffer(32)
                try:
                    self._vcall(p, 4, [C.c_ulong, C.c_void_p], i, C.byref(child))
                    out.append(self._decode(child))
                finally:
                    self.ole.PropVariantClear(C.byref(child))
            return out
        if vt == 0:
            return None
        raise RuntimeError(f"Unexpected PROPVARIANT type {vt}")

    def _execute(self, values):
        result_values = self.dev.SendCommand(0, values)
        n = C.c_ulong()
        self._vcall(result_values, 3, [C.POINTER(C.c_ulong)], C.byref(n))
        out = {}
        for i in range(n.value):
            key = self.typ._tagpropertykey()
            buf = C.create_string_buffer(32)
            try:
                self._vcall(result_values, 4, [C.c_ulong, C.c_void_p, C.c_void_p], i, C.byref(key), C.byref(buf))
                fields = [f[0] for f in key._fields_]
                cat = str(getattr(key, fields[0])).lower()
                pid = int(getattr(key, fields[1]))
                if cat == MTPEXT.lower() or (cat == COMMON.lower() and pid == P_HRESULT):
                    out[(cat, pid)] = self._decode(buf)
            finally:
                self.ole.PropVariantClear(C.byref(buf))
        hr = out.get((COMMON.lower(), P_HRESULT), 0)
        if hr & 0x80000000:
            raise OSError(f"WPD command HRESULT 0x{hr & 0xffffffff:08X}")
        return {pid: val for (cat, pid), val in out.items() if cat == MTPEXT.lower()}

    @staticmethod
    def _response(result):
        return result.get(P_RESP_CODE), tuple(result.get(P_RESP_PARAMS) or ())

    # ---- PTP operations ------------------------------------------------------
    def send(self, opcode, params=()):
        """Operation with no data phase. Returns (response_code, response_params)."""
        return self._response(self._execute(self._command_values(CMD_EXEC_NO_DATA, opcode, params)))

    def _end(self, context):
        v = self._command_values(CMD_END)
        v.SetStringValue(self._key(P_CONTEXT), context)
        return self._response(self._execute(v))

    def read(self, opcode, params=()):
        """Operation with data from the camera. Returns (data_bytes, (code, params))."""
        begin = self._execute(self._command_values(CMD_EXEC_READ, opcode, params))
        if P_CONTEXT not in begin:
            return b"", self._response(begin)
        context = begin[P_CONTEXT]
        total = begin.get(P_TOTAL)
        if total is None or total < 0 or total > MAX_TRANSFER:
            self._end(context)
            raise RuntimeError(f"Unsupported/unknown transfer size {total!r}")
        chunk = min(begin.get(P_OPTIMAL, 65536) or 65536, 262144)
        data = bytearray()
        try:
            while len(data) < total:
                length = min(chunk, total - len(data))
                v = self._command_values(CMD_READ_DATA)
                v.SetStringValue(self._key(P_CONTEXT), context)
                v.SetUnsignedIntegerValue(self._key(P_NUM_READ), length)
                v.SetBufferValue(self._key(P_DATA), (C.c_ubyte * length)(), length)
                r = self._execute(v)
                got, payload = r.get(P_NUM_READ_OUT), r.get(P_DATA)
                if not isinstance(payload, bytes) or got != len(payload) or not 0 < got <= length:
                    raise RuntimeError("Invalid/short WPD read")
                data.extend(payload)
        finally:
            response = self._end(context)
        return bytes(data), response

    def write(self, opcode, params, data):
        """Operation with data to the camera. DANGEROUS: can change camera state."""
        if len(data) > MAX_TRANSFER:
            raise ValueError("Data too large")
        v = self._command_values(CMD_EXEC_WRITE, opcode, params)
        v.SetUnsignedLargeIntegerValue(self._key(P_TOTAL), len(data))
        begin = self._execute(v)
        if P_CONTEXT not in begin:
            raise RuntimeError(f"Write transfer context missing: {begin}")
        context = begin[P_CONTEXT]
        chunk = min(begin.get(P_OPTIMAL, 65536) or 65536, 262144)
        try:
            for start in range(0, len(data), chunk) or [0]:
                block = bytes(data[start:start + chunk])
                v = self._command_values(CMD_WRITE_DATA)
                v.SetStringValue(self._key(P_CONTEXT), context)
                v.SetUnsignedIntegerValue(self._key(P_NUM_WRITE), len(block))
                v.SetBufferValue(self._key(P_DATA), (C.c_ubyte * len(block)).from_buffer_copy(block), len(block))
                r = self._execute(v)
                if r.get(P_NUM_WRITTEN) != len(block):
                    raise RuntimeError("Short WPD write; not retrying")
        finally:
            response = self._end(context)
        return response

    # ---- Convenience ---------------------------------------------------------
    def device_info(self):
        data, resp = self.read(0x1001)
        if resp[0] not in (None, PTP_OK):
            raise PtpError(*resp)
        self.identity = parse_device_info(data)
        return self.identity

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            self.dev.Close()
        except Exception:
            pass


def parse_device_info(data):
    """Parse a PTP DeviceInfo dataset (no vendor-private interpretation)."""
    off = [0]

    def take(n):
        v = data[off[0]:off[0] + n]
        if len(v) != n:
            raise ValueError("Truncated DeviceInfo")
        off[0] += n
        return v

    import struct

    def u16():
        return struct.unpack("<H", take(2))[0]

    def u32():
        return struct.unpack("<I", take(4))[0]

    def string():
        n = take(1)[0]
        return take(n * 2).decode("utf-16le").rstrip("\x00") if n else ""

    def u16_array():
        return [u16() for _ in range(u32())]

    std = u16(); vext_id = u32(); vext_ver = u16()
    vext_desc = string(); func_mode = u16()
    ops = u16_array(); events = u16_array(); props = u16_array()
    capture = u16_array(); image = u16_array()
    manuf = string(); model = string(); version = string(); serial = string()
    return dict(standard_version=std, vendor_extension_id=vext_id, vendor_extension_version=vext_ver,
                operations=ops, events=events, device_props=props,
                manufacturer=manuf, model=model, version=version, serial=serial)
