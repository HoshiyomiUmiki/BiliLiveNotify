# -*- coding: utf-8 -*-
"""Windows 11 风格的浅色主题（Qt Widgets + QSS，Win10 同样可用）。"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

ACCENT = "#2563EB"
ACCENT_SOFT = "#EAF2FF"
BG = "#F3F6FB"
SURFACE = "#FFFFFF"
BORDER = "#E4E8F0"
TEXT = "#1F2937"
MUTED = "#6B7280"
GREEN = "#0F9D58"
GREEN_SOFT = "#E7F8EF"
RED = "#D93025"
RED_SOFT = "#FDECEC"
AMBER = "#B45309"
AMBER_SOFT = "#FFF6E5"


class Win11CheckProxyStyle(QProxyStyle):
    """给可勾选项画一个清晰的圆角方框和勾号。

    原样式表只给了 indicator 的宽高，Fusion 只画出勾号，未勾选时几乎看不到
    点击位置。QSS 可以补边框，但无法画勾号，因此这里重绘复选框/列表勾选框。
    """

    def __init__(self):
        super().__init__("Fusion")

    def drawPrimitive(self, element, option, painter, widget=None):
        if element in (QStyle.PrimitiveElement.PE_IndicatorCheckBox,
                       QStyle.PrimitiveElement.PE_IndicatorItemViewItemCheck):
            self._draw_indicator(option, painter)
            return
        super().drawPrimitive(element, option, painter, widget)

    @staticmethod
    def _draw_indicator(option, painter):
        state = option.state
        on = bool(state & QStyle.StateFlag.State_On)
        partial = bool(state & QStyle.StateFlag.State_NoChange)
        enabled = bool(state & QStyle.StateFlag.State_Enabled)
        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        rect = QRectF(option.rect).adjusted(0.7, 0.7, -0.7, -0.7)
        if rect.width() <= 0 or rect.height() <= 0:
            return
        checked = on or partial
        radius = min(4.0, rect.width() * 0.24)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if checked:
            fill = QColor("#2563EB") if enabled else QColor("#A8C1F5")
            border = QColor("#1D4ED8") if enabled and hovered else fill
            painter.setBrush(fill)
            painter.setPen(QPen(border, 1.0))
            painter.drawRoundedRect(rect, radius, radius)
            if partial:
                pen = QPen(QColor("#FFFFFF"), max(1.8, rect.height() * 0.11))
                painter.setPen(pen)
                left = rect.left() + rect.width() * 0.25
                right = rect.right() - rect.width() * 0.25
                mid = rect.top() + rect.height() * 0.50
                painter.drawLine(left, mid, right, mid)
            else:
                pen = QPen(QColor("#FFFFFF"), max(2.0, rect.height() * 0.12),
                           Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                           Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                path = QPainterPath()
                path.moveTo(rect.left() + rect.width() * 0.23,
                            rect.top() + rect.height() * 0.51)
                path.lineTo(rect.left() + rect.width() * 0.43,
                            rect.top() + rect.height() * 0.72)
                path.lineTo(rect.left() + rect.width() * 0.78,
                            rect.top() + rect.height() * 0.30)
                painter.drawPath(path)
        else:
            painter.setBrush(QColor("#F2F7FF") if enabled and hovered else QColor("#FFFFFF"))
            painter.setPen(QPen(QColor("#2563EB") if enabled and hovered else QColor("#7C93B3"),
                                1.2))
            painter.drawRoundedRect(rect, radius, radius)
        painter.restore()


def stylesheet():
    return r"""
* { font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif; font-size: 13px; color: #1F2937; }
QWidget { background: transparent; }
QMainWindow, QDialog { background: #F3F6FB; }
QWidget#sidebar { background: #EEF3FC; border-right: 1px solid #DDE6F4; }
QWidget#sidebar QPushButton { text-align: left; border: none; border-radius: 8px; padding: 10px 14px; color: #3B4A61; font-size: 14px; background: transparent; }
QWidget#sidebar QPushButton:hover { background: #E3ECFB; color: #1E3A5F; }
QWidget#sidebar QPushButton:checked { background: #D6E5FF; color: #1D4ED8; font-weight: 600; }
QLabel[role="appname"] { font-size: 19px; font-weight: 700; color: #172B4D; }
QLabel[role="appsub"] { font-size: 11px; color: #6A7A92; }
QLabel[role="pagetitle"] { font-size: 24px; font-weight: 700; color: #15233D; }
QLabel[role="pagesub"] { font-size: 12px; color: #6C7A90; }
QLabel[role="sectiontitle"] { font-size: 15px; font-weight: 700; color: #1B2C49; }
QLabel[role="muted"] { color: #6C7A90; font-size: 12px; }
QLabel[role="hint"] { color: #6C7A90; font-size: 12px; }
QLabel[role="metric"] { font-size: 28px; font-weight: 700; color: #172B4D; }
QLabel[role="metriclabel"] { font-size: 12px; color: #6C7A90; }
QLabel[role="badge"] { border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600; }
QLabel[badge="green"] { background: #E7F8EF; color: #0B7A46; }
QLabel[badge="red"] { background: #FDECEC; color: #B42318; }
QLabel[badge="amber"] { background: #FFF6E5; color: #9A5B00; }
QLabel[badge="blue"] { background: #EAF2FF; color: #1D4ED8; }
QLabel[badge="gray"] { background: #EEF1F5; color: #5B6677; }
QFrame[role="card"] { background: #FFFFFF; border: 1px solid #E4E8F0; border-radius: 12px; }
QFrame[role="banner"] { background: #FFF6E5; border: 1px solid #F2D8A7; border-radius: 10px; }
QFrame[role="stepbar"] { background: transparent; border: none; }
QPushButton { border: 1px solid #D7DEE9; border-radius: 8px; padding: 7px 14px; background: #FFFFFF; color: #26364D; }
QPushButton:hover { background: #F2F7FF; border-color: #B9CFF3; }
QPushButton:pressed { background: #E5EEFC; }
QPushButton:disabled { color: #A3ADBB; background: #F5F6F8; border-color: #E4E8F0; }
QPushButton#primary { background: #2563EB; color: white; border: 1px solid #2563EB; font-weight: 600; }
QPushButton#primary:hover { background: #1D4ED8; border-color: #1D4ED8; }
QPushButton#primary:pressed { background: #1E40AF; }
QPushButton#primary:disabled { background: #A8C1F5; border-color: #A8C1F5; color: #F7FAFF; }
QPushButton#danger { color: #B42318; border-color: #F0C2C0; background: #FFF7F7; }
QPushButton#danger:hover { background: #FDECEC; }
QPushButton#link { border: none; background: transparent; color: #1D4ED8; padding: 2px 4px; }
QPushButton#link:hover { text-decoration: underline; background: transparent; }
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QComboBox, QDateEdit { background: #FFFFFF; border: 1px solid #D7DEE9; border-radius: 8px; padding: 7px 10px; selection-background-color: #BFD7FF; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #6EA0F5; }
QLineEdit[readOnly="true"] { background: #F7F9FC; color: #5B6677; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background: white; border: 1px solid #D7DEE9; selection-background-color: #EAF2FF; selection-color: #1D4ED8; outline: none; }
QTableWidget { background: #FFFFFF; border: 1px solid #E4E8F0; border-radius: 10px; gridline-color: #EFF2F7; selection-background-color: #EAF2FF; selection-color: #1F2937; }
QTableWidget::item { padding: 8px 6px; border-bottom: 1px solid #F0F3F8; }
QHeaderView::section { background: #F7F9FD; border: none; border-bottom: 1px solid #E4E8F0; padding: 9px 8px; color: #5B6677; font-size: 12px; font-weight: 600; }
QTabWidget::pane { border: 1px solid #E4E8F0; border-radius: 10px; background: #FFFFFF; top: -1px; }
QTabBar::tab { background: transparent; padding: 9px 18px; margin-right: 4px; border-bottom: 2px solid transparent; color: #5B6677; }
QTabBar::tab:selected { color: #1D4ED8; border-bottom: 2px solid #2563EB; font-weight: 600; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: #C8D2E1; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #AAB9CC; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0px; }
QScrollBar:horizontal { height: 10px; background: transparent; }
QScrollBar::handle:horizontal { background: #C8D2E1; border-radius: 4px; min-width: 30px; }
QGroupBox { font-weight: 600; border: 1px solid #E4E8F0; border-radius: 10px; margin-top: 12px; padding: 14px 12px 10px 12px; background: #FFFFFF; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; color: #26364D; }
QCheckBox { spacing: 9px; padding: 4px 2px; }
QCheckBox:disabled { color: #98A2B3; }
QCheckBox::indicator { width: 18px; height: 18px; }
QListWidget { background: #FFFFFF; border: 1px solid #D7DEE9; border-radius: 8px; padding: 2px; }
QListWidget::item { padding: 6px 4px; }
QListWidget::item:selected { background: #EAF2FF; color: #1F2937; }
QProgressBar { border: 1px solid #D7DEE9; border-radius: 6px; background: #F5F7FB; text-align: center; height: 16px; }
QProgressBar::chunk { background: #2563EB; border-radius: 5px; }
QMenu { background: #FFFFFF; border: 1px solid #D7DEE9; padding: 5px; }
QMenu::item { padding: 6px 22px; border-radius: 5px; }
QMenu::item:selected { background: #EAF2FF; }
QLabel#statusDot { font-size: 16px; }
QPlainTextEdit#logview { font-family: Consolas, "Microsoft YaHei UI", monospace; font-size: 12px; background: #0F172A; color: #D6E4FF; border: 1px solid #1E293B; border-radius: 10px; padding: 10px; }
QLabel#cover { border: 1px solid #E4E8F0; border-radius: 8px; background: #F7F9FC; }
"""


def apply_theme(app: QApplication):
    app.setStyle(Win11CheckProxyStyle())
    app.setStyleSheet(stylesheet())
    f = QFont("Microsoft YaHei UI", 10)
    app.setFont(f)
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor(BG))
    pal.setColor(QPalette.Base, QColor(SURFACE))
    pal.setColor(QPalette.Text, QColor(TEXT))
    pal.setColor(QPalette.WindowText, QColor(TEXT))
    pal.setColor(QPalette.ButtonText, QColor(TEXT))
    pal.setColor(QPalette.Highlight, QColor("#BCD7FF"))
    pal.setColor(QPalette.HighlightedText, QColor(TEXT))
    app.setPalette(pal)
