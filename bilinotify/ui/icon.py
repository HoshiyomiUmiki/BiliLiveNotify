"""应用窗口、引导页和系统托盘共用与 EXE 一致的 BiliCat 图标。"""
from pathlib import Path

from PySide6.QtGui import QIcon


def app_icon():
    return QIcon(str(Path(__file__).resolve().parents[2] / "assets" / "app.ico"))
