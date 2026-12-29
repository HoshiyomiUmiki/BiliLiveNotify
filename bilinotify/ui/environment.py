"""Portable setup, recovery and explicit diagnostic actions."""
import json
import os
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QLineEdit,
                               QInputDialog, QFileDialog, QTableWidgetItem)
from ..core import scheduler, support, transport
from . import widgets
from .pages import _table
from .workers import run_async


class EnvironmentPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.store = win, win.store
        self.results = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = widgets.PageHeader("环境自检", "本地检查不发送消息。完整检测会访问 B 站和 QQ 的公开地址，并测试浏览器截图。")
        self.check = widgets.button("完整检测", "primary")
        self.check.clicked.connect(self.full_check)
        header.add_action(self.check)
        layout.addWidget(header)
        row = QHBoxLayout()
        row.addWidget(widgets.label("接口连接方式"))
        self.proxy = QComboBox()
        self.proxy.addItem("跟随系统代理", "system")
        self.proxy.addItem("直接连接", "direct")
        self.proxy.setCurrentIndex(int(transport.direct))
        row.addWidget(self.proxy)
        save = widgets.button("应用连接方式")
        save.clicked.connect(self.apply_proxy)
        row.addWidget(save)
        row.addStretch()
        self.repair = widgets.button("恢复密钥")
        self.repair.clicked.connect(self.recover_key)
        row.addWidget(self.repair)
        layout.addLayout(row)
        self.table = _table(["检查项目", "检查结果"])
        self.table.verticalHeader().setDefaultSectionSize(34)
        layout.addWidget(self.table, 1)
        layout.addWidget(widgets.label("跨电脑迁移仅导出配置。文件含群标识，请妥善保管。在目标电脑导入后重新填写密钥。", "hint", wrap=True))
        tools = QHBoxLayout()
        for label, action in [("导出迁移文件",self.export),("导入迁移文件",self.restore),
                              ("清理无效自启项",self.clear_stale),("打开数据目录",self.folder)]:
            button = widgets.button(label)
            button.clicked.connect(action)
            tools.addWidget(button)
        layout.addLayout(tools)

    def folder(self):
        os.startfile(str(self.store.data_dir))

    def refresh(self):
        self.results.update(support.local_checks(self.store))
        self.results["系统托盘"] = "已注册" if self.win.tray_usable else "不可用，保留任务栏窗口"
        self.results["网络状态"] = "等待网络恢复" if self.win.engine.offline else "未检测到离线"
        self.table.setRowCount(len(self.results))
        for i,(label,value) in enumerate(self.results.items()):
            for j,text in enumerate((label,value)):
                cell = QTableWidgetItem(str(text))
                cell.setToolTip(str(text))
                self.table.setItem(i,j,cell)

    def full_check(self):
        settings = self.store.config_copy()["settings"]
        self.win.show_toast("正在检查接口与无头截图…")
        def run():
            report = support.network_report()
            report["截图测试"] = support.screenshot_check(settings)
            return report
        def done(report):
            self.results.update(report)
            self.refresh()
            self.win.show_toast("检测完成")
        run_async(run, done, lambda e: self.win.show_toast("检查失败，请查看日志"), busy=self.check)

    def apply_proxy(self):
        value = self.proxy.currentData()
        settings = self.store.config["settings"]
        old = settings.get("proxy_mode","system")
        settings["proxy_mode"] = value
        try:
            self.store.save_config()
        except Exception:
            settings["proxy_mode"] = old
            raise
        self.win.engine.reload()
        self.win.engine.reconnect()
        self.results.clear()
        self.refresh()
        self.win.show_toast("连接方式已更新，已建立的群捕获连接请重新打开。")

    def recover_key(self):
        missing = support.missing_keys(self.store)
        if not missing:
            self.win.show_toast("没有需要恢复的本地密钥。更换密钥请前往机器人页面。")
            return
        bot = missing[0].copy()
        secret, ok = QInputDialog.getText(self, "恢复机器人密钥",
            f"尚有 {len(missing)} 个机器人需要恢复。请填写 {bot.get('name') or bot['id']} 的 AppSecret。\n将通过 QQ 官方接口验证，不向群发送消息。",
            QLineEdit.Password)
        if not ok or not secret.strip():
            return
        def verify():
            try:
                support.verify_key(bot, secret)
                return True
            except Exception:
                return False
        def done(valid):
            if not valid:
                widgets.warn(self,"验证失败","请检查网络、AppID 和密钥。原配置保持不变。")
                return
            support.replace_key(self.store, bot, secret)
            self.win.on_config_changed()
            self.refresh()
            self.win.show_toast("密钥已验证并用当前 Windows 账户加密。")
            if support.missing_keys(self.store):
                self.recover_key()
        run_async(verify, done, busy=self.repair)

    def clear_stale(self):
        entries = scheduler.stale_entries()
        if not entries:
            self.win.show_toast("没有匹配的失效启动项")
        elif widgets.confirm(self,"清理失效启动项","只删除以下已找不到程序的启动项，请先确认磁盘已连接。\n" +
                             "\n".join(entries.values())):
            scheduler.remove_stale(entries)
            self.refresh()

    def export(self):
        target,_ = QFileDialog.getSaveFileName(self,"导出迁移文件","Umiki-Fairy.blnbackup","迁移文件 (*.blnbackup)")
        if not target:
            return
        try:
            with Path(target).with_suffix(".blnbackup").open("x",encoding="utf8") as f:
                json.dump(support.transfer_data(self.store.config_copy()), f, ensure_ascii=False, indent=2)
            self.win.show_toast("迁移文件已生成，未导出密钥、Cookie 或待补发记录。")
        except OSError as exc:
            widgets.warn(self,"导出失败","请选择可写的新文件名。\n"+str(exc))

    def restore(self):
        target,_ = QFileDialog.getOpenFileName(self,"选择自己的迁移文件","","迁移文件 (*.blnbackup)")
        if not target:
            return
        try:
            cfg = support.load_transfer(Path(target))
        except Exception:
            widgets.warn(self,"导入失败","迁移文件无效或不完整，未更改当前配置。")
            return
        if not widgets.confirm(self,"导入并退出",
            f"将替换当前配置，导入 {len(cfg['bots'])} 个机器人、{len(cfg['groups'])} 个群、{len(cfg['rooms'])} 个直播间。\n"
            "将保留本地原文件副本，并重置通知状态。程序会退出，下次启动请恢复密钥。仅导入自己信任的文件。"):
            return
        engine = self.win.engine
        engine.stop()
        if engine._running:
            engine.start()
            self.win.show_toast("仍有任务正在结束，请稍后再试。")
            return
        try:
            support.import_transfer(self.store, cfg)
        except Exception as exc:
            engine.start()
            widgets.warn(self,"导入失败",str(exc))
            return
        self.win.quit_app()
