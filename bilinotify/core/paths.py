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


def _pointer_path() -> Path:
    """数据目录指针文件；--data-dir / BILILIVE_NOTIFY_DATA 不读写它。"""
    override = os.environ.get("BILILIVE_NOTIFY_POINTER")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_DIR_NAME / "data-dir.txt"
    return Path(tempfile.gettempdir()) / APP_DIR_NAME / "data-dir.txt"


def _read_data_pointer():
    try:
        raw = _pointer_path().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        return Path(raw).expanduser()
    except (OSError, ValueError):
        return None


def _write_data_pointer(path: Path) -> bool:
    """原子写入用户级指针；失败不影响本次选择。"""
    target = _pointer_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(str(Path(path).resolve()), encoding="utf-8")
        os.replace(str(tmp), str(target))
        return True
    except OSError:
        return False


def app_data_dir() -> Path:
    """用户数据目录：%APPDATA%\\BiliLiveNotify；不可写时自动回退（可用环境变量覆盖）。"""
    override = os.environ.get("BILILIVE_NOTIFY_DATA")
    if override:
        p = Path(override).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
    candidates = _data_candidates()
    # 1) 用户级指针固定住用户的数据目录：首次按旧规则选一次，之后即使
    #    其它候选里出现实体更多/更少的配置，也不会自动切换。
    pointer = _read_data_pointer()
    if pointer is not None and pointer.is_dir() and _writable_dir(pointer):
        return pointer

    # 2) 首次选择：沿用 1.1.7 的兼容规则，取配置实体最多的候选（同分按
    #    候选顺序），为空时回退到首个可写目录。随后把选择写入指针。
    configured = []
    for index, candidate in enumerate(candidates):
        if (candidate / "config.json").is_file():
            score = _config_entity_count(candidate)
            if score is not None:
                configured.append((score, -index, candidate))
    chosen = None
    for _score, _neg_index, candidate in sorted(configured, reverse=True):
        if _writable_dir(candidate):
            chosen = candidate
            break
    if chosen is None:
        for candidate in candidates:
            if _writable_dir(candidate):
                chosen = candidate
                break
    if chosen is not None:
        _write_data_pointer(chosen)
        return chosen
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
