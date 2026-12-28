# B站直播通知 · BiliLiveNotify

把 B 站直播间开播 / 下播、UP 主新动态通知到 **QQ 官方机器人** 的 Windows 桌面程序。
它由原来的 `notify.py` 脚本重做而来：保留脚本的全部通知能力，并升级为可配置多机器人、多直播间、带首次运行引导的 GUI 程序。

![界面预览](docs/screenshots/dashboard.png)

| 设置 · @全体 / 通知方式 | 设置 · 浏览器 | 直播间编辑 |
| --- | --- | --- |
| ![设置](docs/screenshots/settings-atall.png) | ![浏览器](docs/screenshots/settings-browser.png) | ![直播间](docs/screenshots/room-dialog.png) |

## 第一次使用先看：解除 Windows 的下载来源拦截

本程序没有购买 Microsoft 信任的代码签名证书，所以从浏览器下载的 zip 解压后运行时，Windows 可能弹出「Microsoft Defender SmartScreen 已保护你的电脑」。这是 Windows 给「来自 Internet 的未签名程序」的提醒，只需处理一次：

1. **推荐**：下载 zip 后、解压前，右键 zip → 属性 → 勾选「解除锁定」→ 确定，再解压并运行。
2. 已经解压：先双击本文件夹里的 `首次使用-解除Windows拦截.cmd`（会清除本文件夹及子文件夹里所有文件的 `Zone.Identifier` 下载标记），完成后再启动 `BiliLiveNotify.exe`。

上述操作只清除文件「来自 Internet」的标记，不关闭 Defender、不加白名单。若想在所有电脑上彻底避免该提示，需要用受信任的 Authenticode 证书给 EXE 签名；构建脚本支持通过 `BILI_SIGNTOOL`、`BILI_SIGN_PFX`、`BILI_SIGN_PASSWORD` 环境变量提供证书。

## 功能一览

- **多机器人**：可以绑定多个 QQ 官方机器人（不同 AppID / AppSecret，可来自不同主 QQ 号）。每个机器人有独立的 token、发送序号与群组。
- **多直播间**：主界面直接填直播间号添加监听，自动查询 UP 主、UID、标题、封面；每个直播间可以指定负责发送的机器人，并可选择只发该机器人的部分 QQ 群。
- **开播 / 下播通知**：轮询 B 站直播间状态，支持自定义开播 / 下播文案模板与封面图；开播提醒可单独开启 @全体。
- **B 站动态通知**：动态轮询、卡片长图渲染、转发 / 图文 / 专栏等动态解析；可设置只保留文字、原图或渲染卡片；自动跳过 B 站开播后自动生成的「直播中」动态（`DYNAMIC_TYPE_LIVE_RCMD`）。
- **新视频提醒**：B 站投稿后生成的 `DYNAMIC_TYPE_AV` 动态会从普通动态中拆出，作为独立的新视频提醒类别（有自己的开关、模板与 @全体 选项，默认模板带视频标题与视频地址）。可分别开关直播、普通动态、新视频三类通知。
- **提醒时 @全体**：开播提醒、动态提醒、新视频提醒分别可在「设置 → 通知与模板」设置全局默认开关，并可在每个直播间的编辑框里用「跟随全局 / 开启 / 关闭」单独覆盖。@全体 采用 QQ 官方 Markdown 消息：图片在上 → `<qqbot-at-everyone />` → 文案；失败会自动降级为不带 @ 的普通图文。需把机器人设为群管理员，同一机器人在同一 QQ 群每个自然日最多 @全体 一次；程序会在发送前预留当日名额，发送成功或结果不确定时才写入 `state.json` 的 `at_all_usage`，明确被 QQ 拒绝（如 400）则释放名额。模板里的外部文本（UP 名、标题、动态正文等）会做 Markdown 转义，且原文中的 `@全体` 标签会被移除，不能借文案绕过开关或每日额度。
- **图文合并**：默认把图片和文案合并为同一条 QQ Markdown 消息（图片在上、文案在下，`msg_type=2`）；开播/下播、动态、新视频及补发队列全部生效。发送失败时降级为原图+文案（同一条 Markdown），再降级为纯文字。QQ 的 `msg_type=7` 富媒体消息不显示 `content` 文案，因此程序不用它承载图文合并。
- **可靠发送**：每群独立重试；DNS / 超时、以及 HTTP 408/425/429/500/502/503/504 等临时故障会自动重试 token 和接口；部分群失败的开播/下播/动态通知会进入待补发队列，之后自动补发。动态测试优先从 feed 取数据，feed 临时失败会回退详情接口，不会把「暂时没取到」误当成「没有新动态」。
- **浏览器支持**：自动定位 Google Chrome / Microsoft Edge / Mozilla Firefox，可手动选择 exe；自动测试无头截图。动态通知优先使用浏览器渲染卡片。 v1.1.5 修复后台任务被过早回收，导致「自动检测浏览器」一直停在检测中、下拉列表里也没有手动选择项的问题。 v1.1.6 修复多个数据目录并存时，空的默认配置顶替旧配置导致看起来回到初始状态的问题。 **v1.1.7 更新内容**：修复超长 B 站 UID（超过 32 位整数）在直播间编辑中溢出报错、无法保存的问题，并避免直播间列表长 UID 被截断；修复动态/开播等图文合并消息只显示图片、不显示文案的问题；修复「发送测试动态卡片」时 B 站详情接口返回 detail -352 导致失败的问题——测试动态改为优先从 UP 主动态 feed 获取（与真实动态轮询一致），留空 ID 会自动选择最新一条，只有 feed 中找不到指定动态时才回退详情接口，并给出可读的失败提示。 **v1.1.8 更新内容**：修复 P1 自检问题：动态通知部分群失败后不补发、@全体 每日额度可被标题/正文注入绕过并误消耗、数据目录指针固定、HTTP 429/5xx 不重试，以及 feed 临时失败被误判为无动态/测试直接失败的问题。
- **首次运行引导**：欢迎 → 官方机器人 → QQ 群 → 直播间 → 浏览器 → 完成，逐步填入并验证。
- **设置中可重新绑定**：修改机器人凭据、替换绑定的机器人、增删 QQ 群与直播间、更换负责机器人、重新指定群范围。
- **桌面体验**：Windows 11 风格浅色界面、系统托盘、最小化到托盘、开机自启、单实例、运行日志、配置备份、旧脚本配置导入。v1.1.4 起所有可勾选项都显示清晰的圆角方框与勾号（包括直播间发送群列表、群捕获列表），并略微加大了每个选项的上下间距。

## 运行环境

- Windows 10 / Windows 11，64 位（x64）
- 无需安装 Python、Qt 或浏览器：`BiliLiveNotify.exe` 是自包含的单文件程序。
- 单文件版运行时在启动目录临时解压（`--runtime-tmpdir .`，资源管理器双击时就是 EXE 所在目录），不依赖 `%TEMP%`；请把 EXE 放在有写权限的目录（不建议直接放进 `C:\Program Files`）。若该目录也不可写，可改用发布包里的 `BiliLiveNotify-portable\BiliLiveNotify.exe`（免解压便携版，必须保留同目录的 `_internal` 文件夹）。
- 通知纯文字不依赖任何浏览器；要让动态以卡片图片发送，需本机安装 Chrome、Edge、Firefox 中至少一种。
- QQ 官方机器人需要添加到 QQ 群；要主动推送消息，群主需在群设置里打开「机器人主动在群聊内发言」。

## 快速开始

1. 双击 `BiliLiveNotify.exe`。首次启动会自动打开引导。
2. **官方机器人**：到 [QQ 开放平台](https://q.qq.com/) 创建/选择机器人，复制 `AppID` 和 `AppSecret`，点「添加官方机器人…」并验证。程序会调用 QQ 接口校验凭据。可添加多个机器人；「主 QQ 号」只是备注，不会收集 QQ 密码。
3. **QQ 群**：选中机器人 →「开始监听」→ 按提示把机器人拉到群里并 @ 它一次。程序会捕获该机器人对应的 `group_openid`；再点「发送测试」确认主动消息权限。不同机器人的 `group_openid` 不能混用，换绑 AppID 后需要为新机器人重新捕获群。
4. **直播间**：填直播间号（例如 `12345`）→「获取信息」→ 选择负责的机器人 → 勾选该机器人下要接收通知的群 → 选择开播 / 动态开关，完成添加。
5. **浏览器**：点「自动检测浏览器」或「手动指定」，再用「测试截图」确认卡片能渲染。留空自动选择时按 Chrome → Edge → Firefox 顺序回退。
6. **完成**：可选开机自启；点完成后开始监听并进入主界面。

之后可在「设置」中修改轮询间隔、通知模板、动态/视频开关、@全体 全局开关、`combine_media_text`、`skip_live_rcmd`、浏览器、数据导入等。也可以在主界面 /「直播间」页随时新增直播间、更换机器人或群，或在编辑直播间时单独覆盖该直播间的通知类型与 @全体 设置。

### 浏览器支持说明

- Chrome / Edge 使用 `--headless=new` 无头截图，已在本机实测成功。
- Firefox 使用 `--headless --no-remote -profile <临时目录> --screenshot ...`；检测、设置与命令生成已包含，首次使用请在设置里点「测试截图」。
- 使用临时独立用户目录，不需要改你日常浏览器的设置。
- 找不到浏览器或截图失败时，动态通知会降级为原图+文案，再退化为纯文字；直播通知仍正常发送。

## 数据与安全

所有数据默认保存在：

```
%APPDATA%\BiliLiveNotify\
  config.json        配置（机器人、群、直播间、设置）
  state.json         运行状态（开播状态、动态基线、待补发队列）
  app.log            滚动日志
```

- 如果 `%APPDATA%` 不可写（受限账户、安全策略或沙箱环境），程序会依次自动回退到 `%LOCALAPPDATA%\BiliLiveNotify`、**程序旁的 `BiliLiveNotifyData`**、`%USERPROFILE%\.bililive-notify`、`%TEMP%\BiliLiveNotifyData`。首次会优先使用已配置机器人、群、直播间数量最多的候选目录（全部为空时按上述顺序取第一个可写目录），并把选择写入 `%LOCALAPPDATA%\BiliLiveNotify\data-dir.txt` 数据目录指针；以后固定沿用该目录，不会再因为别处出现了配置更多或更少的新配置而切换。若指针目标消失或不可写则自动重新选择并更新指针。实际使用哪个目录可看启动日志的 `data_dir=`，也可以用 `--data-dir <目录>` 固定指定。
- 临时截图 / 渲染目录优先 `%TEMP%\BiliLiveNotify`，不可写时回退到数据目录下的 `tmp`（截图完成后自动清理）。
- `AppSecret` 使用 **Windows DPAPI** 加密保存（只允许当前 Windows 用户解密），配置里不会保存明文；日志不会打印密钥 / token。
- 备份配置时可以复制整个数据目录；换到另一个 Windows 用户或电脑后，DPAPI 密文无法解密，需要重新填写 AppSecret。
- 程序不会修改你原来的 `qqbot-bili-notify` 脚本和配置，可用 `--data-dir <目录>` 指定独立数据目录。
- `主QQ号` 字段仅用于在界面区分机器人（QQ 开放平台允许不同 QQ 号创建不同机器人）；实际调用使用官方机器人 AppID / AppSecret，不需要提供主 QQ 密码。
- 单实例运行：再次双击 EXE 会提示程序已在运行。

## 从旧脚本迁移

「设置 → 数据」或首次引导的欢迎页里有「从旧版脚本导入」。程序会读取 `%USERPROFILE%\qqbot-bili-notify\config.json` / `state.json`，把它映射成新版的机器人、群、直播间、模板、动态设置、状态和待补发队列。

> ⚠ 旧脚本的计划任务 `QQBotBiliNotify` 不会被新版程序自动删除或禁用。如果它仍在运行，两个程序会同时推送重复消息。请先在「任务计划程序」禁用旧任务（或在管理员终端执行 `schtasks /change /tn QQBotBiliNotify /disable`），再在新程序里启动监听。旧文件不会被删除，可随时回退。

## 命令行参数

```
BiliLiveNotify.exe                 正常启动
BiliLiveNotify.exe --minimized     启动后最小化到托盘（开机自启用）
BiliLiveNotify.exe --data-dir D:\x 使用指定数据目录
BiliLiveNotify.exe --no-onboarding 首次启动也不显示引导（调试 / 测试）
BiliLiveNotify.exe --debug         输出更详细的日志
BiliLiveNotify.exe --version       显示版本
```

## 常见问题

- **发送测试报权限错误 / 40034105**：群主在 QQ 群设置里打开「机器人主动在群聊内发言」；再确认机器人已在本群、AppID 与群 `group_openid` 属于同一个机器人。
- **发送测试动态报 `detail code=-352`**：v1.1.7 已修复。测试动态现在优先从该 UP 主的动态 feed 获取（真实轮询用的同一接口）；动态 ID 留空会自动选最新一条。只有 feed 中找不到你填写的旧 ID 时才尝试 detail，失败会提示改用留空方式。
- **收不到开播通知**：确认直播间已启用、负责机器人已启用、该机器人至少绑定一个群且群已勾选；看「运行日志」；在「总览」点「立即检测」。
- **群 `group_openid` 怎么来**：官方机器人没有列出全部群的接口，需要在引导/群组页开启监听，然后机器人在群里被 @ 一次；程序会从事件中捕获 openid。
- **测试通知发到哪**：测试只发给当前选中的机器人下勾选的一个群，避免打扰全部群；确认无误再保存配置。
- **重复通知**：检查旧脚本任务 `QQBotBiliNotify` 是否仍在运行；检查是否重复添加了同一个直播间。
- **更换机器人**：在「机器人」页编辑机器人凭据，或「直播间」编辑里重新选择负责机器人。AppID 变化后原机器人的群 openid 不再有效，需要在群组页用新机器人重新捕获。
- **开机自启**：在「设置 → 通用」打开「开机自动启动」；程序通过 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 注册，无需要管理员权限。
- **@全体 不生效或被降级**：先确认机器人已在目标群被设为管理员（群设置 → 聊天信息 → 群机器人 → 本机器人 → 管理）；每个机器人每个群每个自然日（UTC+8）只能 @全体 一次，程序会记录在 `state.json`。如果当天已使用过，或 Markdown/素材上传失败，会自动降级为普通提醒（不会重复 @全体）。下播提醒按 QQ 平台能力限制不使用 @全体。
- **Firefox 截图失败**：Firefox 首次指定临时 profile 启动可能较慢，可点几次「测试截图」；或改用已安装的 Chrome / Edge。无浏览器仍可发纯文字和原图。
- **最小化到托盘后找不到图标**：Windows 11 默认把新托盘图标收进右下角的 `^` 里：点击 `^`，找到蓝色铃铛图标，可把它拖到任务栏外固定。v1.1.3 修复了从带「低完整性级别（Low Mandatory Level）」标签的目录（如某些工作区/沙箱目录）运行时 Windows 拒绝托盘注册（Win32 错误 5）的问题：发布用 EXE 现在在构建时设为 Medium 完整性。若仍提示无法创建，请把 EXE 解压到普通文件夹（如桌面）再运行；受限环境下程序不会隐藏窗口，会提示可选「最小化到任务栏」或「退出程序」。
- **首次引导重复弹出**：v1.1.2 修复了 `onboarding_done` 字段读取位置错误；首次引导只在第一次启动自动出现一次——完成、点「稍后设置」或直接关闭后都不再自动弹，可在「设置 / 帮助」里手动重新打开。
- **启动弹窗 `Could not create temporary directory!`**：v1.1.1 起单文件版改为在启动目录解压（`--runtime-tmpdir .`），不再依赖 `%TEMP%`。请确保 EXE 所在目录有写权限（可把 EXE 换到普通用户文件夹再双击）；如果仍受安全策略限制，请使用 `BiliLiveNotify-portable\BiliLiveNotify.exe` 便携版。
- **数据备份**：复制数据目录（默认 `%APPDATA%\BiliLiveNotify`；如果日志里 `data_dir=` 显示的是回退目录，则复制那个目录）到目标电脑的同一用户目录即可；如果换用户需要重填 AppSecret（DPAPI 限制）。

## 从源码运行 / 构建

```powershell
cd bili-live-notify-app
# 需要 Python 3.14 x64（源码开发）；运行 EXE 不需要 Python
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe main.py --debug
# 运行测试
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
# 一键打包（先跑测试 → PyInstaller onefile + 便携目录版 → release 目录 → ZIP + SHA256）
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

产物：

```
release\BiliLiveNotify.exe                 可直接分发的单文件 EXE
release\README.md                          本说明
release\SHA256.txt                         校验值
release\首次使用-解除Windows拦截.cmd        清除下载来源标记（已放入两个 zip）
release\BiliLiveNotify-v1.1.8-win64.zip    以上文件打包
release\BiliLiveNotify-portable\           便携目录版（免解压，需保留 _internal）
release\BiliLiveNotify-v1.1.8-win64-portable.zip  便携目录版压缩包
```

### 源码结构

```
main.py                         入口（单实例、托盘、日志、首次引导）
bilinotify\
  __init__.py                   应用名 / 版本
  core\
    models.py                   配置/状态数据模型与校验
    storage.py                  原子读写、DPAPI 密钥
    qq.py                       QQ 官方机器人 API + 重试 + token 缓存
    bilibili.py                 B 站直播间 / 动态 / WBI 请求
    screenshot.py               动态卡片 HTML、Pillow 裁白
    browser.py                  Chrome/Edge/Firefox 定位、无头截图
    capture.py                  群 group_openid 捕获（Gateway WebSocket）
    engine.py                   调度、直播/动态、路由、待补发队列
    scheduler.py                开机自启 / 旧任务检测
    legacy.py                   旧脚本配置导入
    paths.py / dpapi.py / logutil.py
  ui\
    main_window.py              侧边栏 + 7 个页面 + 托盘
    onboarding.py               六步首次运行引导
    pages.py                    仪表盘 / 直播间 / 机器人 / QQ 群组
    pages_settings.py           设置 / 日志 / 帮助
    dialogs.py                  机器人、直播间、群捕获、发送测试对话框
    browser_panel.py            浏览器自动检测与测试
    widgets.py / theme.py / icon.py / workers.py
tests\test_core.py              核心单元测试（33 项，含 @全体/新视频分类、数据目录指针、动态补发、HTTP 重试与自启命令）
tests\test_ui_regressions.py    UI 回归测试（8 项，含首次引导、托盘失败提示与回退）
docs\screenshots\                README 用的脱敏界面预览
build.ps1 / version_info.txt    打包脚本与版本信息
requirements*.txt               依赖
```

## 已知边界

- 一个直播间配置对应一个负责机器人（可把多个直播间分配给同一个机器人；该机器人可发到多个群）。如需同一房间由两个机器人发，可等后续版本支持多机器人频道。
- QQ 官方机器人只有在**群管理员**身份下才能使用 `<qqbot-at-everyone />`，且同一机器人同一群每个自然日（UTC+8）只有一次 @全体额度；额度按日期记录在本机 `state.json`。删除/重建数据目录或换电脑后会丢失本地用量记录，请避免同一天在多个副本中重复 @全体。下播提醒不使用 @全体。
- QQ 官方主动消息受平台频率/额度限制；大量直播间请合理设置轮询间隔（默认直播 10 秒、动态 60 秒，最小直播 5 秒 / 动态 30 秒）。
- 自动启动使用当前用户的 `HKCU` Run 项，不开机启动服务，不需要管理员权限。
- 构建机为 Windows 11 x64；Qt / PySide6 官方支持 Windows 10/11 x64，程序未使用 Win11 专属 API，Windows 10 使用同一份 EXE。

## 许可证

本项目使用 [MIT 许可证](LICENSE)。
