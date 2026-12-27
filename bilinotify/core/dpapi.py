# -*- coding: utf-8 -*-
"""Windows DPAPI 加解密（当前用户作用域）。"""
import base64
import ctypes
from ctypes import wintypes


class DPAPIError(RuntimeError):
    pass


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _crypt(data: bytes, protect: bool) -> bytes:
    blob_in = _DATA_BLOB()
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in.cbData = len(data)
    blob_in.pbData = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
    blob_out = _DATA_BLOB()
    func = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    ok = func(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out))
    if not ok:
        raise DPAPIError("DPAPI %s 失败 (WinError %s)" % ("加密" if protect else "解密", ctypes.get_last_error()))
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def protect(text: str) -> str:
    """把明文变成可写入 JSON 的字符串：dpapi:<base64>。"""
    if not text:
        return ""
    return "dpapi:" + base64.b64encode(_crypt(text.encode("utf-8"), True)).decode("ascii")


def unprotect(value: str) -> str:
    """还原 protect() 的结果；无法解密时抛 DPAPIError。"""
    if not value:
        return ""
    if not value.startswith("dpapi:"):
        # 兼容手工写入/测试用的明文
        return value
    try:
        raw = base64.b64decode(value[6:])
        return _crypt(raw, False).decode("utf-8")
    except DPAPIError:
        raise
    except Exception as e:
        raise DPAPIError("DPAPI 解密失败：%s" % e) from e
