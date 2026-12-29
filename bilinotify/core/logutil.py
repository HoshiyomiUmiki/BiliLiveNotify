# -*- coding: utf-8 -*-
"""日志配置：滚动文件 + 可选控制台。"""
import logging
import time
import os
import sys
from logging.handlers import RotatingFileHandler

_configured = False


class RepeatFilter(logging.Filter):
    def __init__(self):
        super().__init__()
        self.repeats = {}

    def filter(self, record):
        if record.levelno < logging.WARNING or record.exc_info:
            return True
        key = record.getMessage()
        now = time.monotonic()
        stamp, count = self.repeats.get(key, (-60, 0))
        if now - stamp < 60:
            self.repeats[key] = stamp, count + 1
            return False
        if count:
            record.msg, record.args = f"{key}（同类记录已合并 {count} 次）", ()
        if len(self.repeats) >= 128:
            self.repeats.clear()
        self.repeats[key] = now, 0
        return True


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
        fh.addFilter(RepeatFilter())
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


class LogTail:
    def __init__(self):
        self.key = None
        self.pos = 0
        self.text = ""

    def read(self, path, max_lines=500):
        try:
            st = os.stat(path)
            key = (path, st.st_ino)
            if key == self.key and self.pos == st.st_size:
                return self.text
            with open(path, "rb") as f:
                if key != self.key or self.pos > st.st_size:
                    self.text = ""
                    self.pos = 0
                offset = max(self.pos, st.st_size - 256 * 1024)
                f.seek(offset)
                chunk = f.read()
                if offset > self.pos:
                    self.text = ""
                    chunk = chunk.partition(b"\n")[2]
                self.pos, self.key = f.tell(), key
            self.text = "".join((self.text + chunk.decode("utf8", "replace")).splitlines(True)[-max_lines:])
            return self.text
        except FileNotFoundError:
            self.key = None
            return ""
        except OSError as exc:
            return f"读取日志失败：{exc}"


def read_log_tail(path, max_lines=500):
    return LogTail().read(path, max_lines)
