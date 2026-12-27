# -*- coding: utf-8 -*-
r"""随 Windows 启动（当前用户 HKCU\...\Run，无需管理员）与旧任务探测。"""
import os
import subprocess
import sys

try:
    import winreg
except Exception:  # pragma: no cover
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BiliLiveNotify"


def app_launch_command(extra="--minimized"):
    if getattr(sys, "frozen", False):
        # 单文件版以 --runtime-tmpdir . 构建，依赖工作目录为 exe 所在目录；
        # HKCU Run 项启动时工作目录不受控，所以通过 start /d 显式指定。
        exe = os.path.abspath(sys.executable)
        suffix = ((" " + extra) if extra else "")
        return 'cmd.exe /d /c start "" /d "%s" "%s"%s' % (
            os.path.dirname(exe), exe, suffix)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.isfile(pyw) else sys.executable
    return '"%s" "%s"' % (exe, os.path.join(root, "main.py")) + ((" " + extra) if extra else "")


def is_autostart_enabled():
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


def autostart_value():
    if winreg is None:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            return str(winreg.QueryValueEx(k, RUN_NAME)[0])
    except OSError:
        return ""


def set_autostart(enabled):
    """写/删当前用户 Run 项；返回 (ok, message)。"""
    if winreg is None:
        return False, "当前环境不支持 Windows 注册表"
    cmd = app_launch_command("--minimized")
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True, cmd if enabled else ""
    except Exception as e:
        return False, str(e)


def legacy_task_state():
    """只读探测旧版计划任务 QQBotBiliNotify。返回 'running' / 'idle' / 'unknown' / 'absent'。"""
    try:
        r = subprocess.run(["schtasks", "/query", "/tn", "QQBotBiliNotify", "/fo", "LIST"],
                           capture_output=True, timeout=8,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def _dec(data):
            if not data:
                return ""
            for enc in ("utf-8", "gbk", "mbcs"):
                try:
                    return data.decode(enc)
                except (UnicodeDecodeError, LookupError):
                    continue
            return data.decode("utf-8", "replace")

        err = _dec(r.stderr)
        if r.returncode != 0:
            if "cannot find" in err.lower() or "找不到" in err:
                return "absent"
            return "unknown"
        out = _dec(r.stdout).lower()
        if "running" in out or "正在运行" in out:
            return "running"
        return "idle"
    except Exception:
        return "unknown"
