# -*- coding: utf-8 -*-
"""把阻塞操作丢到线程池，结果回到 Qt 主线程。"""
import logging
import traceback

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


# PySide 的 QThreadPool.start() 不会让 Python 端一直持有 QRunnable。若调用方
# 不保存返回的 signals，task/signals 可能在排队执行前就被回收，表现为按钮一直
# 禁用、回调永远不来（浏览器自动检测就是最先暴露这个问题的地方）。所以在
# 进程级集合中保留任务，直到主线程收到 done/failed 后再释放。
_LIVE_TASKS = set()


class TaskSignals(QObject):
    done = Signal(object)
    failed = Signal(object)  # 原始异常对象，由界面层转成友好提示


class Task(QRunnable):
    def __init__(self, fn, signals):
        super().__init__()
        self.fn = fn
        self.signals = signals
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self.fn()
        except Exception as e:
            logging.getLogger("bilinotify.ui").warning("后台任务失败：%s", e)
            logging.getLogger("bilinotify.ui").debug(traceback.format_exc())
            try:
                self.signals.failed.emit(e)
            except Exception:
                pass
        else:
            try:
                self.signals.done.emit(result)
            except Exception:
                pass


def run_async(fn, on_ok=None, on_err=None, busy=None):
    """执行 fn()；on_ok(result)/on_err(msg) 在主线程回调。

    busy=True/False 可选：一个 QWidget（如按钮）在执行期间禁用/恢复。
    """
    signals = TaskSignals()
    if on_ok is not None:
        signals.done.connect(on_ok)
    if on_err is not None:
        signals.failed.connect(on_err)
    if busy is not None:
        try:
            busy.setEnabled(False)
        except Exception:
            pass

        def _restore(*_):
            try:
                busy.setEnabled(True)
            except Exception:
                pass
        signals.done.connect(_restore)
        signals.failed.connect(_restore)
    task = Task(fn, signals)
    _LIVE_TASKS.add(task)

    def _release(*_):
        _LIVE_TASKS.discard(task)

    signals.done.connect(_release)
    signals.failed.connect(_release)
    QThreadPool.globalInstance().start(task)
    return signals
