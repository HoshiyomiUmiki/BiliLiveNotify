# -*- coding: utf-8 -*-
"""BiliLiveNotify 桌面程序入口。"""
import argparse
import ctypes
import logging
import os
import sys

from bilinotify import APP_DISPLAY_NAME, APP_NAME, APP_VERSION
from bilinotify.core.logutil import get_logger, setup_logging
from bilinotify.core.models import onboarding_needed
from bilinotify.core.paths import app_data_dir
from bilinotify.core.storage import Store
from bilinotify.core.engine import NotificationEngine

LOG_PATH = ""


def _install_excepthook():
    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logging.getLogger("bilinotify").error(
            "未捕获异常", exc_info=(exc_type, exc, tb))
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon
            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None, "程序遇到错误",
                    "发生了未处理的错误：\n%s\n\n详细信息已写入日志：\n%s" % (exc, LOG_PATH or "app.log"))
        except Exception:
            pass
    sys.excepthook = _hook


def main(argv=None):
    global LOG_PATH
    parser = argparse.ArgumentParser(description="B站直播 / 动态 -> QQ 官方机器人通知")
    parser.add_argument("--minimized", action="store_true", help="启动后最小化到系统托盘（开机自启使用）")
    parser.add_argument("--data-dir", default="", help="自定义数据目录（默认 %%APPDATA%%\\BiliLiveNotify；不可写时自动改用程序旁的 BiliLiveNotifyData）")
    parser.add_argument("--no-onboarding", action="store_true", help="不自动弹出首次引导（用于测试）")
    parser.add_argument("--debug", action="store_true", help="输出调试日志")
    parser.add_argument("--version", action="store_true", help="显示版本并退出")
    args = parser.parse_args(argv)

    if args.version:
        print("%s %s" % (APP_NAME, APP_VERSION))
        return 0

    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BiliLiveNotify.App")
        except Exception:
            pass

    from bilinotify.core import paths
    if args.data_dir:
        os.environ["BILILIVE_NOTIFY_DATA"] = os.path.abspath(args.data_dir)
    try:
        data_dir = app_data_dir()
    except Exception as exc:
        message = "无法创建或写入程序数据目录：\n%s" % exc
        if os.name == "nt":
            try:
                ctypes.windll.user32.MessageBoxW(0, message, APP_DISPLAY_NAME, 0x10)
            except Exception:
                pass
        print(message, file=sys.stderr)
        return 1
    os.makedirs(data_dir, exist_ok=True)
    LOG_PATH = setup_logging(str(data_dir), logging.DEBUG if args.debug else logging.INFO)
    log = get_logger("bilinotify.app")
    log.info("程序启动 version=%s data_dir=%s frozen=%s", APP_VERSION, data_dir, getattr(sys, "frozen", False))
    _install_excepthook()

    from PySide6.QtCore import QLockFile, QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    from bilinotify.core import scheduler
    from bilinotify.ui.icon import app_icon
    from bilinotify.ui.main_window import MainWindow
    from bilinotify.ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)

    lock = QLockFile(os.path.join(str(data_dir), "app.lock"))
    if not lock.tryLock(200):
        QMessageBox.information(None, APP_DISPLAY_NAME,
                                "程序已经在运行。\n请从系统托盘或任务栏切换到已打开的窗口。")
        return 0

    try:
        store = Store(data_dir)
        if store.load_error:
            log.warning("配置读取问题：%s", store.load_error)
        engine = NotificationEngine(store)
        win = MainWindow(store, engine, log_path=LOG_PATH, start_minimized=args.minimized)

        settings = store.config.get("settings", {})
        # onboarding_done 是配置的顶层字段（由 OnboardingWizard._finish 写入），
        # 不在 settings 里。此前读 settings 会导致每次启动都重新弹引导。
        onboard_needed = onboarding_needed(store.config)
        start_hidden = bool(args.minimized and settings.get("start_minimized", True)) and not onboard_needed
        if start_hidden and not win.tray_usable:
            log.warning("系统托盘不可用（Win32 错误 %s），--minimized 启动改为最小化到任务栏。",
                        win.tray_error)
            win.start_hidden = False
            win.showMinimized()
        else:
            win.start_hidden = start_hidden
            if not start_hidden:
                win.show()
            else:
                QTimer.singleShot(500, lambda: win.tray.showMessage(
                    APP_DISPLAY_NAME,
                    "已最小化到系统托盘，后台继续监听直播与动态。"
                    "若看不到图标，请点击任务栏右下角 ^，在隐藏的图标中找到蓝色铃铛（可固定到任务栏）。",
                    QSystemTrayIcon.Information, 5000))

        engine.start()
        if onboard_needed and not args.no_onboarding:
            QTimer.singleShot(350, win.start_onboarding)

        app.aboutToQuit.connect(lock.unlock)
        return app.exec()
    except Exception as ex:
        log.exception("启动失败")
        try:
            QMessageBox.critical(None, "启动失败",
                                 "程序启动失败：\n%s\n\n详细日志：\n%s" % (ex, LOG_PATH))
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
