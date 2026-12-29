# -*- coding: utf-8 -*-
"""Windows 浏览器定位（Chrome / Edge / Firefox）与无头截图命令。"""
import os
import shutil
import subprocess
import sys
import time
import winreg

from .logutil import get_logger

PROVIDER_NAMES = {"chrome": "Google Chrome", "edge": "Microsoft Edge", "firefox": "Mozilla Firefox"}
PRIORITY = ["chrome", "edge", "firefox"]


class BrowserError(RuntimeError):
    pass


def _reg_app_paths(exe_name):
    out = []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe_name),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe_name),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\%s" % exe_name),
    ]
    for root, sub in roots:
        try:
            with winreg.OpenKey(root, sub) as k:
                v, _ = winreg.QueryValueEx(k, None)
                if v:
                    out.append(os.path.expandvars(str(v).strip('"')))
        except Exception:
            pass
    return out


def _common_paths(provider):
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    if provider == "chrome":
        return [
            os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
        ]
    if provider == "edge":
        return [
            os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    if provider == "firefox":
        return [
            os.path.join(pf, "Mozilla Firefox", "firefox.exe"),
            os.path.join(pf86, "Mozilla Firefox", "firefox.exe"),
            os.path.join(local, "Mozilla Firefox", "firefox.exe"),
        ]
    return []


def _decode_bytes(data):
    if not data:
        return ""
    for enc in ("utf-8", "gbk", "mbcs"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace")


def _version(path, provider):
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        args = [path, "--version"] if provider != "firefox" else [path, "-v"]
        p = subprocess.run(args, capture_output=True, timeout=6,
                           creationflags=flags)
        text = _decode_bytes(p.stdout) + _decode_bytes(p.stderr)
        return text.strip().splitlines()[0][:120] if text.strip() else ""
    except Exception:
        return ""


def detect_browsers(with_version=False):
    """返回按 Chrome → Edge → Firefox 排序的已安装浏览器列表。"""
    exe_names = {"chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe"}
    found = []
    seen = set()
    for provider in PRIORITY:
        paths = _reg_app_paths(exe_names[provider]) + _common_paths(provider)
        for p in paths:
            if not p:
                continue
            p = os.path.abspath(p)
            key = os.path.normcase(p)
            if key in seen or not os.path.isfile(p):
                continue
            seen.add(key)
            item = {"provider": provider, "name": PROVIDER_NAMES[provider],
                    "path": p, "version": ""}
            if with_version:
                item["version"] = _version(p, provider)
            found.append(item)
            break  # 每种浏览器只取最可信的一个安装路径
    return found


def _provider_from_path(path):
    low = os.path.basename(path or "").lower()
    if "chrome" in low:
        return "chrome"
    if "edge" in low or "msedge" in low:
        return "edge"
    if "firefox" in low:
        return "firefox"
    return ""


def resolve_browser(settings, with_version=False):
    """根据设置找到要用的浏览器；失败返回 None。

    settings = {"provider": "", "path": ""}。provider 为空表示自动（Chrome→Edge→Firefox）。
    手动路径无效时回退到自动检测。
    """
    log = get_logger("bilinotify.browser")
    b = settings or {}
    provider = b.get("provider") or ""
    path = b.get("path") or ""
    if path and os.path.isfile(path):
        prov = provider or _provider_from_path(path)
        if prov in PROVIDER_NAMES:
            return {"provider": prov, "name": PROVIDER_NAMES[prov], "path": path,
                    "version": _version(path, prov) if with_version else ""}
        log.warning("无法识别浏览器类型：%s", path)
    if provider:
        for c in detect_browsers(with_version=with_version):
            if c["provider"] == provider:
                return c
        log.warning("未找到设置的浏览器 %s，将尝试自动检测", provider)
    cands = detect_browsers(with_version=with_version)
    return cands[0] if cands else None


def screenshot_command(provider, path, html_uri, png_path, profile_dir,
                       width=720, height=1400):
    # Headless browsers do not reliably use the caller's working directory for
    # --screenshot / --user-data-dir, so always pass absolute paths.
    png_path = os.path.abspath(png_path)
    profile_dir = os.path.abspath(profile_dir)
    if provider in ("chrome", "edge"):
        return [
            path, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-background-networking",
            "--force-device-scale-factor=1",
            "--window-size=%d,%d" % (width, height),
            "--virtual-time-budget=6000",
            "--user-data-dir=" + profile_dir,
            "--screenshot=" + png_path,
            html_uri,
        ]
    if provider == "firefox":
        return [
            path, "--headless", "--no-remote", "-profile", profile_dir,
            "--window-size=%d,%d" % (width, height),
            "--screenshot", png_path, html_uri,
        ]
    raise BrowserError("不支持的浏览器类型：%s" % provider)


def _wait_for_png(png_path, timeout=20, min_size=1000):
    deadline = time.time() + timeout
    last = -1
    stable = 0
    while time.time() < deadline:
        if os.path.exists(png_path):
            size = os.path.getsize(png_path)
            if size > min_size and size == last:
                stable += 1
                if stable >= 2:
                    return True
            else:
                stable = 0
            last = size
        time.sleep(0.2)
    return os.path.exists(png_path) and os.path.getsize(png_path) > min_size


def run_browser_screenshot(provider, path, html_path, png_path, profile_dir,
                           width=720, height=1400, timeout=90, logger=None):
    """执行无头截图，返回 PNG 路径；失败抛 BrowserError。"""
    log = logger or get_logger("bilinotify.browser")
    from pathlib import Path
    uri = Path(html_path).resolve().as_uri()
    cmd = screenshot_command(provider, path, uri, png_path, profile_dir, width, height)
    os.makedirs(profile_dir, exist_ok=True)
    if os.path.exists(png_path):
        try:
            os.remove(png_path)
        except Exception:
            pass
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with subprocess.Popen(cmd, **kwargs) as child:
            try:
                _, err = child.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                if os.name == "nt" and child.poll() is None:
                    try:
                        subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                       timeout=5, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
                child.kill()
                raise
            p = subprocess.CompletedProcess(cmd, child.returncode, stderr=err)
    except subprocess.TimeoutExpired:
        raise BrowserError("%s 截图超时（%ss）" % (PROVIDER_NAMES.get(provider, provider), timeout))
    except Exception as e:
        raise BrowserError("启动浏览器失败：%s" % e)
    if not _wait_for_png(png_path, timeout=20):
        err = (p.stderr or b"").decode("utf-8", "replace")[-800:] if isinstance(p.stderr, bytes) else (p.stderr or "")[-800:]
        raise BrowserError("%s 未生成截图（退出码 %s）%s" % (
            PROVIDER_NAMES.get(provider, provider), p.returncode,
            ("：" + err.strip()) if err.strip() else ""))
    log.info("browser screenshot ok (%s): %s", provider, png_path)
    return png_path


def open_in_explorer(path):
    try:
        if os.path.exists(path):
            subprocess.Popen(["explorer", "/select," + os.path.abspath(path)])
    except Exception:
        pass
