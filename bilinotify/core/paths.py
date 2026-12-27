# -*- coding: utf-8 -*-
"""路径助手：源码运行与 PyInstaller onefile 运行均可用。"""
import json
import os
import sys
import tempfile
from pathlib import Path

APP_DIR_NAME = "BiliLiveNotify"


def _writable_dir(path: Path) -> bool:
    """确认目录真实可写（不仅是存在）；探测文件立即删除。"""
    probe = path / (".bilinotify-write-test-%d" % os.getpid())
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"ok")
        return True
    except OSError:
        return False
    finally:
        try:
            probe.unlink()
        except OSError:
            pass


def _data_candidates():
    """按顺序尝试的数据目录；后几项用于受限权限 / 安全策略环境。"""
    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
    else:
        app_dir = Path(__file__).resolve().parents[2]
    result = []
    for key in ("APPDATA", "LOCALAPPDATA"):
        base = os.environ.get(key)
        if base:
            result.append(Path(base) / APP_DIR_NAME)
    result.append(app_dir / "BiliLiveNotifyData")
    result.append(Path.home() / ".bililive-notify")
    result.append(Path(tempfile.gettempdir()) / "BiliLiveNotifyData")
    return result


def _config_entity_count(path: Path):
    """读取候选目录里配置的实体数量，读取失败时返回 None。"""
    try:
        with open(path / "config.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        return sum(len(data.get(k) or []) for k in ("bots", "groups", "rooms"))
    except (OSError, ValueError, TypeError):
        return None


def app_data_dir() -> Path:
    """用户数据目录：%APPDATA%\\BiliLiveNotify；不可写时自动回退（可用环境变量覆盖）。"""
    override = os.environ.get("BILILIVE_NOTIFY_DATA")
    if override:
        p = Path(override).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
    candidates = _data_candidates()
    # 升级保护：旧版本在某些受限目录中无法写 %APPDATA% 时，会把配置回退到
    # exe 旁的 BiliLiveNotifyData。修复 EXE 完整性标签后 %APPDATA% 变为可写，
    # 若直接取第一个可写目录会让老用户突然进入首次引导、看不到原配置。
    #
    # 反过来也有坑：如果某次从别的目录启动，生成了一个全新的空配置目录
    # （只有 onboarding_done=True，bot/群/直播间都是空的），只按“config.json
    # 存在”选目录就会永远选到这个空目录，旧的正式配置反而再也加载不到。
    # 因此先在有 config.json 的目录里选“配置实体最多”的（同为 0 时按候选
    # 顺序），为空时才回退到首个可写目录，避免覆盖/冷落已有配置。
    configured = []
    for index, candidate in enumerate(candidates):
        if (candidate / "config.json").is_file():
            score = _config_entity_count(candidate)
            if score is not None:
                configured.append((score, -index, candidate))
    for _score, _neg_index, candidate in sorted(configured, reverse=True):
        if _writable_dir(candidate):
            return candidate
    for candidate in candidates:
        if _writable_dir(candidate):
            return candidate
    raise RuntimeError("找不到可写的数据目录；请用 --data-dir 指定一个有写权限的目录")


def _resource_base() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def resource_path(*parts: str) -> str:
    return os.path.join(_resource_base(), "bilinotify", *parts)


def assets_dir() -> str:
    return resource_path("ui", "assets")


def temp_dir() -> str:
    for candidate in (Path(tempfile.gettempdir()) / APP_DIR_NAME,
                      app_data_dir() / "tmp"):
        if _writable_dir(candidate):
            return str(candidate)
    raise RuntimeError("找不到可写的临时目录")
