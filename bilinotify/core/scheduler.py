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
LEGACY_NAME = "BiliLiveNotify-Dev"
PRIOR = "Yomihoshi-Fairy-Dev"
PREFIX = "Umiki-Fairy-Dev"


def launch_path():
    from pathlib import Path
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve().parents[2] / "main.py"


def run_name(path, prefix=PREFIX):
    import uuid
    key = os.path.normcase(os.path.abspath(path))
    return prefix + "-" + uuid.uuid5(uuid.NAMESPACE_URL, key).hex


RUN_NAME = run_name(launch_path())


def app_launch_command(extra="--minimized"):
    target = launch_path()
    prefix = ""
    if not getattr(sys, "frozen", False):
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        prefix = '"%s" ' % (pyw if os.path.isfile(pyw) else sys.executable)
    return (prefix + '"%s" %s' % (target, extra)).rstrip()


def _read(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def _ours(command):
    target = '"%s" --minimized' % launch_path()
    return bool(command) and (command.casefold() == app_launch_command().casefold() or
        (command.lower().startswith('cmd.exe /d /c start "" /d "') and command.casefold().endswith(target.casefold())))


def migrate_startup(old, new):
    """仅接管旧程序的精确命令，写入并核对成功后再清除对应项。"""
    from pathlib import Path
    old, new = Path(old).resolve(), Path(new).resolve()
    if old.name not in ("BiliLiveNotify.exe", "Yomihoshi-Fairy.exe") or new.name != "海月Fairy.exe" or not new.is_file():
        raise ValueError("升级路径不正确")
    if not (old.parent == new.parent or (
            old.parent.name == old.stem + "-portable" and
            new.parent.name == "Umiki-Fairy-portable" and old.parent.parent == new.parent.parent)):
        raise ValueError("不是同一副本")
    direct = f'"{old}" --minimized'
    commands = {direct.casefold(), f'cmd.exe /d /c start "" /d "{old.parent}" {direct}'.casefold()}
    matches = {}
    names = (run_name(old, PRIOR),) if old.stem == "Yomihoshi-Fairy" else (run_name(old, LEGACY_NAME), LEGACY_NAME)
    for name in names:
        previous = _read(name)
        if previous.casefold() in commands:
            matches[name] = previous
    if not matches:
        return False
    target = run_name(new)
    command = f'"{new}" --minimized'
    if len(command) > 260 or _read(target) not in ("", command):
        raise OSError("自启命令过长或目标项已被使用")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, target, 0, winreg.REG_SZ, command)
        if _read(target) != command:
            raise OSError("无法确认新自启项，已保留原项")
        for name, previous in matches.items():
            if _read(name) == previous:
                winreg.DeleteValue(key, name)
    return True


def autostart_value():
    if not winreg:
        return ""
    for name in (RUN_NAME, LEGACY_NAME):
        cmd = _read(name)
        if _ours(cmd):
            return cmd
    return ""


def is_autostart_enabled():
    return bool(autostart_value())


def set_autostart(enabled):
    if not winreg:
        return False, "当前环境不支持 Windows 注册表"
    cmd = app_launch_command()
    if enabled and len(cmd) > 260:
        return False, "自启命令过长，请移到更短的路径后再启用。"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            for name in ([LEGACY_NAME] if enabled else [RUN_NAME, LEGACY_NAME]):
                if _ours(_read(name)):
                    winreg.DeleteValue(k, name)
        return True, cmd if enabled else ""
    except OSError as exc:
        return False, str(exc)


def stale_entries():
    """仅列出路径与本程序命名规则均匹配、且已不存在的 EXE。"""
    import re
    found = {}
    if not winreg:
        return found
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, cmd, typ = winreg.EnumValue(k, i)
                if typ != winreg.REG_SZ or not name.startswith((PREFIX, PRIOR, LEGACY_NAME)):
                    continue
                match = re.search(r'"([^"]+\\(?:BiliLiveNotify|Yomihoshi-Fairy|海月Fairy)\.exe)" --minimized$', cmd, re.I)
                if not match:
                    continue
                path = match[1]
                if name not in (LEGACY_NAME, run_name(path), run_name(path, PRIOR), run_name(path, LEGACY_NAME)):
                    continue
                if not os.path.isfile(path) and os.path.isdir(os.path.splitdrive(path)[0] + "\\"):
                    found[name] = cmd
    except OSError:
        pass
    return found


def remove_stale(entries):
    current = stale_entries()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        for name, value in entries.items():
            if current.get(name) == value and _read(name) == value:
                winreg.DeleteValue(k, name)


_legacy_cache = "unknown"
_next_check = 0


def legacy_task_state():
    import threading
    import time
    global _next_check
    if time.monotonic() >= _next_check:
        _next_check = time.monotonic() + 300
        threading.Thread(target=_refresh_legacy, daemon=True, name="legacy-check").start()
    return _legacy_cache


def _refresh_legacy():
    global _legacy_cache
    _legacy_cache = _probe_legacy()


def _probe_legacy():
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
