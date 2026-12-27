# -*- coding: utf-8 -*-
"""从旧版单机器人脚本（notify.py + config.json + state.json）导入配置。"""
import copy
import json
import os
import time

from . import dpapi
from .models import (default_config, default_room_state, normalize_config,
                     normalize_state, validate_config, validate_template)


def default_legacy_dir():
    return os.path.join(os.path.expanduser("~"), "qqbot-bili-notify")


def _read_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def detect_legacy(old_dir=None):
    """只读检查是否存在旧版脚本配置。"""
    d = old_dir or default_legacy_dir()
    cfg_path = os.path.join(d, "config.json")
    state_path = os.path.join(d, "state.json")
    script = os.path.join(d, "notify.py")
    return {
        "dir": d,
        "config": os.path.isfile(cfg_path),
        "state": os.path.isfile(state_path),
        "script": os.path.isfile(script),
        "available": os.path.isfile(cfg_path),
    }


def preview_legacy(old_dir=None):
    """返回 (summary_dict, problems)；不修改任何数据。"""
    d = old_dir or default_legacy_dir()
    problems = []
    try:
        old = _read_json(os.path.join(d, "config.json"))
    except Exception as e:
        return None, ["读取旧 config.json 失败：%s" % e]
    appid = str(old.get("appid") or "").strip()
    if not appid:
        problems.append("旧配置没有 appid")
    if not old.get("secret"):
        problems.append("旧配置没有 AppSecret")
    try:
        room_id = int(old.get("room_id") or 0)
    except Exception:
        room_id = 0
    if room_id <= 0:
        problems.append("旧配置的 room_id 无效")
    groups = old.get("groups") or []
    if not groups:
        problems.append("旧配置没有群组")
    summary = {
        "dir": d,
        "appid": appid,
        "bot_name": "直播通知（旧版导入）",
        "room_id": room_id,
        "up_name": old.get("up_name") or "",
        "uid": int(old.get("uid") or 0),
        "groups": len(groups),
        "has_state": os.path.isfile(os.path.join(d, "state.json")),
        "room_id_present": bool(room_id > 0),
    }
    return summary, problems


def build_legacy_config(old_dir=None):
    """读出旧配置 + 旧状态，生成新模型；返回 (config, state, warnings)。"""
    d = old_dir or default_legacy_dir()
    old = _read_json(os.path.join(d, "config.json"))
    warnings = []
    cfg = default_config()
    settings = cfg["settings"]
    appid = str(old.get("appid") or "").strip()
    secret = str(old.get("secret") or "")
    if not appid or not secret:
        raise ValueError("旧 config.json 缺少 appid 或 secret")
    now = time.strftime("%Y-%m-%d %H:%M:%S")

    # ---- 机器人
    bot_id = "bot_%s_legacy" % appid
    bot = {
        "id": bot_id,
        "name": "直播通知（旧版导入）",
        "owner_qq": "",
        "appid": appid,
        "secret_dpapi": dpapi.protect(secret) if secret else "",
        "enabled": True,
        "bot_id": "",
        "username": "",
        "avatar": "",
        "share_url": "",
        "created": now,
        "note": "从旧脚本导入",
    }
    cfg["bots"] = [bot]

    # ---- 群组
    groups = []
    old_to_new_group = {}
    for i, g in enumerate(old.get("groups") or []):
        openid = str(g.get("openid") or "").strip()
        if not openid:
            continue
        gid = "grp_%s_%s" % (openid[:8], openid[-6:])
        name = str(g.get("name") or ("群%d" % (i + 1)))
        if any(x["id"] == gid for x in groups):
            continue
        groups.append({"id": gid, "name": name, "openid": openid, "bot_id": bot_id,
                       "enabled": True, "last_seen": now})
        old_to_new_group[openid] = gid
    cfg["groups"] = groups
    if not groups:
        warnings.append("旧配置没有可用群组")

    # ---- 设置
    try:
        pi = int(old.get("poll_interval", 10))
        if 5 <= pi <= 3600:
            settings["poll_interval"] = pi
        else:
            settings["poll_interval"] = 10
    except Exception:
        settings["poll_interval"] = 10
    settings["combine_media_text"] = bool(old.get("combine_media_text", True))
    settings["send_cover"] = bool(old.get("send_cover", True))
    ot = old.get("open_template")
    if isinstance(ot, str) and ot.strip() and not validate_template("open", ot):
        settings["templates"]["open"] = ot
    ct = old.get("close_template")
    if isinstance(ct, str) and ct.strip() and not validate_template("close", ct):
        settings["templates"]["close"] = ct
    od = old.get("dynamics") or {}
    dt = od.get("template")
    if isinstance(dt, str) and dt.strip() and not validate_template("dynamic", dt):
        settings["templates"]["dynamic"] = dt
    dyn = settings["dynamics"]
    for k in ("feed_retries", "retry_delay", "backoff_on_412", "max_images",
              "max_per_cycle", "screenshot", "skip_live_rcmd"):
        if k in od:
            dyn[k] = od[k]
    if od.get("bili_cookie"):
        dyn["bili_cookie"] = str(od["bili_cookie"])
    if od.get("poll_interval"):
        try:
            pi = int(od["poll_interval"])
            if 30 <= pi <= 3600:
                settings["dynamic_poll_interval"] = pi
        except Exception:
            pass
    chrome_path = str(old.get("chrome_path") or "")
    if chrome_path:
        settings["browser"]["provider"] = "chrome" if "chrome" in chrome_path.lower() else (
            "edge" if "msedge" in chrome_path.lower() else (
                "firefox" if "firefox" in chrome_path.lower() else ""))
        settings["browser"]["path"] = chrome_path

    # ---- 房间
    room_id = int(old.get("room_id") or 0)
    if room_id <= 0:
        raise ValueError("旧 config.json 的 room_id 无效")
    up_name = str(old.get("up_name") or "")
    rid = "room_%s_legacy" % room_id
    room = {
        "id": rid,
        "room_id": room_id,
        "uid": int(old.get("uid") or 0),
        "up_name": up_name,
        "bot_id": bot_id,
        "all_groups": True,
        "group_ids": list(old_to_new_group.values()),
        "enable_live": True,
        "enable_dynamics": bool(od.get("enable", True)),
        "enabled": True,
        "dynamic_uid": int(od.get("uid") or old.get("uid") or 0),
        "added_at": now,
    }
    cfg["rooms"] = [room]
    cfg["onboarding_done"] = True

    # ---- 状态
    state = {"version": 1, "rooms": {}}
    rs = default_room_state()
    old_state = None
    try:
        old_state = _read_json(os.path.join(d, "state.json"))
    except Exception:
        warnings.append("旧 state.json 不存在或不可读，将按首次轮询重新建立状态")
    if isinstance(old_state, dict):
        rs["live_status"] = old_state.get("live_status")
        rs["started_at"] = old_state.get("started_at") or ""
        rs["last_title"] = old_state.get("last_title") or ""
        if "last_notify_ts" in old_state:
            rs["last_notify_ts"] = old_state.get("last_notify_ts") or 0
        if "last_notify_kind" in old_state:
            rs["last_notify_kind"] = old_state.get("last_notify_kind") or ""
        ods = old_state.get("dynamics")
        if isinstance(ods, dict):
            rs["dynamics"]["last_pub_ts"] = int(ods.get("last_pub_ts") or 0)
            rs["dynamics"]["last_id"] = str(ods.get("last_id") or "")
            rs["dynamics"]["initialized"] = bool(ods.get("initialized"))
        # 旧 pending 未标 bot_id；映射到新机器人/群 id；过期项直接忽略
        now_ts = time.time()
        pending = []
        for it in old_state.get("pending") or []:
            if not isinstance(it, dict) or not it.get("openid"):
                continue
            if now_ts >= float(it.get("expires") or 0):
                continue
            openid = it["openid"]
            if openid not in old_to_new_group:
                continue
            pending.append({
                "bot_id": bot_id,
                "key": it.get("key") or "open",
                "openid": openid,
                "name": it.get("name") or openid,
                "group_id": old_to_new_group[openid],
                "text": it.get("text") or "",
                "cover": it.get("cover") or "",
                "created": it.get("created") or now_ts,
                "expires": it.get("expires") or (now_ts + 300),
                "attempts": int(it.get("attempts") or 0),
            })
        rs["pending"] = pending
    state["rooms"][rid] = rs

    cfg = normalize_config(cfg)
    errs = validate_config(cfg)
    if errs:
        warnings.extend(errs)
    return cfg, state, warnings


def apply_legacy_import(store, old_dir=None):
    """用旧版配置替换 Store 的配置和状态并落盘；返回 summary/warnings。"""
    cfg, state, warnings = build_legacy_config(old_dir)
    with store._lock:
        store.config = cfg
        store.state = state
        store.save_all()
    summ, _ = preview_legacy(old_dir or default_legacy_dir())
    return {"summary": summ or {}, "warnings": warnings}
