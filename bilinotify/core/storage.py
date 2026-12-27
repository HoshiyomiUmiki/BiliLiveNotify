# -*- coding: utf-8 -*-
"""配置与状态的原子读写、DPAPI 密钥保护。"""
import copy
import json
import os
import shutil
import threading
import time
from pathlib import Path

from . import dpapi
from .models import (default_config, default_state, new_id, normalize_config,
                     normalize_state)
from .paths import app_data_dir


class Store:
    def __init__(self, data_dir=None):
        self.data_dir = Path(data_dir) if data_dir else app_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "config.json"
        self.state_path = self.data_dir / "state.json"
        self.load_error = ""
        self._lock = threading.RLock()
        self.config = self._load_config()
        self.state = self._load_state()

    # ---------- 读 ----------
    def _read_json(self, path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except Exception as e:
            self.load_error = "读取 %s 失败：%s" % (path.name, e)
            try:
                backup = path.with_name(path.name + ".broken-%s" % time.strftime("%Y%m%d-%H%M%S"))
                shutil.copy2(path, backup)
            except Exception:
                pass
            return None

    def _load_config(self):
        raw = self._read_json(self.config_path)
        if not isinstance(raw, dict):
            return default_config()
        return normalize_config(raw)

    def _load_state(self):
        raw = self._read_json(self.state_path)
        if not isinstance(raw, dict):
            return default_state()
        return normalize_state(raw)

    def reload_config(self):
        with self._lock:
            self.config = self._load_config()
        return self.config

    def reload_state(self):
        with self._lock:
            self.state = self._load_state()
        return self.state

    def state_copy(self):
        with self._lock:
            return copy.deepcopy(self.state)

    def config_copy(self):
        with self._lock:
            return copy.deepcopy(self.config)

    # ---------- 写 ----------
    def _write_json(self, path, obj):
        path = Path(path)
        tmp = path.with_name(path.name + ".tmp")
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            if path.exists():
                try:
                    shutil.copy2(path, path.with_name(path.name + ".bak"))
                except Exception:
                    pass
            os.replace(tmp, path)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass

    def save_config(self):
        with self._lock:
            self._write_json(self.config_path, self.config)

    def save_state(self):
        with self._lock:
            self._write_json(self.state_path, self.state)

    def save_all(self):
        with self._lock:
            self._write_json(self.config_path, self.config)
            self._write_json(self.state_path, self.state)

    # ---------- 密钥 ----------
    def set_bot_secret(self, bot, secret):
        """把明文 AppSecret 用 DPAPI 加密后写入 bot['secret_dpapi']。"""
        if not secret:
            raise ValueError("AppSecret 不能为空")
        bot["secret_dpapi"] = dpapi.protect(secret)

    def bot_secret(self, bot):
        return dpapi.unprotect(bot.get("secret_dpapi") or "")

    def make_bot(self, name, owner_qq, appid, secret):
        bot = {
            "id": new_id("bot"),
            "name": (name or "QQ 机器人").strip(),
            "owner_qq": str(owner_qq or "").strip(),
            "appid": str(appid or "").strip(),
            "secret_dpapi": "",
            "enabled": True,
            "bot_id": "",
            "username": "",
            "avatar": "",
            "share_url": "",
        }
        self.set_bot_secret(bot, secret)
        return bot

    # ---------- 删除辅助：调用方负责先处理引用 ----------
    def remove_bot(self, bot_id):
        with self._lock:
            self.config["bots"] = [b for b in self.config["bots"] if b.get("id") != bot_id]
            self.config["groups"] = [g for g in self.config["groups"] if g.get("bot_id") != bot_id]
            for r in self.config["rooms"]:
                if r.get("bot_id") == bot_id:
                    r["enabled"] = False
            self.save_config()

    def remove_group(self, group_id):
        with self._lock:
            self.config["groups"] = [g for g in self.config["groups"] if g.get("id") != group_id]
            for r in self.config["rooms"]:
                r["group_ids"] = [g for g in r.get("group_ids", []) if g != group_id]
            self.save_config()

    def remove_room(self, room_id):
        with self._lock:
            self.config["rooms"] = [r for r in self.config["rooms"] if r.get("id") != room_id]
            self.state.get("rooms", {}).pop(room_id, None)
            self.save_all()
