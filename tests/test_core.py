# -*- coding: utf-8 -*-
"""Headless regression tests for the GUI app's non-Qt core."""
import copy
import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bilinotify.core import bilibili, browser, engine as engine_mod, legacy, models, paths, qq, scheduler
from bilinotify.core.engine import NotificationEngine
from bilinotify.core.qq import QQClient, QQError, QQHTTPError, TransientError


class FakeLog:
    def info(self, *a, **k): pass
    def warning(self, *a, **k): pass
    def error(self, *a, **k): pass
    def exception(self, *a, **k): pass
    def debug(self, *a, **k): pass


class DummyStore:
    def __init__(self, cfg):
        self.config = copy.deepcopy(cfg)
        self.state = {"version": 1, "rooms": {}}
        self._lock = threading.RLock()
        self.saved = 0

    def bot_secret(self, bot):
        return bot.get("_secret", "secret")

    def save_state(self):
        self.saved += 1

    def save_config(self):
        pass


class FakeClient:
    def __init__(self, bot_id):
        self.bot_id = bot_id
        self.calls = []
        self.uploads = []
        self.deleted_media = []
        self.fail_cover = set()
        self.fail_text = set()
        self.fail_image = set()
        self.fail_markdown = set()

    def send_text(self, openid, content):
        if openid in self.fail_text:
            raise TransientError("text dns")
        self.calls.append(("text", openid, content))
        return {"id": "t"}

    def send_cover(self, openid, image_url):
        if openid in self.fail_cover:
            raise TransientError("cover dns")
        self.calls.append(("cover", openid, image_url))
        return {"id": "c"}

    def send_image_data(self, openid, data, filename):
        if openid in self.fail_image:
            raise TransientError("image dns")
        self.calls.append(("image", openid, filename))
        return {"id": "i"}

    def send_markdown(self, openid, content):
        if openid in self.fail_markdown:
            raise TransientError("markdown dns")
        self.calls.append(("markdown", openid, content))
        return {"id": "m"}

    def upload_media_image(self, data, filename="image.png", content_type=None):
        self.uploads.append((filename, data))
        return {"image_id": "img-%d" % len(self.uploads),
                "url": "qqbot-media://image/v1/img-%d" % len(self.uploads),
                "ttl": 90}

    def delete_media_image(self, image_id):
        self.deleted_media.append(image_id)
        return True


def make_cfg():
    cfg = models.default_config()
    cfg["settings"]["combine_media_text"] = True
    cfg["settings"]["send_cover"] = True
    cfg["settings"]["dynamics"]["screenshot"] = False
    cfg["bots"] = [
        {"id": "b1", "name": "BotA", "owner_qq": "111", "appid": "1001",
         "secret_dpapi": "x", "enabled": True, "_secret": "sa"},
        {"id": "b2", "name": "BotB", "owner_qq": "222", "appid": "1002",
         "secret_dpapi": "x", "enabled": True, "_secret": "sb"},
    ]
    cfg["groups"] = [
        {"id": "g1", "name": "A群1", "openid": "OPEN1", "bot_id": "b1", "enabled": True},
        {"id": "g2", "name": "A群2", "openid": "OPEN2", "bot_id": "b1", "enabled": True},
        {"id": "g3", "name": "B群1", "openid": "OPEN3", "bot_id": "b2", "enabled": True},
    ]
    cfg["rooms"] = [
        {"id": "r1", "room_id": 12345, "uid": 123456, "up_name": "UP-A", "bot_id": "b1",
         "all_groups": True, "group_ids": [], "enable_live": True,
         "enable_dynamics": True, "enabled": True, "dynamic_uid": 123456},
        {"id": "r2", "room_id": 22312, "uid": 605794, "up_name": "UP-B", "bot_id": "b2",
         "all_groups": True, "group_ids": [], "enable_live": True,
         "enable_dynamics": False, "enabled": True, "dynamic_uid": 0},
    ]
    return cfg


def room_of(engine, rid):
    return models.room_by_id(engine.config, rid)


def dynamic_item(did, pub_ts, typ="DYNAMIC_TYPE_DRAW",
                 major_type="MAJOR_TYPE_DRAW", image=True):
    major = {"type": major_type}
    if image:
        major["draw"] = {"items": [{"src": "//i0.hdslb.com/bfs/new.jpg"}]}
    return {
        "id_str": str(did),
        "type": typ,
        "modules": {
            "module_author": {"name": "UP-A", "face": "//i0.hdslb.com/face.jpg",
                              "pub_ts": pub_ts, "pub_time": "2026-12-26 12:00:00"},
            "module_dynamic": {"desc": {"text": "new post " + str(did)}, "major": major},
        },
    }


def video_item(did, pub_ts, title="新视频标题"):
    return {
        "id_str": str(did),
        "type": "DYNAMIC_TYPE_AV",
        "modules": {
            "module_author": {"name": "UP-A", "face": "//i0.hdslb.com/face.jpg",
                              "pub_ts": pub_ts, "pub_time": "2026-12-26 12:00:00"},
            "module_dynamic": {
                "desc": {"text": ""},
                "major": {
                    "type": "MAJOR_TYPE_ARCHIVE",
                    "archive": {
                        "cover": "//i0.hdslb.com/bfs/video_cover.jpg",
                        "title": title,
                        "jump_url": "https://www.bilibili.com/video/BV1xx",
                    },
                },
            },
        },
    }


class ModelsTests(unittest.TestCase):
    def test_default_config_is_valid_and_template_validation(self):
        cfg = make_cfg()
        self.assertEqual(models.validate_config(cfg), [])
        self.assertEqual(models.validate_template(
            "open", "【开播】{name} {title} {room_id}"), "")
        self.assertIn("未知占位符", models.validate_template("open", "{bogus}"))
        self.assertEqual(models.validate_template("close", "{name}"), "")

    def test_target_groups_are_filtered_by_bot_and_room_scope(self):
        cfg = make_cfg()
        room = models.room_by_id(cfg, "r1")
        self.assertEqual([g["id"] for g in models.target_groups(cfg, room)], ["g1", "g2"])
        room2 = models.room_by_id(cfg, "r2")
        self.assertEqual([g["id"] for g in models.target_groups(cfg, room2)], ["g3"])
        room["all_groups"] = False
        room["group_ids"] = ["g2", "g3"]          # g3 does not belong to b1
        self.assertEqual([g["id"] for g in models.target_groups(cfg, room)], ["g2"])

    def test_validation_rejects_cross_bot_group_and_duplicate_room(self):
        cfg = make_cfg()
        r = models.room_by_id(cfg, "r1")
        r["all_groups"] = False
        r["group_ids"] = ["g1", "g2", "g3"]
        errs = models.validate_config(cfg)
        self.assertTrue(any("不属于负责机器人" in e for e in errs), errs)
        cfg = make_cfg()
        cfg["rooms"][1]["room_id"] = 12345
        self.assertTrue(any("重复" in e for e in models.validate_config(cfg)))

    def test_template_roundtrip_and_dynamic_text(self):
        d = {"name": "UP", "action": "发布了新动态", "link": "https://t.bilibili.com/1",
             "id": "1", "title": "标题", "text": "内容", "type": "DYNAMIC_TYPE_DRAW"}
        out = bilibili.dynamic_text(d, models.DEFAULT_TEMPLATES["dynamic"])
        self.assertIn("UP", out)
        self.assertIn("https://t.bilibili.com/1", out)
        self.assertIn("标题", out)
        v = {"name": "UP", "action": "发布了新视频", "link": "https://t.bilibili.com/1",
             "id": "1", "title": "视频标题", "text": "",
             "jump_url": "https://www.bilibili.com/video/BV1xx",
             "type": "DYNAMIC_TYPE_AV"}
        self.assertTrue(bilibili.is_video_dynamic(v))
        self.assertFalse(bilibili.is_video_dynamic(d))
        vout = bilibili.video_text(v, models.DEFAULT_TEMPLATES["video"])
        self.assertIn("【新视频提醒】", vout)
        self.assertIn("视频标题", vout)
        self.assertIn("https://www.bilibili.com/video/BV1xx", vout)
        self.assertEqual(vout.count("视频地址"), 1)

    def test_at_all_defaults_and_room_override(self):
        cfg = models.default_config()
        self.assertEqual(cfg["settings"]["at_all"],
                         {"open": False, "dynamic": False, "video": False})
        room = cfg["rooms"] if cfg.get("rooms") else None
        s = cfg["settings"]
        r = {"at_all": {"open": None, "dynamic": None, "video": None}}
        self.assertFalse(models.effective_at_all(s, r, "open"))
        s["at_all"]["open"] = True
        self.assertTrue(models.effective_at_all(s, r, "open"))
        r["at_all"]["open"] = False
        self.assertFalse(models.effective_at_all(s, r, "open"))
        r["at_all"]["open"] = True
        self.assertTrue(models.effective_at_all(s, r, "open"))
        self.assertIn("at_all_usage", models.normalize_state({}))

    def test_markdown_safety_escapes_user_text_and_strips_raw_at_all(self):
        from bilinotify.core.textsafe import escape_markdown, safe_format, strip_at_all

        d = {
            "name": "UP_[x]", "action": "发布了新动态",
            "link": "https://t.bilibili.com/1", "id": "1",
            "title": "**标题**", "text": "**加粗** <qqbot-at-everyone />",
            "type": "DYNAMIC_TYPE_FORWARD",
        }
        out = bilibili.dynamic_text(d, models.DEFAULT_TEMPLATES["dynamic"])
        self.assertIn("UP\\_\\[x\\]", out)
        self.assertIn("\\*\\*标题\\*\\*", out)
        self.assertNotIn("**标题**", out)
        self.assertNotIn("<qqbot-at-everyone />", out)
        self.assertIn("https://t.bilibili.com/1", out)
        self.assertEqual(strip_at_all("a <QQBOT-AT-EVERYONE/> b"), "a  b")
        self.assertEqual(safe_format("{name} {link}",
                                     {"name": "x_y", "link": "https://e/x?a=1&b=2"}),
                         "x\\_y https://e/x?a=1&b=2")
        self.assertEqual(escape_markdown("a<b>c"), "a＜b＞c")


class QQTests(unittest.TestCase):
    def test_two_bots_use_isolated_tokens_and_headers(self):
        calls = []

        def fake(url, method="GET", body=None, token=None, appid=None,
                 timeout=20, extra_headers=None):
            calls.append({"url": url, "method": method, "body": body,
                          "token": token, "appid": appid})
            if url == qq.TOKEN_URL:
                return {"access_token": "tok-" + body["appId"], "expires_in": 7200}
            if url.endswith("/files"):
                return {"file_info": "FILE"}
            return {"id": "msg-ok"}

        with mock.patch.object(qq, "http_json", side_effect=fake):
            c1 = QQClient("b1", "1001", "s1")
            c2 = QQClient("b2", "1002", "s2")
            c1.send_text("OPEN1", "hello")
            c2.send_text("OPEN3", "yo")
            c1.send_cover("OPEN1", "https://example.com/a.png")
        token_calls = [c for c in calls if c["url"] == qq.TOKEN_URL]
        self.assertEqual([c["body"]["appId"] for c in token_calls], ["1001", "1002"])
        msg1 = [c for c in calls if c["url"].endswith("/v2/groups/OPEN1/messages")][0]
        msg2 = [c for c in calls if c["url"].endswith("/v2/groups/OPEN3/messages")][0]
        self.assertEqual(msg1["token"], "tok-1001")
        self.assertEqual(msg1["appid"], "1001")
        self.assertEqual(msg2["token"], "tok-1002")
        self.assertEqual(msg2["appid"], "1002")
        self.assertEqual(msg2["body"]["content"], "yo")
        media = [c for c in calls if c["url"].endswith("/messages") and c["body"].get("msg_type") == 7][0]
        self.assertNotIn("content", media["body"])
        self.assertEqual(media["body"]["media"]["file_info"], "FILE")
        self.assertIn("msg_seq", media["body"])

    def test_retry_only_for_transient_and_friendly_hint(self):
        attempts = {"n": 0}

        def flaky():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TransientError("dns")
            return "ok"

        with mock.patch.object(qq.time, "sleep", return_value=None) as sl:
            self.assertEqual(qq.retry_qq("test", flaky, attempts=3, delay=0.01), "ok")
            self.assertEqual(attempts["n"], 3)
            self.assertEqual(sl.call_count, 2)

        def permanent():
            raise QQHTTPError(400, "u", "", code=40034105, message="主动消息失败, 无权限")

        with mock.patch.object(qq.time, "sleep", return_value=None):
            with self.assertRaises(QQHTTPError):
                qq.retry_qq("test", permanent, attempts=3, delay=0.01)
        hint = qq.friendly_hint(QQHTTPError(400, "u", "", code=40034105,
                                             message="主动消息失败, 无权限"))
        self.assertIn("主动在群聊内发言", hint)

    def test_retryable_http_statuses_are_transient(self):
        self.assertTrue(issubclass(qq.TransientHTTPError, qq.QQHTTPError))
        self.assertTrue(issubclass(qq.TransientHTTPError, TransientError))
        for status in (408, 425, 429, 500, 502, 503, 504):
            with mock.patch.object(
                    qq.urllib.request, "urlopen",
                    side_effect=urllib.error.HTTPError(
                        "https://x", status, "busy", None, io.BytesIO(b"{}"))):
                with self.assertRaises(qq.TransientHTTPError):
                    qq.http_json("https://x")
        for status in (400, 403, 404):
            with mock.patch.object(
                    qq.urllib.request, "urlopen",
                    side_effect=urllib.error.HTTPError(
                        "https://x", status, "bad", None, io.BytesIO(b"{}"))):
                with self.assertRaises(qq.QQHTTPError) as cm:
                    qq.http_json("https://x")
                self.assertNotIsInstance(cm.exception, TransientError)

        attempts = {"n": 0}

        def flaky():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise qq.TransientHTTPError(503, "https://x", "busy")
            return "ok"

        with mock.patch.object(qq.time, "sleep", return_value=None):
            self.assertEqual(qq.retry_qq("http503", flaky, attempts=3, delay=0), "ok")
        self.assertEqual(attempts["n"], 3)

    def test_markdown_and_media_upload_flow(self):
        calls = []
        png = b"\x89PNG\r\n\x1a\n" + b"x" * 32
        md5 = hashlib.md5(png).hexdigest()

        def fake(url, method="GET", body=None, token=None, appid=None,
                 timeout=20, extra_headers=None):
            calls.append({"url": url, "method": method, "body": body})
            if url == qq.TOKEN_URL:
                return {"access_token": "tok", "expires_in": 7200}
            if url.endswith("/media-images/prepare"):
                return {"upload_id": "up1", "presigned_url": "https://upload.example/x"}
            if url.endswith("/media-images/complete"):
                return {"image_id": "im1", "url": "qqbot-media://image/v1/im1", "ttl": 90}
            if url.endswith("/messages"):
                return {"id": "m"}
            if url.endswith("/delete"):
                return {}
            raise AssertionError("unexpected URL " + url)

        with mock.patch.object(qq, "http_json", side_effect=fake), \
                mock.patch.object(qq.QQClient, "_media_put", return_value=md5) as put:
            c = QQClient("b1", "1001", "s1")
            c.token()
            res = c.upload_media_image(png, "wrong.jpg")
            self.assertEqual(res["image_id"], "im1")
            c.send_markdown("OPEN1", "![a](qqbot-media://image/v1/im1)\n<x>")
            c.delete_media_image("im1")
            put.assert_called_once_with("https://upload.example/x", png, "image/png")
        prep = [x for x in calls if x["url"].endswith("/media-images/prepare")][0]
        self.assertEqual(prep["body"]["file_name"], "wrong.png")
        self.assertEqual(prep["body"]["content_type"], "image/png")
        self.assertEqual(prep["body"]["md5"], md5)
        self.assertEqual(prep["body"]["file_size"], len(png))
        comp = [x for x in calls if x["url"].endswith("/media-images/complete")][0]
        self.assertEqual(comp["body"], {"upload_id": "up1", "md5": md5})
        msg = [x for x in calls if x["url"].endswith("/messages")][0]
        self.assertEqual(msg["body"]["msg_type"], 2)
        self.assertIn("markdown", msg["body"])
        self.assertNotIn("content", msg["body"])
        dele = [x for x in calls if x["url"].endswith("/delete")][0]
        self.assertEqual(dele["method"], "DELETE")
        self.assertEqual(qq.detect_image_type(png), "image/png")
        self.assertIsNone(qq.detect_image_type(b"not an image"))


class EngineTests(unittest.TestCase):
    def make_engine(self, fetch):
        cfg = make_cfg()
        store = DummyStore(cfg)
        eng = NotificationEngine(store, room_fetcher=fetch, logger=FakeLog())
        eng._fetch_image_bytes = lambda *a, **k: None
        fake1, fake2 = FakeClient("b1"), FakeClient("b2")
        eng._clients = {"b1": fake1, "b2": fake2}
        return eng, fake1, fake2

    def test_live_transitions_route_to_assigned_bot_only(self):
        info = {"12345": {"live_status": 0, "title": "", "user_cover": ""},
                "22312": {"live_status": 0, "title": "", "user_cover": ""}}
        eng, f1, f2 = self.make_engine(lambda rid: info[str(rid)])
        cfg = eng.config
        r1, r2 = room_of(eng, "r1"), room_of(eng, "r2")

        # First poll only establishes the baseline: no notification.
        eng._poll_live(r1, cfg)
        self.assertEqual(f1.calls, [])
        self.assertEqual(f1.calls + f2.calls, [])
        self.assertEqual(eng.store.state["rooms"]["r1"]["live_status"], 0)

        # Offline -> live: one combined image+text Markdown message per group, via bot1 only.
        info["12345"].update(live_status=1, title="开播标题", user_cover="https://i/cover.jpg",
                             live_time="2026-12-26 12:00:00")
        eng._poll_live(r1, cfg)
        mds = [c for c in f1.calls if c[0] == "markdown"]
        self.assertEqual([c[1] for c in mds], ["OPEN1", "OPEN2"])
        for _, _, content in mds:
            self.assertTrue(content.startswith("![B站直播通知"))
            self.assertIn("【开播提醒】UP-A 开播啦~", content)
        self.assertEqual(f2.calls, [])
        self.assertIn("开播标题", mds[0][2])
        self.assertIn("https://live.bilibili.com/12345", mds[0][2])
        self.assertEqual(eng.store.state["rooms"]["r1"]["live_status"], 1)
        self.assertEqual(eng.store.state["rooms"]["r1"]["started_at"], "2026-12-26 12:00:00")

        # A repeat poll while still live sends nothing.
        n = len(f1.calls)
        eng._poll_live(r1, cfg)
        self.assertEqual(len(f1.calls), n)

        # Offline: close text goes to the same bot's groups only.
        info["12345"].update(live_status=0)
        eng._poll_live(r1, cfg)
        texts = [c for c in f1.calls[n:] if c[0] == "text"]
        self.assertEqual([c[1] for c in texts], ["OPEN1", "OPEN2"])
        self.assertIn("【下播提醒】UP-A 下播啦", texts[0][2])
        self.assertEqual(eng.store.state["rooms"]["r1"]["live_status"], 0)
        self.assertEqual(f2.calls, [])

        # The second room is owned by bot2; its notifications never use bot1's groups.
        eng._poll_live(r2, cfg)        # baseline (offline)
        info["22312"].update(live_status=1, title="B 开播", user_cover="https://i/b.jpg")
        eng._poll_live(r2, cfg)        # transition
        self.assertEqual([c[1] for c in f2.calls], ["OPEN3"])
        self.assertNotIn("OPEN1", [c[1] for c in f2.calls])
        self.assertEqual(eng.store.state["rooms"]["r2"]["live_status"], 1)

    def test_partial_failure_queues_pending_and_flushes(self):
        info = {"12345": {"live_status": 0, "title": "", "user_cover": ""}}
        eng, f1, _ = self.make_engine(lambda rid: info[str(rid)])
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng._poll_live(r1, cfg)                    # baseline live_status=0
        f1.fail_markdown.add("OPEN1")
        f1.fail_text.add("OPEN1")
        info["12345"].update(live_status=1, title="仅群2成功", user_cover="https://i/c.jpg")
        patched = lambda desc, fn, attempts=3, delay=1.0, logger=None: fn()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_live(r1, cfg)
        st = eng.store.state["rooms"]["r1"]
        self.assertEqual(st["live_status"], 1)
        self.assertEqual(len(st["pending"]), 1)
        self.assertEqual(st["pending"][0]["openid"], "OPEN1")
        self.assertEqual(st["pending"][0]["key"], "open")
        self.assertEqual(st["pending"][0]["bot_id"], "b1")
        self.assertEqual([c[1] for c in f1.calls if c[0] == "markdown"], ["OPEN2"])

        # Once DNS comes back, the failed group gets exactly one delayed copy.
        f1.fail_markdown.clear()
        f1.fail_text.clear()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            sent = eng._flush_pending(r1, cfg)
        self.assertEqual(sent, 1)
        self.assertEqual(eng.store.state["rooms"]["r1"]["pending"], [])
        retry_md = [c for c in f1.calls if c[0] == "markdown" and c[1] == "OPEN1"]
        self.assertEqual(len(retry_md), 1)
        self.assertIn("仅群2成功", retry_md[0][2])

    def test_all_groups_failed_keeps_live_status_for_next_poll(self):
        info = {"12345": {"live_status": 0, "title": "", "user_cover": ""}}
        eng, f1, _ = self.make_engine(lambda rid: info[str(rid)])
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng._poll_live(r1, cfg)
        f1.fail_markdown.update(["OPEN1", "OPEN2"])
        f1.fail_text.update(["OPEN1", "OPEN2"])
        info["12345"].update(live_status=1, title="全失败", user_cover="https://i/d.jpg")
        patched = lambda desc, fn, attempts=3, delay=1.0, logger=None: fn()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_live(r1, cfg)
        st = eng.store.state["rooms"]["r1"]
        self.assertEqual(st["live_status"], 0)
        self.assertEqual(st["pending"], [])

    def test_dynamic_skips_live_rcmd_and_major_only(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng.store.state["rooms"]["r1"] = models.default_room_state()
        st = eng.store.state["rooms"]["r1"]
        st["dynamics"] = {"last_pub_ts": 100, "last_id": "100", "initialized": True}
        feed = [dynamic_item("201", 200, "DYNAMIC_TYPE_LIVE_RCMD", "MAJOR_TYPE_LIVE_RCMD", False),
                dynamic_item("202", 201, "DYNAMIC_TYPE_AV", "MAJOR_TYPE_LIVE_RCMD", False),
                dynamic_item("203", 202, "DYNAMIC_TYPE_DRAW", "MAJOR_TYPE_DRAW", True)]

        class FakeDyn:
            def fetch_feed(self):
                return feed

        eng._dyn_clients["r1"] = FakeDyn()
        patched = lambda desc, fn, attempts=3, delay=1.0, logger=None: fn()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_dynamic(r1, cfg)
        mds = [c for c in f1.calls if c[0] == "markdown"]
        self.assertEqual([c[1] for c in mds], ["OPEN1", "OPEN2"])
        self.assertIn("https://t.bilibili.com/203", mds[0][2])
        self.assertEqual(st["dynamics"]["last_id"], "203")
        self.assertEqual(st["dynamics"]["last_pub_ts"], 202)
        self.assertTrue(bilibili.is_live_rcmd({"type": "DYNAMIC_TYPE_LIVE_RCMD"}))
        self.assertTrue(bilibili.is_live_rcmd({"major_type": "MAJOR_TYPE_LIVE_RCMD"}))
        self.assertFalse(bilibili.is_live_rcmd({"type": "DYNAMIC_TYPE_LIVE"}))

    def test_at_all_live_markdown_and_daily_quota(self):
        info = {"12345": {"live_status": 0, "title": "", "user_cover": ""}}
        eng, f1, _ = self.make_engine(lambda rid: info[str(rid)])
        cfg = eng.config
        cfg["settings"]["at_all"]["open"] = True
        eng._fetch_image_bytes = lambda *a, **k: None
        r1 = room_of(eng, "r1")
        eng._poll_live(r1, cfg)                    # baseline offline
        info["12345"].update(live_status=1, title="带at开播", user_cover="https://i/at.jpg")
        eng._poll_live(r1, cfg)
        mds = [c for c in f1.calls if c[0] == "markdown"]
        self.assertEqual([c[1] for c in mds], ["OPEN1", "OPEN2"])
        for _kind, _openid, content in mds:
            self.assertTrue(content.startswith("![B站直播通知"))
            self.assertIn("https://i/at.jpg", content)
            self.assertIn("<qqbot-at-everyone />", content)
            self.assertLess(content.index("<qqbot-at-everyone />"),
                            content.index("【开播提醒】"))
            self.assertIn("带at开播", content)
        usage = eng.store.state["at_all_usage"]["b1"]
        self.assertEqual(usage["OPEN1"], eng._at_all_day())
        self.assertEqual(usage["OPEN2"], eng._at_all_day())
        # Same group, same day → no second @all; falls back to a normal combined cover message.
        f1.calls.clear()
        ok, err = eng._send_live_group(
            f1, {"openid": "OPEN1"}, "第二次", "https://i/at.jpg",
            cfg["settings"], allow_at_all=True)
        self.assertTrue(ok)
        self.assertIsNone(err)
        self.assertEqual(len(f1.calls), 1)
        self.assertEqual(f1.calls[0][0], "markdown")
        self.assertNotIn("<qqbot-at-everyone />", f1.calls[0][2])
        self.assertIn("第二次", f1.calls[0][2])

    def test_at_all_dynamic_markdown(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        cfg = eng.config
        cfg["settings"]["at_all"]["dynamic"] = True
        eng._fetch_image_bytes = lambda *a, **k: None
        eng.store.state["rooms"]["r1"] = models.default_room_state()
        st = eng.store.state["rooms"]["r1"]
        st["dynamics"] = {"last_pub_ts": 100, "last_id": "100", "initialized": True}
        feed = [dynamic_item("401", 200, "DYNAMIC_TYPE_DRAW", "MAJOR_TYPE_DRAW", True)]
        feed[0]["modules"]["module_dynamic"]["desc"]["text"] = "hi <qqbot-at-everyone />"

        class FakeDyn:
            def fetch_feed(self):
                return feed

        eng._dyn_clients["r1"] = FakeDyn()
        eng._poll_dynamic(room_of(eng, "r1"), cfg)
        mds = [c for c in f1.calls if c[0] == "markdown"]
        self.assertEqual([c[1] for c in mds], ["OPEN1", "OPEN2"])
        for _kind, _openid, content in mds:
            self.assertTrue(content.startswith("![B站动态"))
            self.assertIn("<qqbot-at-everyone />", content)
            self.assertEqual(content.count("<qqbot-at-everyone />"), 1)
            self.assertIn("https://t.bilibili.com/401", content)
        self.assertEqual(eng.store.state["rooms"]["r1"]["dynamics"]["last_id"], "401")

    def test_at_all_reservation_commit_release(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        self.assertTrue(eng._claim_at_all("b1", "OPEN1", "open"))
        self.assertNotIn("OPEN1", eng.store.state.get("at_all_usage", {}).get("b1", {}))
        self.assertFalse(eng._claim_at_all("b1", "OPEN1", "open"))
        eng._release_at_all("b1", "OPEN1", "open")
        self.assertTrue(eng._claim_at_all("b1", "OPEN1", "open"))
        eng._commit_at_all("b1", "OPEN1", "open")
        self.assertEqual(eng.store.state["at_all_usage"]["b1"]["OPEN1"], eng._at_all_day())
        self.assertFalse(eng._claim_at_all("b1", "OPEN1", "open"))
        self.assertFalse(eng._at_all_error_keeps_quota(QQHTTPError(400, "u", "")))
        self.assertTrue(eng._at_all_error_keeps_quota(QQHTTPError(429, "u", "")))
        self.assertTrue(eng._at_all_error_keeps_quota(TransientError("dns")))

    def test_dynamic_partial_failure_is_queued_and_flushed_without_new_post(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng.store.state["rooms"]["r1"] = models.default_room_state()
        st = eng.store.state["rooms"]["r1"]
        st["dynamics"] = {"last_pub_ts": 100, "last_id": "100", "initialized": True}
        feed = [dynamic_item("701", 200)]

        class FakeDyn:
            def fetch_feed(self):
                return feed

        eng._dyn_clients["r1"] = FakeDyn()
        f1.fail_markdown.add("OPEN1")
        f1.fail_text.add("OPEN1")
        patched = lambda desc, fn, attempts=3, delay=1.0, logger=None: fn()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_dynamic(r1, cfg)
        self.assertEqual(st["dynamics"]["last_id"], "701")
        self.assertEqual(len(st["pending"]), 1)
        self.assertEqual(st["pending"][0]["key"], "dynamic:701")
        self.assertEqual(st["pending"][0]["openid"], "OPEN1")
        self.assertTrue(any(c[0] == "markdown" and c[1] == "OPEN2" for c in f1.calls))
        self.assertFalse(any(c[1] == "OPEN1" for c in f1.calls))
        f1.fail_markdown.clear()
        f1.fail_text.clear()
        f1.calls.clear()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_dynamic(r1, cfg)       # no new post: only flush happens
        self.assertEqual([(c[0], c[1]) for c in f1.calls], [("markdown", "OPEN1")])
        self.assertIn("701", f1.calls[0][2])
        self.assertEqual(st["pending"], [])

    def test_dynamic_non_transient_partial_failure_is_not_queued(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng.store.state["rooms"]["r1"] = models.default_room_state()
        st = eng.store.state["rooms"]["r1"]
        st["dynamics"] = {"last_pub_ts": 100, "last_id": "100", "initialized": True}

        class FakeDyn:
            def fetch_feed(self):
                return [dynamic_item("702", 200)]

        eng._dyn_clients["r1"] = FakeDyn()
        bad = QQHTTPError(400, "u", "", code=40034001, message="bad request")
        orig_md, orig_text = f1.send_markdown, f1.send_text

        def send_markdown(openid, content):
            if openid == "OPEN1":
                raise bad
            return orig_md(openid, content)

        def send_text(openid, content):
            if openid == "OPEN1":
                raise bad
            return orig_text(openid, content)

        f1.send_markdown = send_markdown
        f1.send_text = send_text
        patched = lambda desc, fn, attempts=3, delay=1.0, logger=None: fn()
        with mock.patch.object(engine_mod, "retry_qq", side_effect=patched):
            eng._poll_dynamic(r1, cfg)
        self.assertEqual(st["dynamics"]["last_id"], "702")
        self.assertEqual(st["pending"], [])

    def test_bili_feed_empty_vs_error_and_test_fallback(self):
        dc = bilibili.BiliDynamicClient(1, retries=2, retry_delay=0.5, warmup=False)
        with mock.patch.object(dc, "_signed", return_value="https://x"), \
                mock.patch.object(dc, "_get_json",
                                  return_value={"code": 0, "data": {"items": []}}), \
                mock.patch.object(bilibili.time, "sleep", return_value=None):
            self.assertEqual(dc.fetch_feed(), [])
        with mock.patch.object(dc, "_signed", return_value="https://x"), \
                mock.patch.object(dc, "_get_json",
                                  side_effect=bilibili.BiliError("boom")), \
                mock.patch.object(bilibili.time, "sleep", return_value=None):
            with self.assertRaises(bilibili.BiliFeedError):
                dc.fetch_feed()

        class FakeDyn:
            def fetch_feed(self):
                raise bilibili.BiliFeedError("feed down")

            def fetch_detail(self, dyn_id):
                return dynamic_item("999", 300)

        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        with mock.patch.object(engine_mod, "BiliDynamicClient", return_value=FakeDyn()):
            self.assertEqual(eng.test_send_dynamic("b1", "g1", "r1", "999"), "999")

    def test_markdown_notice_uploads_card_and_cleans_up(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        ok = eng._send_markdown_notice(
            f1, "OPEN1", "【动态提醒】正文", image_data=b"\x89PNG\r\n\x1a\n" + b"x" * 32,
            filename="x.png", alt="B站动态")
        self.assertTrue(ok)
        self.assertEqual(f1.uploads[0][0], "x.png")
        self.assertEqual(f1.deleted_media, ["img-1"])
        kind, openid, content = f1.calls[-1]
        self.assertEqual((kind, openid), ("markdown", "OPEN1"))
        self.assertIn("qqbot-media://image/v1/img-1", content)
        self.assertIn("【动态提醒】正文", content)
        self.assertTrue(content.startswith("![B站动态"))
        self.assertNotIn("<qqbot-at-everyone />", content)

        ok = eng._send_markdown_notice(
            f1, "OPEN1", "带全体", image_data=b"\x89PNG\r\n\x1a\n" + b"x" * 32,
            alt="B站直播通知", at_all=True)
        self.assertTrue(ok)
        self.assertIn("<qqbot-at-everyone />", f1.calls[-1][2])
        self.assertLess(f1.calls[-1][2].index("<qqbot-at-everyone />"),
                        f1.calls[-1][2].index("带全体"))
        self.assertEqual(len(f1.deleted_media), 2)

        ok = eng._send_markdown_notice(f1, "OPEN1", "无图文案", at_all=True)
        self.assertTrue(ok)
        self.assertEqual(f1.calls[-1], ("text", "OPEN1", "<qqbot-at-everyone />\n无图文案"))

    def test_video_dynamic_uses_video_template_and_respects_toggle(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        cfg = eng.config
        r1 = room_of(eng, "r1")
        eng.store.state["rooms"]["r1"] = models.default_room_state()
        st = eng.store.state["rooms"]["r1"]
        st["dynamics"] = {"last_pub_ts": 100, "last_id": "100", "initialized": True}
        feed = [video_item("301", 200)]

        class FakeDyn:
            def fetch_feed(self):
                return feed

        eng._dyn_clients["r1"] = FakeDyn()
        eng._poll_dynamic(r1, cfg)
        mds = [c for c in f1.calls if c[0] == "markdown"]
        self.assertEqual([c[1] for c in mds], ["OPEN1", "OPEN2"])
        self.assertIn("【新视频提醒】", mds[0][2])
        self.assertIn("新视频标题", mds[0][2])
        self.assertIn("https://www.bilibili.com/video/BV1xx", mds[0][2])
        self.assertNotIn("【动态提醒】", mds[0][2])
        self.assertEqual(st["dynamics"]["last_id"], "301")
        # Turn only the video category off: AV is skipped, state advances, normal DYNAMIC still sends.
        f1.calls.clear()
        r1["enable_dynamics"] = True
        r1["enable_videos"] = False
        feed[:] = [video_item("302", 300, "不应发送")]
        eng._poll_dynamic(r1, cfg)
        self.assertEqual(f1.calls, [])
        self.assertEqual(st["dynamics"]["last_id"], "302")
        feed[:] = [dynamic_item("303", 400)]
        eng._poll_dynamic(r1, cfg)
        self.assertTrue(any(c[0] == "markdown" for c in f1.calls))
        self.assertEqual(st["dynamics"]["last_id"], "303")

    def test_test_send_dynamic_uses_feed_and_auto_picks_latest(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        feed = [dynamic_item("501", 100), dynamic_item("502", 200)]

        class FakeDyn:
            def __init__(self, *a, **k):
                self.detail_calls = []
            def fetch_feed(self):
                return feed
            def fetch_detail(self, dyn_id):
                self.detail_calls.append(dyn_id)
                raise AssertionError("detail should not be used for a feed hit")

        fd = FakeDyn()
        with mock.patch.object(engine_mod, "BiliDynamicClient", return_value=fd):
            got = eng.test_send_dynamic("b1", "g1", "r1", "501")
            self.assertEqual(got, "501")
            self.assertEqual(fd.detail_calls, [])
            self.assertTrue(any(c[0] == "markdown" and "【测试】" in c[2] for c in f1.calls))
            f1.calls.clear()
            got2 = eng.test_send_dynamic("b1", "g1", "r1")
            self.assertEqual(got2, "502")
            self.assertEqual(fd.detail_calls, [])

    def test_test_send_dynamic_detail_fallback_and_352_error(self):
        eng, f1, _ = self.make_engine(lambda rid: {"live_status": 0})
        feed = [dynamic_item("501", 100)]

        class FakeDyn:
            def __init__(self, *a, **k):
                self.detail_calls = []
            def fetch_feed(self):
                return feed
            def fetch_detail(self, dyn_id):
                self.detail_calls.append(dyn_id)
                if str(dyn_id) == "999":
                    return dynamic_item("999", 300)
                raise bilibili.BiliError("detail code=-352 msg=-352")

        fd = FakeDyn()
        with mock.patch.object(engine_mod, "BiliDynamicClient", return_value=fd):
            self.assertEqual(eng.test_send_dynamic("b1", "g1", "r1", "999"), "999")
            self.assertEqual(fd.detail_calls, ["999"])
            sent_before = len(f1.calls)
            with self.assertRaises(RuntimeError) as cm:
                eng.test_send_dynamic("b1", "g1", "r1", "777")
            self.assertEqual(fd.detail_calls, ["999", "777"])
            self.assertEqual(len(f1.calls), sent_before)
            self.assertIn("详情接口", str(cm.exception))
            self.assertIn("-352", str(cm.exception))
            self.assertIn("留空", str(cm.exception))


class LegacyAndBrowserTests(unittest.TestCase):
    def test_build_legacy_config_maps_room_bot_groups_and_state(self):
        with tempfile.TemporaryDirectory() as d:
            old = {
                "appid": "1234567890", "secret": "old-secret", "room_id": 12345,
                "uid": 123456, "up_name": "旧 UP", "poll_interval": 15,
                "combine_media_text": True, "send_cover": True,
                "open_template": "开播 {name} {room_id} {title}",
                "close_template": "下播 {name} {duration}",
                "chrome_path": "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
                "groups": [{"name": "旧群", "openid": "OLDOPENID123456"}],
                "dynamics": {"enable": True, "uid": 123456, "poll_interval": 90,
                             "template": "动态 {name} {link}", "skip_live_rcmd": True,
                             "feed_retries": 3, "retry_delay": 1.5, "screenshot": False,
                             "max_per_cycle": 3, "max_images": 2, "backoff_on_412": 120},
            }
            old_state = {"live_status": 1, "started_at": "2026-12-26 12:00:00",
                         "last_title": "标题", "dynamics": {"last_pub_ts": 123, "last_id": "123",
                                                              "initialized": True},
                         "pending": [{"key": "open", "openid": "OLDOPENID123456",
                                      "text": "pending text", "cover": "https://i/x.jpg",
                                      "created": time.time(), "expires": time.time() + 300,
                                      "attempts": 1},
                                     {"key": "open", "openid": "OLDOPENID123456",
                                      "text": "expired", "expires": time.time() - 1}]}
            with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
                json.dump(old, f, ensure_ascii=False)
            with open(os.path.join(d, "state.json"), "w", encoding="utf-8") as f:
                json.dump(old_state, f, ensure_ascii=False)
            with mock.patch.object(legacy.dpapi, "protect", lambda s: "ENC:" + s):
                cfg, state, warnings = legacy.build_legacy_config(d)
            self.assertEqual(warnings, [])
            self.assertEqual(models.validate_config(cfg), [])
            self.assertEqual(len(cfg["bots"]), 1)
            bot = cfg["bots"][0]
            self.assertEqual(bot["appid"], "1234567890")
            self.assertEqual(bot["secret_dpapi"], "ENC:old-secret")
            self.assertEqual(cfg["groups"][0]["bot_id"], bot["id"])
            self.assertEqual(cfg["groups"][0]["openid"], "OLDOPENID123456")
            room = cfg["rooms"][0]
            self.assertEqual(room["room_id"], 12345)
            self.assertEqual(room["bot_id"], bot["id"])
            self.assertTrue(room["all_groups"])
            self.assertTrue(room["enable_dynamics"])
            self.assertEqual(room["dynamic_uid"], 123456)
            self.assertEqual(cfg["settings"]["poll_interval"], 15)
            self.assertEqual(cfg["settings"]["dynamic_poll_interval"], 90)
            self.assertEqual(cfg["settings"]["templates"]["open"], old["open_template"])
            self.assertEqual(cfg["settings"]["browser"]["provider"], "chrome")
            self.assertEqual(cfg["settings"]["dynamics"]["max_per_cycle"], 3)
            self.assertEqual(cfg["settings"]["dynamics"]["retry_delay"], 1.5)
            rs = state["rooms"][room["id"]]
            self.assertEqual(rs["live_status"], 1)
            self.assertEqual(rs["dynamics"]["last_id"], "123")
            self.assertEqual(len(rs["pending"]), 1)
            self.assertEqual(rs["pending"][0]["bot_id"], bot["id"])
            self.assertEqual(rs["pending"][0]["group_id"], cfg["groups"][0]["id"])
            self.assertTrue(cfg["onboarding_done"])

    def test_screenshot_commands_for_three_browsers(self):
        chrome = browser.screenshot_command("chrome", "C:/c/chrome.exe", "file:///a",
                                              "C:/o/a.png", "C:/p", 720, 1400)
        self.assertIn("--headless=new", chrome)
        self.assertIn("--window-size=720,1400", chrome)
        self.assertIn("--screenshot=" + os.path.abspath("C:/o/a.png"), chrome)
        edge = browser.screenshot_command("edge", "C:/e/msedge.exe", "file:///a",
                                          "C:/o/b.png", "C:/p", 720, 1400)
        self.assertEqual(edge[:1], ["C:/e/msedge.exe"])
        self.assertIn("--headless=new", edge)
        ff = browser.screenshot_command("firefox", "C:/f/firefox.exe", "file:///a",
                                        "C:/o/c.png", "C:/p", 720, 1400)
        self.assertIn("--headless", ff)
        self.assertIn("-profile", ff)
        self.assertEqual(ff[-1], "file:///a")
        with self.assertRaises(browser.BrowserError):
            browser.screenshot_command("safari", "x", "u", "p", "d")


class PathAndLaunchTests(unittest.TestCase):
    def setUp(self):
        # AppData 可能在测试机可写；给每次测试一个隔离的指针文件，避免把
        # 用户实际使用的数据目录改写为随机临时目录。
        self._pointer_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._pointer_tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {
            "BILILIVE_NOTIFY_POINTER": os.path.join(self._pointer_tmp.name, "data-dir.txt"),
        })
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_data_dir_pointer_pins_choice_and_recovers_from_stale_target(self):
        with tempfile.TemporaryDirectory() as d:
            first = paths.Path(d) / "first"
            richer = paths.Path(d) / "richer"
            first.mkdir()
            richer.mkdir()
            (first / "config.json").write_text(json.dumps({
                "bots": [{"id": "b1"}], "groups": [], "rooms": [],
            }), encoding="utf-8")
            (richer / "config.json").write_text(json.dumps({
                "bots": [{"id": "b1"}], "groups": [{"id": "g1"}],
                "rooms": [{"id": "r1"}],
            }), encoding="utf-8")
            with mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": ""}):
                with mock.patch.object(paths, "_data_candidates",
                                       return_value=[first, richer]):
                    self.assertEqual(paths.app_data_dir(), richer)
                    self.assertEqual(paths._read_data_pointer(), richer.resolve())
                    # 之后候选里出现其它配置，指针仍固定首次选择。
                    (richer / "config.json").write_text(
                        '{"bots": [], "groups": [], "rooms": []}', encoding="utf-8")
                    self.assertEqual(paths.app_data_dir(), richer)
                    # 指针目标已不存在/不可写时，重新选择并写回。
                    paths._pointer_path().write_text(
                        str(paths.Path(d) / "gone"), encoding="utf-8")
                    with mock.patch.object(paths, "_data_candidates",
                                           return_value=[first]):
                        self.assertEqual(paths.app_data_dir(), first)
                    self.assertEqual(paths._read_data_pointer(), first.resolve())

    def test_app_data_dir_falls_back_when_first_choice_unwritable(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = os.path.join(d, "not-a-dir")
            with open(blocker, "w", encoding="utf-8") as f:
                f.write("x")
            good = os.path.join(d, "good")
            with mock.patch.object(paths, "_data_candidates",
                                   return_value=[paths.Path(blocker) / "BiliLiveNotify",
                                                 paths.Path(good)]), \
                 mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": ""}):
                chosen = paths.app_data_dir()
            self.assertEqual(str(chosen), good)
            self.assertTrue(os.path.isdir(good))
            self.assertEqual(
                [n for n in os.listdir(good) if n.startswith(".bilinotify-write-test")], [])

    def test_app_data_dir_reuses_existing_config_after_upgrade(self):
        """升级后 %APPDATA% 变为可写时，仍优先沿用旧版本回退目录里的配置。"""
        with tempfile.TemporaryDirectory() as d:
            fresh = paths.Path(d) / "fresh"
            legacy = paths.Path(d) / "legacy"
            legacy.mkdir()
            (legacy / "config.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(paths, "_data_candidates",
                                   return_value=[fresh, legacy]), \
                 mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": ""}):
                chosen = paths.app_data_dir()
            self.assertEqual(chosen, legacy)
            self.assertFalse(fresh.exists())

    def test_app_data_dir_prefers_configured_store_over_empty_new_default(self):
        """空的新默认配置不能掩盖旧的回退配置（v1.1.6 回归）。"""
        with tempfile.TemporaryDirectory() as d:
            fresh = paths.Path(d) / "fresh"
            legacy = paths.Path(d) / "legacy"
            fresh.mkdir()
            legacy.mkdir()
            (fresh / "config.json").write_text(json.dumps({
                "onboarding_done": True, "bots": [], "groups": [], "rooms": [],
            }), encoding="utf-8")
            (legacy / "config.json").write_text(json.dumps({
                "onboarding_done": True,
                "bots": [{"id": "bot_x"}], "groups": [{"id": "grp_x"}],
                "rooms": [{"id": "room_x"}],
            }), encoding="utf-8")
            with mock.patch.object(paths, "_data_candidates",
                                   return_value=[fresh, legacy]), \
                 mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": ""}):
                chosen = paths.app_data_dir()
            self.assertEqual(chosen, legacy)
            # 空配置目录也不能被探查时意外写入。
            self.assertEqual(json.loads((fresh / "config.json").read_text(encoding="utf-8"))["bots"], [])

    def test_app_data_dir_picks_richest_config_regardless_of_candidate_order(self):
        with tempfile.TemporaryDirectory() as d:
            first = paths.Path(d) / "first"
            richer = paths.Path(d) / "richer"
            first.mkdir()
            richer.mkdir()
            (first / "config.json").write_text(json.dumps({
                "bots": [{"id": "b"}], "groups": [], "rooms": [],
            }), encoding="utf-8")
            (richer / "config.json").write_text(json.dumps({
                "bots": [{"id": "b"}], "groups": [{"id": "g"}],
                "rooms": [{"id": "r"}],
            }), encoding="utf-8")
            with mock.patch.object(paths, "_data_candidates",
                                   return_value=[first, richer]), \
                 mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": ""}):
                chosen = paths.app_data_dir()
            self.assertEqual(chosen, richer)

    def test_temp_dir_falls_back_into_data_dir(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = os.path.join(d, "not-a-dir")
            with open(blocker, "w", encoding="utf-8") as f:
                f.write("x")
            with mock.patch.object(paths.tempfile, "gettempdir", return_value=blocker), \
                 mock.patch.dict(os.environ, {"BILILIVE_NOTIFY_DATA": d}):
                td = paths.temp_dir()
            self.assertEqual(td, os.path.join(d, "tmp"))

    def test_autostart_command_sets_working_directory(self):
        with mock.patch.object(scheduler.sys, "frozen", True, create=True), \
             mock.patch.object(scheduler.sys, "executable",
                               r"C:\Apps\BiliLiveNotify.exe"):
            cmd = scheduler.app_launch_command()
        self.assertEqual(
            cmd,
            'cmd.exe /d /c start "" /d "C:\\Apps" "C:\\Apps\\BiliLiveNotify.exe" --minimized')


if __name__ == "__main__":
    unittest.main(verbosity=2)
