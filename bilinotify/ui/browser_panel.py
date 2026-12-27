# -*- coding: utf-8 -*-
"""可复用的浏览器选择 / 自动检测 / 截图测试面板。"""
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QVBoxLayout, QWidget)

from ..core import browser as browser_mod
from ..core import screenshot as shot_mod
from ..core.paths import temp_dir
from . import widgets
from .workers import run_async


def _infer_provider(path):
    low = os.path.basename(path or "").lower()
    if "msedge" in low or low.startswith("edge"):
        return "edge"
    if "chrome" in low or "chromium" in low:
        return "chrome"
    if "firefox" in low:
        return "firefox"
    return ""


class BrowserSelector(QWidget):
    """下拉选择自动/已检测浏览器/手动路径，并可测试无头截图。"""

    AUTO_TEXT = "自动选择（推荐：Chrome → Edge → Firefox）"
    MANUAL_TEXT = "手动指定可执行文件…"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._detected = []
        self._detected_once = False
        self._saved = {"provider": "", "path": ""}
        self._loading = False

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setMinimumWidth(360)
        row.addWidget(self.combo, 1)
        self.detect_btn = widgets.button("自动检测浏览器")
        self.detect_btn.setToolTip("自动寻找已安装的 Chrome、Edge、Firefox（含常见安装目录与注册表）")
        self.detect_btn.clicked.connect(lambda: self.start_detect(show=True))
        row.addWidget(self.detect_btn)
        v.addLayout(row)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择“手动指定”后，选择浏览器 exe 或输入完整路径")
        self.path_edit.textChanged.connect(lambda _: None)
        path_row.addWidget(self.path_edit, 1)
        self.browse_btn = widgets.button("浏览…")
        self.browse_btn.clicked.connect(self._browse)
        path_row.addWidget(self.browse_btn)
        form.addRow(widgets.label("浏览器路径", "muted"), path_row)
        v.addLayout(form)

        self.hint = widgets.label("", "hint", wrap=True)
        v.addWidget(self.hint)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)

        self.test_btn = widgets.button("测试截图")
        self.test_btn.clicked.connect(self._test)
        v.addWidget(self.test_btn, 0, Qt.AlignLeft)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(150)
        self.preview.setStyleSheet("border:1px solid #E4E8F0; border-radius:8px; background:#F7F9FC;")
        self.preview.setVisible(False)
        v.addWidget(self.preview)

        self.combo.currentIndexChanged.connect(self._on_mode_changed)
        self._rebuild_combo(auto_only=True)
        self._on_mode_changed()

    # ---------------------------------------------------------- 数据
    def value(self):
        data = self.combo.currentData()
        if not isinstance(data, dict):
            return {"provider": "", "path": ""}
        kind = data.get("kind")
        if kind == "detected":
            return {"provider": data.get("provider") or "", "path": data.get("path") or ""}
        if kind == "manual":
            path = self.path_edit.text().strip()
            return {"provider": _infer_provider(path), "path": path}
        return {"provider": "", "path": ""}

    def set_value(self, settings):
        settings = settings or {}
        self._saved = {"provider": settings.get("provider") or "",
                       "path": settings.get("path") or ""}
        self._apply_saved_selection()

    def _apply_saved_selection(self):
        provider = self._saved.get("provider") or ""
        path = self._saved.get("path") or ""
        self._loading = True
        try:
            if not path:
                self.combo.setCurrentIndex(0)
            else:
                found = -1
                for i in range(self.combo.count()):
                    d = self.combo.itemData(i)
                    if isinstance(d, dict) and d.get("kind") == "detected" and \
                            os.path.normcase(d.get("path") or "") == os.path.normcase(path):
                        found = i
                        break
                if found >= 0:
                    self.combo.setCurrentIndex(found)
                else:
                    # 保存的路径尚未在检测结果里（或手动路径）：走“手动”项
                    manual = self._manual_index()
                    if manual < 0:
                        self.combo.addItem(self.MANUAL_TEXT, {"kind": "manual"})
                        manual = self.combo.count() - 1
                    self.combo.setCurrentIndex(manual)
                self.path_edit.setText(path)
        finally:
            self._loading = False
        self._on_mode_changed()

    # ---------------------------------------------------------- 下拉
    def _manual_index(self):
        for i in range(self.combo.count()):
            d = self.combo.itemData(i)
            if isinstance(d, dict) and d.get("kind") == "manual":
                return i
        return -1

    def _current_is_manual(self):
        d = self.combo.currentData()
        return isinstance(d, dict) and d.get("kind") == "manual"

    def _rebuild_combo(self, auto_only=False):
        self._loading = True
        try:
            self.combo.clear()
            self.combo.addItem(self.AUTO_TEXT, None)
            if not auto_only:
                for b in self._detected:
                    label = "%s — %s" % (b.get("name") or b.get("provider"), b.get("path") or "")
                    if b.get("version"):
                        label += "  (%s)" % b["version"]
                    self.combo.addItem(label, {"kind": "detected", "provider": b.get("provider") or "",
                                               "path": b.get("path") or ""})
                self.combo.addItem(self.MANUAL_TEXT, {"kind": "manual"})
        finally:
            self._loading = False

    def _on_mode_changed(self, *_):
        if self._loading:
            return
        d = self.combo.currentData()
        if not isinstance(d, dict):
            self.path_edit.clear()
            self.path_edit.setReadOnly(True)
            self.browse_btn.setEnabled(False)
            self.hint.setText("无需填写路径。每次发送动态卡片时会按 Chrome → Edge → Firefox 的顺序自动查找。")
        elif d.get("kind") == "detected":
            self.path_edit.setText(d.get("path") or "")
            self.path_edit.setReadOnly(True)
            self.browse_btn.setEnabled(False)
            self.hint.setText("已选择检测到的浏览器。若浏览器升级后路径变化，请点「自动检测浏览器」。")
        else:
            self.path_edit.setReadOnly(False)
            self.browse_btn.setEnabled(True)
            self.hint.setText("手动指定时请选择浏览器主程序（chrome.exe / msedge.exe / firefox.exe）；"
                              "至少需要支持无头截图的 Chromium 内核浏览器。")

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择浏览器可执行文件", "",
                                              "浏览器程序 (*.exe);;所有文件 (*.*)")
        if path:
            self.path_edit.setText(path)
            self._saved["path"] = path
            self._saved["provider"] = _infer_provider(path)

    # ---------------------------------------------------------- 检测
    def ensure_detected(self):
        if not self._detected_once:
            self.start_detect(show=False)

    def start_detect(self, show=True):
        if self.detect_btn.isEnabled() is False:
            return
        self.detect_btn.setEnabled(False)
        self.status.setStyleSheet("color:#6C7A90;")
        self.status.setText("正在检测已安装的 Chrome / Edge / Firefox…")

        def work():
            return browser_mod.detect_browsers(with_version=True)

        run_async(work, lambda res: self._on_detected(res, show),
                  lambda exc: self._on_detect_err(exc), busy=self.detect_btn)

    def _on_detect_err(self, exc):
        self.status.setStyleSheet("color:#B42318;")
        self.status.setText("检测浏览器失败：%s" % exc)

    def _on_detected(self, browsers, show):
        self._detected = list(browsers or [])
        self._detected_once = True
        # 重新构建时不要丢失用户当前选择（若当前是手动路径则保留）
        current = self.combo.currentData()
        manual_now = isinstance(current, dict) and current.get("kind") == "manual"
        manual_path = self.path_edit.text().strip() if manual_now else ""
        self._rebuild_combo(auto_only=False)
        if manual_now:
            self._loading = True
            try:
                self.combo.setCurrentIndex(self._manual_index())
                self.path_edit.setText(manual_path)
            finally:
                self._loading = False
            self._on_mode_changed()
        elif self._saved.get("path"):
            self._apply_saved_selection()
        else:
            self._loading = True
            try:
                self.combo.setCurrentIndex(0)
            finally:
                self._loading = False
            self._on_mode_changed()

        if self._detected:
            names = "、".join("%s%s" % (b.get("name") or b.get("provider"),
                                        (" " + b["version"]) if b.get("version") else "")
                              for b in self._detected)
            self.status.setStyleSheet("color:#0B7A46;")
            self.status.setText("检测到 %d 个浏览器：%s" % (len(self._detected), names))
            if show:
                self._set_test_enabled(True)
        else:
            self.status.setStyleSheet("color:#B45309;")
            self.status.setText("未检测到 Chrome / Edge / Firefox。请安装其中之一，或点击「手动指定可执行文件…」填写路径。")

    def _set_test_enabled(self, on):
        self.test_btn.setEnabled(bool(on))

    # ---------------------------------------------------------- 测试
    def _test(self):
        val = self.value()
        path = val.get("path") or ""
        if path and not os.path.isfile(path):
            widgets.warn(self, "浏览器路径无效", "找不到浏览器程序：\n%s\n\n请重新检测或选择正确的可执行文件。" % path)
            return
        if not path:
            try:
                b = browser_mod.resolve_browser({})
            except Exception as e:
                b = None
            if not b:
                widgets.warn(self, "未找到浏览器", "未检测到 Chrome、Edge 或 Firefox。请安装浏览器或手动指定路径。")
                return
        else:
            b = {"provider": val.get("provider") or _infer_provider(path), "path": path,
                 "name": (val.get("provider") or "browser").capitalize()}
        out = os.path.join(temp_dir(), "browser_test_preview.png")
        self.test_btn.setEnabled(False)
        self.status.setStyleSheet("color:#6C7A90;")
        self.status.setText("正在用所选浏览器生成测试截图，请稍候…（首次启动可能需数秒）…")

        def work():
            return shot_mod.test_browser_screenshot(b, out, timeout=45)

        run_async(work, lambda res: self._test_done(res, out), self._test_err, busy=self.test_btn)

    def _test_err(self, exc):
        self.test_btn.setEnabled(True)
        self.status.setStyleSheet("color:#B42318;")
        self.status.setText("测试失败：%s" % exc)

    def _test_done(self, result, out):
        self.test_btn.setEnabled(True)
        if isinstance(result, tuple):
            ok = result[0] if result else False
            payload = result[1] if len(result) > 1 else ""
        else:
            ok, payload = bool(result), ""
        if not ok:
            self.status.setStyleSheet("color:#B42318;")
            self.status.setText("测试失败：%s" % (payload or "浏览器未能生成截图"))
            self.preview.setVisible(False)
            return
        png = payload if isinstance(payload, str) and os.path.isfile(payload) else out
        pix = QPixmap(png)
        if pix.isNull():
            self.status.setStyleSheet("color:#B42318;")
            self.status.setText("测试失败：截图文件无法读取")
            return
        show = pix.scaledToWidth(min(560, max(320, pix.width())), Qt.SmoothTransformation)
        self.preview.setPixmap(show)
        self.preview.setVisible(True)
        self.status.setStyleSheet("color:#0B7A46;")
        self.status.setText("测试成功：浏览器无头截图可用。动态通知将优先使用卡片图 + 文案的同一条消息。")
