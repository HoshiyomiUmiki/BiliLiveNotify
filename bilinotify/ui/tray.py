# -*- coding: utf-8 -*-
"""Windows 系统托盘注册探测。

QSystemTrayIcon.isSystemTrayAvailable()/isVisible() 在 Windows 上并不能
反映 Shell 是否真的接受了 NIM_ADD。例如在受限的启动上下文里，Qt 的 show()
不会报错、isVisible() 也是 True，但调用 Shell_NotifyIconW(NIM_ADD) 会返回
FALSE（GetLastError=5，Access Denied），托盘里根本没有图标。

这里用原生的 Shell_NotifyIconW 做一次真实的“加图标再删掉”探测，调用方
据此决定是否可以安全地把主窗口隐藏到托盘。
"""
import ctypes
import ctypes.wintypes as wt
import logging
import os

log = logging.getLogger("bilinotify.ui.tray")

NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_STATE = 0x00000008
NIS_HIDDEN = 0x00000001
WM_APP = 0x8000
PROBE_UID = 0xB17E


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uTimeoutOrVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wt.HICON),
    ]


def probe_tray_registration(hwnd, tip="BiliLiveNotify"):
    """尝试用真实的 Shell_NotifyIconW 注册一个隐藏图标并马上删除。

    返回 ``(ok, win32_error)``。非 Windows 返回 ``(True, 0)``。
    """
    if os.name != "nt":
        return True, 0
    if not hwnd:
        return False, 0
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32.Shell_NotifyIconW.argtypes = [
            wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wt.BOOL
        user32.LoadIconW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wt.HICON
    except Exception as ex:  # 理论上只会在非 Windows 或异常环境发生
        log.warning("加载托盘探测 API 失败：%s", ex)
        return False, 0

    hicon = user32.LoadIconW(None, ctypes.c_void_p(32512))  # IDI_APPLICATION
    if not hicon:
        return False, ctypes.get_last_error()
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = wt.HWND(int(hwnd))
    nid.uID = PROBE_UID
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_STATE
    nid.uCallbackMessage = WM_APP + 0x42
    nid.hIcon = hicon
    nid.szTip = str(tip)[:127]
    nid.dwState = NIS_HIDDEN
    nid.dwStateMask = NIS_HIDDEN

    ctypes.set_last_error(0)
    ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
    err = ctypes.get_last_error()
    if ok:
        ctypes.set_last_error(0)
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
    return ok, err
