# -*- coding: utf-8 -*-
"""主窗口：左侧导航 + 七个功能页面 + 系统托盘。"""
import logging

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout,
                               QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QStackedWidget,
                               QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import APP_DISPLAY_NAME, APP_VERSION
from ..core import models, scheduler
from . import widgets
from .icon import app_icon
from .onboarding import OnboardingWizard
from .pages import BotsPage, DashboardPage, GroupsPage, RoomsPage
from .pages_settings import HelpPage, LogsPage, SettingsPage
from .tray import probe_tray_registration


class MainWindow(QMainWindow):
    def __init__(self, store, engine, log_path="", start_minimized=False):
        super().__init__()
        self.store = store
        self.engine = engine
        self.log_path = log_path or ""
        self.log = logging.getLogger("bilinotify.ui")
        self._force_quit = False
        self._shutdown_done = False
        self._onboarding_open = False
        self._tray_hint_shown = False
        self.start_hidden = bool(start_minimized)

        self.setWindowTitle("%s · Bili Live Notify" % APP_DISPLAY_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1260, 820)
        self.setMinimumSize(1080, 700)

        self._build_ui()
        self._build_tray()

        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown)

        self._update_sidebar()
        self._update_banner()
        self.navigate("dashboard", refresh=False)
        self._refresh_current()

    # ------------------------------------------------------------ UI 构建
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(216)
        sv = QVBoxLayout(sidebar)
        sv.setContentsMargins(14, 18, 14, 14)
        sv.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(34, 34))
        logo.setFixedSize(36, 36)
        brand.addWidget(logo)
        namecol = QVBoxLayout()
        namecol.setSpacing(0)
        namecol.addWidget(widgets.label(APP_DISPLAY_NAME, "appname"))
        namecol.addWidget(widgets.label("Bili Live Notify", "appsub"))
        brand.addLayout(namecol)
        brand.addStretch(1)
        sv.addLayout(brand)
        sv.addSpacing(18)

        self._nav_defs = [
            ("dashboard", "总览"),
            ("rooms", "直播间"),
            ("bots", "机器人"),
            ("groups", "QQ 群组"),
            ("settings", "设置"),
            ("logs", "运行日志"),
            ("help", "帮助与说明"),
        ]
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_btns = {}
        for i, (key, text) in enumerate(self._nav_defs):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(38)
            b.clicked.connect(lambda checked=False, k=key: self.navigate(k))
            self.nav_group.addButton(b, i)
            self.nav_btns[key] = b
            sv.addWidget(b)

        sv.addStretch(1)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#D9E3F2; background:#D9E3F2; max-height:1px;")
        sv.addWidget(line)
        sv.addSpacing(8)
        self.side_status = QLabel("● 服务未启动")
        self.side_status.setStyleSheet("font-size:12px;font-weight:600;color:#6B7280;")
        self.side_detail = QLabel("")
        self.side_detail.setProperty("role", "hint")
        sv.addWidget(self.side_status)
        sv.addWidget(self.side_detail)
        self.side_version = widgets.label("v%s · Windows 10 / 11" % APP_VERSION, "hint")
        sv.addWidget(self.side_version)
        root.addWidget(sidebar)

        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(26, 18, 26, 10)
        cv.setSpacing(10)
        self.banner = widgets.Banner()
        cv.addWidget(self.banner)
        self.stack = QStackedWidget()
        cv.addWidget(self.stack, 1)
        root.addWidget(content, 1)

        self.pages = {
            "dashboard": DashboardPage(self),
            "rooms": RoomsPage(self),
            "bots": BotsPage(self),
            "groups": GroupsPage(self),
            "settings": SettingsPage(self),
            "logs": LogsPage(self),
            "help": HelpPage(self),
        }
        self.page_order = [k for k, _ in self._nav_defs]
        for k in self.page_order:
            self.stack.addWidget(self.pages[k])

        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().setStyleSheet(
            "QStatusBar { border: none; background: #F3F6FB; color: #6C7A90; font-size: 12px; }")
        self.statusBar().showMessage("就绪")

    def _build_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_DISPLAY_NAME)
        self.tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        self.tray_usable = False
        self.tray_error = 0
        menu = QMenu(self)
        a_show = QAction("显示主窗口", self)
        a_show.triggered.connect(self.show_main)
        menu.addAction(a_show)
        a_check = QAction("立即检测", self)
        a_check.triggered.connect(self._tray_check_now)
        menu.addAction(a_check)
        menu.addSeparator()
        a_quit = QAction("退出", self)
        a_quit.triggered.connect(self.quit_app)
        menu.addAction(a_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        if self.tray_available:
            self.tray.show()
            # isSystemTrayAvailable()/isVisible() 不等于 Shell 真的接受了图标。
            # 用原生 Shell_NotifyIconW 做一次注册探测；失败时绝不隐藏主窗口。
            ok, err = probe_tray_registration(self.winId(), APP_DISPLAY_NAME)
            self.tray_error = int(err)
            self.tray_usable = bool(ok)
            if not ok:
                self.log.warning(
                    "系统托盘图标注册失败（Win32 错误 %s），关闭时不会隐藏到托盘。", err)
                try:
                    self.tray.hide()
                except Exception:
                    pass

    # ------------------------------------------------------------ 导航
    def navigate(self, key, refresh=True):
        if key not in self.pages:
            return
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        for k, b in self.nav_btns.items():
            b.setChecked(k == key)
        self._current_key = key
        if refresh:
            self._refresh_page(page)
        self._update_banner()

    def _refresh_page(self, page=None):
        page = page or self.stack.currentWidget()
        if page is None:
            return
        fn = getattr(page, "refresh", None)
        if callable(fn):
            try:
                fn()
            except Exception as e:
                self.log.exception("刷新页面失败：%s", e)
                self.show_toast("刷新页面失败：%s" % e)

    def _refresh_current(self):
        self._refresh_page(self.stack.currentWidget())

    # ------------------------------------------------------------ 状态/提示
    def _update_sidebar(self):
        try:
            running = self.engine.is_running()
        except Exception:
            running = False
        if running:
            self.side_status.setText("● 服务运行中")
            self.side_status.setStyleSheet("font-size:12px;font-weight:600;color:#0F9D58;")
        else:
            self.side_status.setText("● 服务已停止")
            self.side_status.setStyleSheet("font-size:12px;font-weight:600;color:#B45309;")
        try:
            cfg = self.store.config_copy()
            bots = sum(1 for b in cfg.get("bots", []) if b.get("enabled", True))
            rooms = sum(1 for r in cfg.get("rooms", []) if r.get("enabled", True))
            self.side_detail.setText("机器人 %d · 直播间 %d" % (bots, rooms))
            self.tray.setToolTip("%s\n%s\n机器人 %d · 直播间 %d" % (
                APP_DISPLAY_NAME, "服务运行中" if running else "服务已停止", bots, rooms))
        except Exception:
            self.side_detail.setText("")

    def _update_banner(self):
        try:
            cfg = self.store.config_copy()
            settings = cfg.get("settings", {})
            if models.onboarding_needed(cfg):
                btn = widgets.button("开始引导", "primary")
                btn.clicked.connect(lambda: self.start_onboarding())
                self.banner.show_message(
                    "欢迎使用 %s。先按引导接入官方 QQ 机器人、QQ 群和要监听的 B 站直播间。" % APP_DISPLAY_NAME,
                    [btn])
                return
            if self.store.load_error:
                self.banner.show_message("读取配置时遇到错误（已备份并重置）：%s" % self.store.load_error)
                return
            lt = scheduler.legacy_task_state()
            if lt in ("running", "idle"):
                btn = widgets.button("查看说明", "link")
                btn.clicked.connect(lambda: self.navigate("help"))
                self.banner.show_message(
                    "检测到旧版计划任务 QQBotBiliNotify 仍存在（%s）。如果旧脚本仍在运行，会和新版重复发送，"
                    "建议在「任务计划程序」中禁用它。" % ("运行中" if lt == "running" else "未运行"), [btn])
                return
            self.banner.setVisible(False)
        except Exception as e:
            self.log.exception("更新顶部提示失败：%s", e)

    def _tick(self):
        self._update_sidebar()
        page = self.stack.currentWidget()
        fn = getattr(page, "tick", None)
        if callable(fn):
            try:
                fn()
            except Exception as e:
                self.log.exception("页面定时刷新失败：%s", e)

    def show_toast(self, text, ms=6000):
        try:
            self.statusBar().showMessage(str(text), int(ms))
        except Exception:
            pass

    # ------------------------------------------------------------ 配置变化
    def on_config_changed(self):
        """配置保存后由各对话框/页面调用：重载引擎、刷新当前页与状态。"""
        try:
            self.engine.reload()
            self.engine.start()
        except Exception as e:
            self.log.exception("通知引擎重载失败：%s", e)
            widgets.warn(self, "通知引擎重载失败", str(e))
        self._update_sidebar()
        self._update_banner()
        self._refresh_current()

    # ------------------------------------------------------------ 首次引导
    def start_onboarding(self, force=False, start_step=0):
        if self._onboarding_open:
            return False
        self._onboarding_open = True
        opened = False
        try:
            dlg = OnboardingWizard(self.store, self.engine, main=self, start_step=start_step)
            dlg.setWindowModality(Qt.ApplicationModal)
            dlg.setWindowIcon(app_icon())
            result = dlg.exec()
            opened = True
        except Exception as e:
            self.log.exception("打开引导失败：%s", e)
            widgets.warn(self, "打开引导失败", str(e))
            result = 0
        finally:
            self._onboarding_open = False
            try:
                dlg.deleteLater()
            except Exception:
                pass
        if result:
            self.on_config_changed()
            self.navigate("dashboard")
            self.show_toast("引导完成，通知引擎已启动。")
        elif opened and not force and models.onboarding_needed(self.store.config):
            # 第一次启动即使点「稍后设置」或直接关闭，也只自动弹这一次；
            # 用户以后仍可从「设置 / 帮助」手动重新打开引导。
            self.store.config["onboarding_done"] = True
            self.store.save_config()
            self._update_banner()
        return bool(result)

    # ------------------------------------------------------------ 托盘/退出
    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_main()

    def _tray_check_now(self):
        try:
            self.engine.request_poll()
            self.show_toast("已触发一次检测。")
        except Exception as e:
            self.log.exception("立即检测失败：%s", e)

    def show_main(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _shutdown(self):
        if self._shutdown_done:
            return
        self._shutdown_done = True
        try:
            self.timer.stop()
        except Exception:
            pass
        try:
            self.engine.stop()
        except Exception as ex:
            self.log.exception("停止通知引擎失败：%s", ex)
        try:
            self.tray.hide()
        except Exception:
            pass

    def quit_app(self):
        self._force_quit = True
        self._shutdown()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event):
        if self._force_quit:
            self._shutdown()
            event.accept()
            return
        settings = self.store.config.get("settings", {})
        if settings.get("minimize_to_tray", True) and self.tray_usable:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                try:
                    self.tray.showMessage(APP_DISPLAY_NAME,
                                          "程序仍在后台运行。若在 Windows 11 看不到图标，请点击任务栏右下角 ^，"
                                          "在隐藏的图标中找到蓝色铃铛（可固定到任务栏）；双击可恢复窗口，右键可退出。",
                                          QSystemTrayIcon.Information, 5000)
                except Exception:
                    pass
            return
        if settings.get("minimize_to_tray", True):
            # 托盘不可用：绝不 hide()，给用户明确选择，避免窗口“消失到找不到”。
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Information)
            box.setWindowTitle(APP_DISPLAY_NAME)
            box.setText("系统托盘图标未能创建，程序不会隐藏到托盘。")
            box.setInformativeText(
                "Windows 没有接受本程序的托盘图标（Win32 错误 %s）。\n\n"
                "可以最小化到任务栏继续在后台监听，或退出程序。" % self.tray_error)
            b_min = box.addButton("最小化到任务栏", QMessageBox.AcceptRole)
            b_quit = box.addButton("退出程序", QMessageBox.DestructiveRole)
            box.addButton(QMessageBox.Cancel)
            box.setDefaultButton(b_min)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_quit:
                self._force_quit = True
                self._shutdown()
                event.accept()
                QTimer.singleShot(0, QApplication.instance().quit)
            elif clicked is b_min:
                event.ignore()
                QTimer.singleShot(0, self.showMinimized)
            else:
                event.ignore()
            return
        self._force_quit = True
        self._shutdown()
        event.accept()
        QTimer.singleShot(0, QApplication.instance().quit)
