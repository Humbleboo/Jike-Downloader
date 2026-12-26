<p align="center">
  <img src="docs/images/logo.png" width="88" alt="即刻纸飞机图标">
</p>

<h1 align="center">即刻 · Jike-Downloader</h1>

<p align="center">在 Windows 上管理夸克网盘文件，暂停大文件下载，随时从上次保存的位置继续。</p>

<p align="center">
  <a href="https://github.com/Humbleboo/Jike-Downloader/releases">下载 Windows 版</a> ·
  <a href="MVP.md">使用手册</a> ·
  <a href="#从源码运行">从源码运行</a> ·
  <a href="LICENSE">GPL-3.0-only</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/transfer-dark.png">
  <img src="docs/images/transfer.png" alt="下载队列、实时速度曲线和当前任务的分片进度">
</picture>

<p align="center"><sub>截图使用示例文件和模拟速度。实际速度取决于账号、服务端策略和网络条件。</sub></p>

## 第一次下载

1. 在 [Releases](https://github.com/Humbleboo/Jike-Downloader/releases) 选择 Windows x64 版本。推荐完整解压 `即刻-Windows-x64.zip`，保留 `_internal` 文件夹，双击 `即刻.exe`。单文件版启动时需要在可写的工作目录临时解压。
2. 确认电脑已安装 Microsoft Edge。在左下角点 **登录 / 切换账号**，用夸克 App 扫码确认。
3. 进入 **夸克网盘**，选中文件，核对底部保存目录后点 **开始下载**。要下载多个文件，点 **多选** 并勾选，任务会依次执行。
4. 下载中断后，在 **正在下载** 里选中任务，点 **继续下载**。如果列表为空，先检查是否切回了原保存目录。

> 即刻由 [Humbleboo](https://github.com/Humbleboo) 独立开发，与夸克官方无关联。请仅下载有权访问的内容，并遵守服务条款。当前 Windows 构建未做代码签名，请核对下载来源。

## 文件和传输

| 想做什么 | 在哪里操作 |
| --- | --- |
| 快速找文件 | 切换列表或网格，搜索当前目录。选中文件后按空格预览，再按一次关闭。 |
| 调整下载策略 | 在偏好设置里开关智能并发和动态分片。下载面板的并发上限限制同时发出的分片请求数。 |
| 排查速度波动 | 下载时打开连接监控，查看各路请求的进度和重试次数。空闲时用网络诊断检查连通性。 |
| 处理校验异常 | 打开任务的异常处理面板，选择保留副本、稍后处理或重新下载。详见[校验说明](MVP.md#校验异常)。 |

<details>
<summary>查看深色模式下的文件多选</summary>

![深色模式下勾选多个文件并批量下载](docs/images/files.png)

</details>

## 账号与隐私

登录凭据和网盘目录缓存使用当前 Windows 用户的加密机制保存在 `%LOCALAPPDATA%\HighSpeedDown`。**清除本机登录** 会移除保存的登录状态和目录缓存。下载文件、历史记录和断点留在保存目录中，切换账号后仍可见。

**在网盘中删除会影响云端文件。** 如果只想清理本机队列，请在「正在下载」中选择「删除任务」。反馈问题时，请勿附上 Cookie、登录二维码、下载直链、个人文件名或未脱敏的日志。

## 从源码运行

已在 Windows x64、Python 3.13 上测试。在项目根目录打开 PowerShell，执行以下命令。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 desktop.py
```

### 测试与打包

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -X utf8 -m unittest
.\.venv\Scripts\python.exe -X utf8 package_windows.py
```

构建产物位于 `dist/windows/`。请在运行构建前关闭正在使用该输出目录的程序。源码版默认将文件保存在项目的 `downloads/`，打包版默认使用用户目录下的 `Downloads\即刻`。已有的保存目录设置优先。

## 致谢与许可

开发过程中参考了 [QuarkLite](https://github.com/ZXEB/quarklite)、[quark-dl](https://github.com/HZJ6/quark-dl) 和 [AList](https://github.com/AlistGo/alist) 的实现思路。桌面界面使用 PySide6，异步传输使用 aiohttp。

Copyright © 2026 [Humbleboo](https://github.com/Humbleboo) · 本项目采用 [GNU GPL 第 3 版](LICENSE)（`GPL-3.0-only`）。第三方组件遵循各自的许可协议。
