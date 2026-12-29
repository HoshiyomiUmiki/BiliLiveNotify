"""任务隔离。池随引擎复用，不让退出时的慢网络阻塞桌面程序。"""
import threading
import queue
from contextlib import contextmanager

_local = threading.local()


class Superseded(BaseException):
    """跨过业务异常重试和降级，由工作线程边界统一处理。"""


def checkpoint():
    valid = getattr(_local, "valid", None)
    if valid and not valid():
        raise Superseded()


@contextmanager
def scope(valid):
    previous = getattr(_local, "valid", None)
    _local.valid = valid
    try:
        checkpoint()
        yield
    finally:
        _local.valid = previous


class Workers:
    def __init__(self, kind, limit):
        self.tasks = queue.Queue()
        self.kind = kind
        self.limit = limit
        self.count = 0
        self.busy = 0
        self.lock = threading.Lock()

    def submit(self, fn, *args):
        # 仅由调度器持锁提交。每个房间同类最多一项在途。
        with self.lock:
            if self.busy >= self.count and self.count < self.limit:
                thread = threading.Thread(target=self._run, daemon=True,
                                          name=f"notify-{self.kind}-{self.count}")
                thread.start()
                self.count += 1
            self.busy += 1
            self.tasks.put((fn, args))

    def _run(self):
        while True:
            fn, args = self.tasks.get()
            try:
                fn(*args)
            finally:
                with self.lock:
                    self.busy -= 1
                self.tasks.task_done()
                del fn, args
