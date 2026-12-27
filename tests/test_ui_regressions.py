# -*- coding: utf-8 -*-
"""Regression tests for the v1.1.5 onboarding / tray fixes (Qt offscreen)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

from bilinotify.core import models
from bilinotify.core.engine import NotificationEngine
from bilinotify.core.storage import Store
from bilinotify.ui import main_window as mw_mod
from bilinotify.ui.main_window import MainWindow


class _FakeButton:
    def __init__(self, label):
        self.label = label


class FakeMessageBox:
    """只实现 closeEvent 用到的 QMessageBox 子集，始终返回“最小化到任务栏”。"""

    Information = 1
    AcceptRole = 2
    DestructiveRole = 3
    Cancel = 4
    last = None

    def __init__(self, parent=None):
        self.text = ""
        self.buttons = []
        self.clicked = None

    def setIcon(self, *args):
        pass

    def setWindowTitle(self, *args):
        pass

    def setText(self, text):
        self.text = text

    def setInformativeText(self, *args):
        pass

    def addButton(self, text, role=None):
        b = _FakeButton(text if isinstance(text, str) else "cancel")
        self.buttons.append(b)
        return b

    def setDefaultButton(self, b):
        pass

    def exec(self):
        FakeMessageBox.last = self
        self.clicked = self.buttons[0]
        return 0

    def clickedButton(self):
        return self.clicked


class _FakeEvent:
    def __init__(self):
        self.ignored = False
        self.accepted = False

    def ignore(self):
        self.ignored = True

    def accept(self):
        self.accepted = True


class UiRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.windows = []

    def tearDown(self):
        for w in self.windows:
            try:
                w._force_quit = True
                w._shutdown()
                w.close()
                w.deleteLater()
            except Exception:
                pass
        self.app.processEvents()
        self.tmp.cleanup()

    def _window(self):
        with mock.patch.object(mw_mod.scheduler, "legacy_task_state", return_value="missing"):
            win = MainWindow(self.store, NotificationEngine(self.store), start_minimized=False)
        self.windows.append(win)
        return win

    def test_onboarding_done_is_read_from_top_level_not_settings(self):
        cfg = models.default_config()
        self.assertTrue(models.onboarding_needed(cfg))
        # 旧 bug：把 settings 里的值误当成完成标记，导致每次都弹引导。
        cfg["settings"]["onboarding_done"] = True
        self.assertTrue(models.onboarding_needed(cfg))
        cfg["onboarding_done"] = True
        self.assertFalse(models.onboarding_needed(cfg))

        self.store.config = models.normalize_config(cfg)
        win = self._window()
        with mock.patch.object(mw_mod.scheduler, "legacy_task_state", return_value="missing"):
            win._update_banner()
        self.assertTrue(win.banner.isHidden())

        self.store.config["onboarding_done"] = False
        self.store.config["settings"]["onboarding_done"] = True
        with mock.patch.object(mw_mod.scheduler, "legacy_task_state", return_value="missing"):
            win._update_banner()
        self.assertFalse(win.banner.isHidden())

    def test_dismissing_first_wizard_marks_onboarding_done(self):
        win = self._window()
        self.assertFalse(self.store.config.get("onboarding_done", False))
        fake_dialog = mock.MagicMock()
        fake_dialog.exec.return_value = 0  # 点“稍后设置”或直接关闭
        with mock.patch.object(mw_mod, "OnboardingWizard", return_value=fake_dialog) as wizard_cls, \
             mock.patch.object(self.store, "save_config") as save:
            self.assertFalse(win.start_onboarding())
            self.assertTrue(self.store.config.get("onboarding_done"))
            save.assert_called_once()
        # “只有第一次启动自动弹”的条件由这个顶层字段决定。
        self.assertFalse(models.onboarding_needed(self.store.config))
        self.assertEqual(wizard_cls.call_count, 1)

    def test_unusable_tray_never_hides_window_and_offers_taskbar_option(self):
        win = self._window()
        win.tray_usable = False
        win.tray_error = 5
        self.store.config["settings"]["minimize_to_tray"] = True
        ev = _FakeEvent()
        with mock.patch.object(mw_mod, "QMessageBox", FakeMessageBox), \
             mock.patch.object(mw_mod.QTimer, "singleShot") as shot:
            win.closeEvent(ev)
        self.assertTrue(ev.ignored)
        self.assertFalse(ev.accepted)
        self.assertIsNotNone(FakeMessageBox.last)
        self.assertIn("系统托盘图标未能创建", FakeMessageBox.last.text)
        shot.assert_called()  # 选了“最小化到任务栏”
        self.assertTrue(self.store.config["settings"]["minimize_to_tray"])

    def test_failed_tray_probe_marks_tray_unusable(self):
        import bilinotify.ui.main_window as mod
        with mock.patch.object(mod.QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), \
             mock.patch.object(mod, "probe_tray_registration", return_value=(False, 5)) as probe:
            win = self._window()
        self.assertFalse(win.tray_usable)
        self.assertEqual(win.tray_error, 5)
        probe.assert_called_once()

    def test_checkbox_indicator_draws_box_and_tick(self):
        """不勾选的框也可见；勾选后填成主题蓝并画白勾。"""
        from PySide6.QtWidgets import QCheckBox
        from bilinotify.ui import theme

        theme.apply_theme(self.app)
        cb = QCheckBox("测试选项")
        cb.resize(140, 30)
        cb.show()
        self.app.processEvents()

        def indicator_pixels(image):
            return [image.pixelColor(x, y)
                    for y in range(image.height())
                    for x in range(min(24, image.width()))]

        unchecked = indicator_pixels(cb.grab().toImage())
        self.assertGreater(sum(1 for c in unchecked if c.red() < 200 and c.blue() < 230), 10)

        cb.setChecked(True)
        self.app.processEvents()
        checked = indicator_pixels(cb.grab().toImage())
        self.assertGreater(sum(1 for c in checked
                               if c.blue() > 200 and c.red() < 120), 10)
        cb.close()

    def test_run_async_task_kept_alive_through_callback(self):
        """后台任务未被保存返回值也不能被 GC；否则自动检测会一直卡住。"""
        import gc
        from PySide6.QtCore import QEventLoop, QTimer
        from bilinotify.ui.workers import run_async

        results = []
        loop = QEventLoop()

        def on_done(value):
            results.append(value)
            if len(results) >= 5:
                loop.quit()

        for i in range(5):
            run_async(lambda i=i: i, on_done,
                      lambda exc: (self.fail("后台任务失败：%r" % exc), loop.quit()))
        gc.collect()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()
        self.assertEqual(sorted(results), [0, 1, 2, 3, 4])

    def test_long_uid_query_and_save_roundtrip(self):
        """B 站 UID 超过 32 位 int 时不能触发 OverflowError，保存值必须精确。"""
        from bilinotify.ui.dialogs import RoomDialog

        big_uid = 3493272820349794
        bot = self.store.make_bot("测试机器人", "123456", "1234567890", "test-secret")
        self.store.config["bots"].append(bot)
        self.store.save_config()
        dlg = RoomDialog(self.store, None)

        dlg._query_ok({"room_id": 12345, "uid": big_uid, "up_name": "测试 UP",
                       "live_status": 0, "title": "测试标题"})
        self.assertEqual(dlg.dyn_uid.text(), str(big_uid))
        dlg._on_save()
        self.assertTrue(dlg.result_room_id)

        self.assertEqual(len(self.store.config["rooms"]), 1)
        room = self.store.config["rooms"][0]
        self.assertEqual(room["uid"], big_uid)
        self.assertEqual(room["dynamic_uid"], big_uid)
        with open(os.path.join(self.tmp.name, "config.json"), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["rooms"][0]["dynamic_uid"], big_uid)
        dlg.deleteLater()

    def test_long_uid_room_list_is_readable_and_tooltip_has_full_values(self):
        """直播间列表不能再把两段长 UID 硬塞进窄列导致截断。"""
        from PySide6.QtWidgets import QLabel

        big_uid = 3493272820349794
        bot = self.store.make_bot("测试机器人", "123456", "1234567890", "test-secret")
        self.store.config["bots"].append(bot)
        self.store.config["rooms"].append({
            "id": "room_long_uid", "room_id": 12345, "uid": big_uid,
            "dynamic_uid": big_uid, "up_name": "测试 UP", "bot_id": bot["id"],
            "all_groups": True, "group_ids": [], "enabled": True,
            "enable_live": True, "enable_dynamics": True, "enable_videos": True,
            "at_all": {"open": None, "dynamic": None, "video": None},
        })
        self.store.save_all()
        win = self._window()
        win.navigate("rooms")
        self.app.processEvents()
        labels = win.pages["rooms"].findChildren(QLabel)
        matches = [lb for lb in labels if lb.text() == "UID %s" % big_uid]
        self.assertEqual(len(matches), 1)
        self.assertIn(str(big_uid), matches[0].toolTip())
        self.assertIn("动态 UID", matches[0].toolTip())
        self.assertFalse(any("动态 UID %s" % big_uid in lb.text() for lb in labels))


if __name__ == "__main__":
    unittest.main(verbosity=2)
