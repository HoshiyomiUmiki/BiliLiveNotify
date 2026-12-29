"""通知状态和本机记录。诊断仅导出固定字段，不复制原始日志。"""
import json
import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)
from .. import APP_VERSION
from . import widgets
from .pages import _table


class ActivityPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.engine = win.engine
        self.store = win.store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        title = widgets.PageHeader("通知中心", "最近 200 条群通知结果保存在本机。发送成功表示接口已接受。")
        export = widgets.button("导出脱敏诊断")
        export.clicked.connect(self.export)
        title.add_action(export)
        layout.addWidget(title)
        self.summary = widgets.label("", "hint", wrap=True)
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        self.history = _table(["时间", "主播", "类型", "群", "结果"])
        self.pending = _table(["主播", "群", "类型", "已重试", "到期时间"])
        self.bots = _table(["机器人", "最近状态"])
        self.rooms = _table(["主播", "直播检查", "动态检查", "发送目标"])
        for table, name in [(self.history,"通知历史"), (self.pending,"待补发"),
                            (self.bots,"机器人"), (self.rooms,"检查状态")]:
            self.tabs.addTab(table, name)
        layout.addWidget(self.tabs, 1)
        self.cancel = widgets.button("取消选中的补发")
        self.cancel.clicked.connect(self.cancel_selected)
        layout.addWidget(self.cancel, 0, Qt.AlignRight)
        self.tabs.currentChanged.connect(lambda i: self.cancel.setVisible(i == 1))
        self.cancel.hide()
        self.ids = []
        self.previous = {}

    def _rows(self, table, rows):
        if self.previous.get(table) == rows:
            return
        self.previous[table] = rows
        table.clearSelection()
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                table.setItem(i, j, item)

    def refresh(self):
        cfg = self.store.config
        state = self.store.state_copy()
        checks, bots = self.engine.health()
        def status(rid, kind):
            record = checks.get((rid, kind))
            if not record:
                return "暂无记录"
            return record[0] + " " + time.strftime("%H:%M:%S", time.localtime(record[1]))
        rooms = {r["id"]: r for r in cfg["rooms"]}
        from ..core.models import target_groups
        self._rows(self.rooms, [(r.get("up_name") or r["room_id"], status(rid, "live"),
                                 status(rid, "dynamic"), len(target_groups(cfg, r)))
                                for rid, r in rooms.items()])
        self._rows(self.bots, [(b.get("name") or "未命名", bots.get(b["id"], "未验证")
                               if b.get("enabled", True) else "已禁用") for b in cfg["bots"]])
        self._rows(self.history, list(reversed(state.get("history", []))))
        ids, rows = [], []
        for rid, rs in state["rooms"].items():
            for item in rs.get("pending", []):
                ids.append((rid, item.get("_pid")))
                rows.append((rooms.get(rid, {}).get("up_name") or "未知",
                             item.get("name") or "未命名群",
                             {"open":"开播","close":"下播","video":"视频"}.get(item.get("kind") or item.get("key"), "动态"),
                             item.get("attempts", 0), time.strftime("%H:%M:%S", time.localtime(float(item.get("expires", 0))))))
        if ids != self.ids:
            self.pending.clearSelection()
        self.ids = ids
        self._rows(self.pending, rows)
        self.summary.setText(f"待补发 {len(rows)} 条    ·    未验证表示尚无实际发送结果。诊断文件不含账号、群、配置内容或消息正文。")

    tick = refresh

    def cancel_selected(self):
        row = self.pending.currentRow()
        if not self.pending.selectedItems() or not 0 <= row < len(self.ids):
            self.win.show_toast("请先选择一条待补发消息")
            return
        rid, pid = self.ids[row]
        if not widgets.confirm(self, "取消补发", "确定取消此消息？已经发出的请求无法撤回。"):
            return
        result = self.engine.cancel_pending(rid, pid)
        self.win.show_toast("已取消补发" if result else "消息正在发送或已处理")
        self.refresh()

    def report(self):
        cfg = self.store.config
        checks, bots = self.engine.health()
        return {"version": APP_VERSION, "running": self.engine.is_running(),
                "bot_count": len(cfg["bots"]), "room_count": len(cfg["rooms"]),
                "group_count": len(cfg["groups"]), "pending_count": len(self.ids),
                "bot_status": [bots.get(b["id"], "未验证") for b in cfg["bots"] if b.get("enabled", True)],
                "checks": [{"kind": key[1], "result": val[0]} for key, val in checks.items()],
                "intervals": [int(cfg["settings"][k]) for k in ("poll_interval","dynamic_poll_interval")]}

    def export(self):
        file, _ = QFileDialog.getSaveFileName(self, "导出脱敏诊断", "diagnostics.json", "JSON (*.json)")
        if not file:
            return
        try:
            with Path(file).open("x", encoding="utf8") as f:
                json.dump(self.report(), f, ensure_ascii=False, indent=2)
            self.win.show_toast("已导出诊断报告")
        except FileExistsError:
            widgets.warn(self, "文件已存在", "为防止覆盖其他数据，请选择新文件名。")
        except OSError as exc:
            widgets.warn(self, "导出失败", str(exc))
