"""Offline regression checks for scheduling, isolation and delivery."""
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_core as fixtures
from bilinotify.core import bilibili, models, transport, qq
from bilinotify.core.engine import NotificationEngine
from bilinotify.core.storage import Store, DamagedFile
from bilinotify.core.logutil import LogTail


class Delivery(unittest.TestCase):
    def setUp(self):
        self.info = {"live_status": 0}
        self.engine, self.bot, _ = fixtures.EngineTests().make_engine(lambda _: self.info)
        self.cfg = self.engine.config
        self.room = self.cfg["rooms"][0]
        self.state = models.room_state(self.engine.store.state, "r1")

    def queue(self, key="open", session=""):
        self.engine._queue_pending("r1","b1",key,"old","",self.cfg["groups"][0],session=session)

    def test_removed_group_never_retried(self):
        self.queue()
        self.cfg["groups"][0]["enabled"] = False
        self.engine._poll_live(self.room,self.cfg)
        self.assertFalse(self.bot.calls)
        self.assertFalse(self.state["pending"])

    def test_stale_open(self):
        self.queue()
        self.engine._poll_live(self.room,self.cfg)
        self.assertFalse(self.bot.calls)
        self.assertFalse(self.state["pending"])

    def test_old_session(self):
        self.queue(session="previous")
        self.info.update(live_status=1,live_time="new")
        self.engine._poll_live(self.room,self.cfg)
        self.assertFalse(self.bot.calls)
        self.assertFalse(self.state["pending"])

    def test_dynamic_cannot_retry_live(self):
        self.queue()
        self.engine._flush_pending(self.room,self.cfg,dynamic_only=True)
        self.assertFalse(self.bot.calls)
        self.assertEqual(len(self.state["pending"]),1)

    def test_cancel_pending(self):
        self.queue()
        self.assertTrue(self.engine.cancel_pending("r1",self.state["pending"][0]["_pid"]))
        self.assertFalse(self.state["pending"])

    def test_reload_preserves_cache_and_deadline(self):
        self.engine._next_live["r1"]=999
        self.engine._dyn_backoff["r1"]=123456
        self.engine._dyn_clients["r1"]=self.bot
        self.engine.store.config["settings"]["templates"]["open"]="changed"
        self.engine.reload()
        self.assertEqual(self.engine._next_live["r1"],999)
        self.assertIs(self.engine._clients["b1"],self.bot)
        self.assertIs(self.engine._dyn_clients["r1"],self.bot)
        self.assertEqual(self.engine._dyn_backoff["r1"],123456)

    def test_stop_during_fetch(self):
        entered, release = threading.Event(), threading.Event()
        def fetch(_):
            entered.set()
            release.wait(3)
            return {"live_status":1}
        self.engine._room_fetcher=fetch
        self.state["live_status"]=0
        self.cfg["rooms"]= [self.room]
        self.room.update(enable_dynamics=False, enable_videos=False)
        self.engine.start()
        try:
            self.assertTrue(entered.wait(2))
        finally:
            self.engine.stop()
            release.set()
        self.engine._workers["live"].tasks.join()
        self.assertFalse(self.bot.calls)
        self.assertEqual(self.state["live_status"],0)

    def test_one_cover_fetch(self):
        self.info.update(live_status=1,user_cover="https://example.invalid/test")
        self.state["live_status"]=0
        with patch.object(self.engine,"_fetch_image_bytes",return_value=None) as get:
            self.engine._poll_live(self.room,self.cfg)
            get.assert_called_once()
        self.assertEqual(len(self.bot.calls),2)
        self.assertEqual(len(self.engine.store.state["history"]),2)

    def test_known_profile(self):
        with patch.object(bilibili,"_open_json",return_value={"code":0,"data":{"uid":1,"live_status":0}}) as req:
            self.engine._fetch_live(12345)
            self.assertEqual(req.call_count,1)

    def test_invalid_status_is_not_offline(self):
        with patch.object(bilibili,"_open_json",return_value={"code":0,"data":{"uid":1}}):
            with self.assertRaises(bilibili.BiliError):
                self.engine._fetch_live(12345)

    def test_masked_report_and_activity(self):
        from PySide6.QtWidgets import QApplication
        from bilinotify.ui.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            store=Store(d)
            store.config=self.cfg
            store.config["bots"][0]["secret_dpapi"]="dpapi:invalid!"
            engine=NotificationEngine(store)
            win=MainWindow(store,engine)
            try:
                win.show()
                app.processEvents()
                win.navigate("activity")
                page=win.pages["activity"]
                self.assertTrue(win.timer.isActive())
                self.assertEqual(page.bots.rowCount(),2)
                self.assertEqual(page.rooms.rowCount(),2)
                self.assertEqual(engine.health()[1]["b1"],"密钥不可用")
                self.assertNotIn("OPEN1",json.dumps(page.report()))
                win.hide()
                self.assertFalse(win.timer.isActive())
            finally:
                win._force_quit=True
                win._shutdown()
                win.close()

    def test_pooled_response(self):
        import urllib3
        with patch.object(transport._pool,"request",return_value=urllib3.HTTPResponse(
                body=b'{"code":0}',status=200,headers={"Content-Type":"application/json"})), patch(
                "urllib.request.getproxies",return_value={}):
            with patch.object(transport,"_direct",transport.urllib.request.build_opener(
                    transport.urllib.request.ProxyHandler({}), transport.PersistentHTTPS())):
                self.assertEqual(qq.http_json("https://api.bot.qq.com/test"),{"code":0})


class Files(unittest.TestCase):
    def test_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            st=Store(d)
            for i in range(10,14):
                st.config["settings"]["poll_interval"]=i
                st.save_config()
            copies=st.backups(st.config_path)
            self.assertTrue(all(b.exists() for b in copies))
            st.config_path.write_text("broken")
            with self.assertRaises(DamagedFile):
                Store(d)
            Store.restore(st.config_path,copies[0])
            self.assertEqual(Store(d).config["settings"]["poll_interval"],12)
            self.assertEqual(next(Path(d).glob("config.json.broken-*")).read_text(),"broken")

    def test_unchanged_state(self):
        with tempfile.TemporaryDirectory() as d:
            store=Store(d)
            with patch.object(store,"_write_json",wraps=store._write_json) as save:
                store.save_state()
                store.save_state()
                self.assertEqual(save.call_count,1)

    def test_tail_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"app.log"
            tail=LogTail()
            path.write_bytes(b"1\n2\n")
            self.assertEqual(tail.read(path,1),"2\n")
            with path.open("ab") as f:
                f.write(b"3\n")
            self.assertEqual(tail.read(path,1),"3\n")
            path.rename(path.with_suffix(".old"))
            path.write_bytes(b"4\n")
            self.assertEqual(tail.read(path,1),"4\n")
