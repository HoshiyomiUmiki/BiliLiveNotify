# -*- coding: utf-8 -*-
"""日志配置：滚动文件 + 可选控制台。"""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

_configured = False


def setup_logging(data_dir, level=logging.INFO) -> str:
    global _configured
    log_path = os.path.join(data_dir, "app.log")
    root = logging.getLogger("bilinotify")
    root.setLevel(level)
    root.propagate = False
    if _configured and root.handlers:
        return log_path
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    try:
        fh = RotatingFileHandler(log_path, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except Exception:
        pass
    if sys.stderr is not None and not getattr(sys, "frozen", False):
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        root.addHandler(sh)
    _configured = True
    return log_path


def get_logger(name="bilinotify"):
    return logging.getLogger(name)


def read_log_tail(path, max_lines=500) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        return "".join(lines[-max_lines:])
    except FileNotFoundError:
        return ""
    except Exception as e:
        return "读取日志失败：%s" % e
