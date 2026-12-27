# -*- coding: utf-8 -*-
"""小型 UI 组件与常用辅助。"""
import os
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl


def label(text="", role=None, badge=None, wrap=False, selectable=False):
    lb = QLabel(text)
    if role:
        lb.setProperty("role", role)
    if badge:
        lb.setProperty("badge", badge)
    if wrap:
        lb.setWordWrap(True)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def set_badge(lb, text, kind="gray"):
    lb.setText(text)
    lb.setProperty("badge", kind)
    lb.style().unpolish(lb)
    lb.style().polish(lb)


def button(text, kind=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def card(parent=None):
    c = QFrame(parent)
    c.setProperty("role", "card")
    return c


class PageHeader(QWidget):
    def __init__(self, title, subtitle, parent=None):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 4)
        h.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(3)
        left.addWidget(label(title, "pagetitle"))
        left.addWidget(label(subtitle, "pagesub", wrap=True))
        h.addLayout(left, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        h.addLayout(self.actions)

    def add_action(self, widget):
        self.actions.addWidget(widget)
        return widget


def hline():
    f = QFrame()
    f.setFrameShape(QFrame.HLine)
    f.setStyleSheet("color:#E9EDF5; background:#E9EDF5; max-height:1px;")
    return f


def clear_layout(layout):
    if layout is None:
        return
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        else:
            child = item.layout()
            if child is not None:
                clear_layout(child)


def h_spacer():
    s = QWidget()
    s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return s


def copy_safe(text):
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText(text)


def open_path(path):
    if path:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def open_url(url):
    if url:
        QDesktopServices.openUrl(QUrl(url))


def warn(parent, title, text):
    QMessageBox.warning(parent, title, text)


def info(parent, title, text):
    QMessageBox.information(parent, title, text)


def confirm(parent, title, text):
    return QMessageBox.question(parent, title, text,
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) == QMessageBox.Yes


def fmt_ts(ts):
    try:
        ts = float(ts)
        if ts <= 0:
            return "—"
        return time.strftime("%m-%d %H:%M", time.localtime(ts))
    except Exception:
        return "—"


def fmt_state(v):
    if v == 1:
        return "直播中", "green"
    if v == 0:
        return "未开播", "gray"
    return "待检测", "blue"


class Banner(QFrame):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setProperty("role", "banner")
        self.setVisible(False)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 14, 10)
        self.text = label("", "hint", wrap=True)
        self.text.setStyleSheet("color:#7A4A00;")
        h.addWidget(self.text, 1)
        self.buttons = QHBoxLayout()
        h.addLayout(self.buttons)

    def show_message(self, text, buttons=None):
        self.text.setText(text)
        clear_layout(self.buttons)
        for b in buttons or []:
            self.buttons.addWidget(b)
        self.setVisible(True)


def card_title(text, hint=""):
    """返回一个带标题的小卡片框架的 (frame, content_layout)。"""
    f = card()
    v = QVBoxLayout(f)
    v.setContentsMargins(16, 14, 16, 14)
    v.setSpacing(8)
    t = label(text, "sectiontitle")
    v.addWidget(t)
    if hint:
        v.addWidget(label(hint, "hint", wrap=True))
    return f, v


def make_icon_label(text, color="#2563EB", bg="#EAF2FF", size=40):
    lb = QLabel(text)
    lb.setAlignment(Qt.AlignCenter)
    lb.setFixedSize(size, size)
    lb.setStyleSheet("background:%s; color:%s; border-radius:%dpx; font-size:19px; font-weight:700;"
                     % (bg, color, size // 2))
    return lb


def stepper_label(num, text, active=False, done=False):
    color = "#FFFFFF" if active or done else "#6C7A90"
    bg = "#2563EB" if active else ("#0F9D58" if done else "#E8EDF5")
    prefix = "✓" if done else str(num)
    lb = QLabel("  %s  %s" % (prefix, text))
    lb.setFixedHeight(34)
    lb.setStyleSheet("background:%s; color:%s; border-radius:8px; padding:4px 10px; font-weight:%s;"
                     % (bg, color, "600" if active else "400"))
    return lb
