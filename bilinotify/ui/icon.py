# -*- coding: utf-8 -*-
"""运行时绘制应用图标（不依赖外部图片资源）。"""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)


def make_pixmap(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    r = QRectF(size * 0.04, size * 0.04, size * 0.92, size * 0.92)
    path = QPainterPath()
    path.addRoundedRect(r, size * 0.24, size * 0.24)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#3B82F6"))
    grad.setColorAt(0.6, QColor("#2563EB"))
    grad.setColorAt(1.0, QColor("#1E40AF"))
    p.fillPath(path, QBrush(grad))
    # 白色铃铛 + 直播信号
    p.setPen(QPen(QColor(255, 255, 255, 235), max(2.0, size * 0.065)))
    p.setBrush(QColor(255, 255, 255, 235))
    cx = size * 0.5
    bell = QPainterPath()
    bell.moveTo(cx - size * 0.19, size * 0.60)
    bell.cubicTo(cx - size * 0.15, size * 0.56, cx - size * 0.14, size * 0.42, cx - size * 0.11, size * 0.34)
    bell.cubicTo(cx - size * 0.07, size * 0.22, cx + size * 0.07, size * 0.22, cx + size * 0.11, size * 0.34)
    bell.cubicTo(cx + size * 0.14, size * 0.42, cx + size * 0.15, size * 0.56, cx + size * 0.19, size * 0.60)
    bell.lineTo(cx - size * 0.19, size * 0.60)
    p.drawPath(bell)
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(cx - size * 0.06, size * 0.65, size * 0.12, size * 0.10))
    p.setBrush(QColor("#4ADE80"))
    p.setPen(QPen(QColor("#FFFFFF"), max(1.5, size * 0.035)))
    p.drawEllipse(QRectF(size * 0.69, size * 0.68, size * 0.22, size * 0.22))
    p.end()
    return pm


def app_icon():
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_pixmap(s))
    return icon
