import json
import os
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

import test_core
from bilinotify.core import support, scheduler, transport, screenshot, browser, paths, models
from bilinotify.core.engine import NotificationEngine
from bilinotify.core.storage import Store


class Portable(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.store = Store(self.root)

    def test_transfer(self):
        cfg = test_core.make_cfg()
        cfg["settings"]["dynamics"]["bili_cookie"] = "hidden-cookie"
        cfg["bots"][0]["secret_dpapi"] = "sensitive"
        cfg["settings"]["browser"]["path"] = "sensitive"
        p = self.root / "测试 迁移.blnbackup"
        p.write_text(json.dumps(support.transfer_data(cfg)), encoding="utf8")
        for s in ("hidden-cookie","sensitive","_secret"):
            self.assertNotIn(s,p.read_text())
        self.store.save_all()
        restored=support.load_transfer(p)
        support.import_transfer(self.store,restored)
        loaded=Store(self.root)
        self.assertEqual(len(support.missing_keys(loaded)),2)
        self.assertEqual(loaded.config["groups"][0]["openid"],"OPEN1")
        self.assertEqual(loaded.config["rooms"][0]["room_id"],12345)
        self.assertTrue(list(self.root.glob("config.json.before-*")))
        self.assertEqual(loaded.state["rooms"],{})

    def test_key_recovery(self):
        self.store.config=test_core.make_cfg()
        bot=self.store.config["bots"][0]
        bot["secret_dpapi"]="dpapi:invalid!"
        self.assertIn(bot,support.missing_keys(self.store))
        with patch.object(support.QQClient,"verify",return_value={"id":"ok"}):
            support.verify_key(bot,"demo")
        support.replace_key(self.store,bot,"demo")
        self.assertTrue(bot["secret_dpapi"].startswith("dpapi:"))
        self.assertEqual(self.store.bot_secret(bot),"demo")

    def test_bad_backup(self):
        p=self.root/"bad.blnbackup"
        p.write_text("{}")
        with self.assertRaises(ValueError):
            support.load_transfer(p)

    def test_autostart_ownership(self):
        self.assertTrue(scheduler._ours(scheduler.app_launch_command()))
        self.assertFalse(scheduler._ours('"C:\\other\\BiliLiveNotify.exe" --minimized'))
        self.assertNotEqual(scheduler.run_name("程序 A"),scheduler.run_name("程序 B"))

    def test_rename_startup(self):
        self._check_rename("BiliLiveNotify.exe", scheduler.LEGACY_NAME)
        self._check_rename("Yomihoshi-Fairy.exe", scheduler.PRIOR)

    def _check_rename(self, filename, prefix):
        old = self.root / filename
        new = self.root / "海月Fairy.exe"
        new.touch()
        legacy = scheduler.run_name(old, prefix)
        values = {legacy: f'"{old}" --minimized', scheduler.LEGACY_NAME: "other"}
        with patch.object(scheduler, "_read", side_effect=lambda key: values.get(key,"")), \
                patch.object(scheduler, "winreg") as reg:
            reg.SetValueEx.side_effect = lambda _,key,a,b,value: values.update({key:value})
            reg.DeleteValue.side_effect = lambda _,key: values.pop(key)
            self.assertTrue(scheduler.migrate_startup(old,new))
            self.assertEqual(values, {scheduler.run_name(new): f'"{new}" --minimized',
                                      scheduler.LEGACY_NAME:"other"})
            self.assertFalse(scheduler.migrate_startup(old,new))

    def test_proxy(self):
        try:
            transport.reset("direct")
            with patch.object(transport._standard,"open") as direct:
                transport.open_other("https://example.invalid",timeout=1)
                direct.assert_called_once()
        finally:
            transport.reset("system")
        self.assertFalse(transport.direct)

    def test_dns(self):
        with patch.object(transport,"open_other",side_effect=socket.gaierror()):
            self.assertIn("DNS",support.probe("https://example.invalid")[0])

    def test_clock(self):
        with patch.object(support,"probe",return_value=("OK",-300)):
            self.assertIn("同步",support.network_report()["时钟"])

    def test_reconnect(self):
        eng=NotificationEngine(test_core.DummyStore(test_core.make_cfg()))
        eng._dyn_backoff["r1"]=12345
        eng.offline=True
        eng._dyn_clients["r1"]=object()
        eng.reconnect()
        self.assertEqual(eng._next_live["r1"],0)
        self.assertEqual(eng._next_dyn["r1"],0)
        self.assertFalse(eng.offline)
        self.assertEqual(eng._dyn_backoff["r1"],12345)
        self.assertFalse(eng._dyn_clients)
        self.assertEqual(eng.config["settings"]["poll_interval"],10)

    def test_browser_failover(self):
        a,b=[{"path":str(self.root/name),"name":name,"provider":"edge"} for name in ("A","B")]
        for item in (a,b):
            Path(item["path"]).touch()
        with patch.object(browser,"detect_browsers",return_value=[a,b]), patch.object(
                screenshot,"_render",side_effect=[browser.BrowserError("failed"),("ok","tmp")]) as render:
            self.assertEqual(screenshot.render_dynamic_card({},a),("ok","tmp"))
            self.assertEqual(render.call_count,2)
            self.assertEqual(next(screenshot.candidates(a)),b)

    def test_locked_config(self):
        self.store.save_config()
        first=self.store.config_path.read_bytes()
        self.store.config["settings"]["poll_interval"]=25
        with patch.object(os,"replace",side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.store.save_config()
        self.assertEqual(first,self.store.config_path.read_bytes())

    def test_low_disk(self):
        with patch.object(paths.shutil,"disk_usage",return_value=Mock(free=99)):
            with self.assertRaises(OSError):
                paths.app_data_dir()

    def test_chinese_paths(self):
        folder=self.root/("中文 & (测试) "*6)/("长目录 "*12)/("子目录 "*12)
        folder=Path(str(folder).replace(" /","/").replace(" "+os.sep,os.sep).strip())
        store=Store(folder)
        store.save_all()
        self.assertEqual(Store(folder).config["settings"]["poll_interval"],10)

    def test_tray_recovery(self):
        from PySide6.QtWidgets import QApplication
        from bilinotify.ui import main_window as mw
        app=QApplication.instance() or QApplication([])
        w=mw.MainWindow(self.store,NotificationEngine(self.store))
        try:
            with patch.object(mw.QSystemTrayIcon,"isSystemTrayAvailable",return_value=True), patch.object(
                    mw,"probe_tray_registration",return_value=(True,0)):
                w._restore_tray()
                self.assertTrue(w.tray_usable)
            w.navigate("environment")
            self.assertGreater(w.pages["environment"].table.rowCount(),5)
            self.store.config["rooms"] = test_core.make_cfg()["rooms"]
            with patch.object(w.engine,"is_running",return_value=True), patch.object(
                    mw,"run_async",side_effect=lambda fn,done,err: done(False)):
                w._resume()
                self.assertTrue(w.engine.offline)
            with patch.object(w.engine,"is_running",return_value=True), patch.object(
                    mw,"run_async",side_effect=lambda fn,done,err: done(True)):
                w._resume()
                self.assertFalse(w.engine.offline)
        finally:
            w.quit_app()
