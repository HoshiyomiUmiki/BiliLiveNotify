"""应用数据跟随启动文件，资源仍从 PyInstaller 资源目录加载。"""
import os
import shutil
import re
import sys
import tempfile
from pathlib import Path


def app_data_dir() -> Path:
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).resolve().parent
    else:
        root = Path(__file__).resolve().parents[2]
    if re.search(r"(?i)[\\/](?:[^\\/]+\.zip(?:\.\d+)?|Temp\d+_[^\\/]*\.zip)[\\/]", str(root) + os.sep):
        raise OSError("请先将压缩包完整解压到普通文件夹，再运行程序。")
    if shutil.disk_usage(root).free < 5 * 1024 * 1024:
        raise OSError("程序所在磁盘剩余空间不足 5 MB，请先释放空间。")
    for name in ("config.json", "state.json"):
        path = root / name
        if path.is_file() and not path.is_symlink():
            try:
                with path.open("r+b"):
                    pass
            except OSError as exc:
                raise OSError(f"{name} 只读、被独占或无写入权限。") from exc
    # 不在其他位置尝试写入，避免启动另一套配置。
    with tempfile.NamedTemporaryFile(dir=root, prefix=".write-test-"):
        pass
    return root


def _resource_base() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def resource_path(*parts: str) -> str:
    return os.path.join(_resource_base(), "bilinotify", *parts)


def assets_dir() -> str:
    return resource_path("ui", "assets")


def temp_dir() -> str:
    folder = app_data_dir() / "tmp"
    folder.mkdir(exist_ok=True)
    return str(folder)
