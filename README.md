![即刻 · Jike-Downloader，Windows 夸克网盘下载工具](docs/images/banner.svg)

<p align="center">
  <a href="https://github.com/Humbleboo/Jike-Downloader/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/Humbleboo/Jike-Downloader?label=Release&amp;color=1877ed"></a>
  <a href="https://github.com/Humbleboo/Jike-Downloader/releases"><img alt="发行附件累计下载量" src="https://img.shields.io/github/downloads/Humbleboo/Jike-Downloader/total?label=Downloads&amp;color=0b947d"></a>
  <a href="https://github.com/Humbleboo/Jike-Downloader/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/Humbleboo/Jike-Downloader?style=flat&amp;label=Stars&amp;color=e79a22"></a>
  <a href="LICENSE"><img alt="GPL-3.0-only" src="https://img.shields.io/badge/License-GPL--3.0--only-6554cd"></a>
</p>

<p align="center"><strong>目前仅支持夸克网盘。</strong> 支持文件预览、批量下载和断点续传。</p>

<p align="center">
  <strong><a href="https://github.com/Humbleboo/Jike-Downloader/releases/latest/download/Jike-Downloader-Windows-x64.zip">便携版 ZIP（推荐）</a></strong> ·
  <a href="https://github.com/Humbleboo/Jike-Downloader/releases/latest/download/Jike-Downloader-Windows-x64.exe">单文件 EXE</a> ·
  <a href="https://github.com/Humbleboo/Jike-Downloader/releases/latest">发布说明</a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> · <a href="#网盘支持">网盘支持</a> · <a href="#下载原理">下载原理</a> · <a href="MVP.md">使用手册</a> · <a href="https://github.com/Humbleboo/Jike-Downloader/issues">反馈问题</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/transfer-dark.png">
  <img src="docs/images/transfer.png" alt="即刻的夸克网盘下载队列，底部显示实时速度、进度和连接监控入口">
</picture>

<p align="center"><sub>界面截图使用示例数据。实际速度取决于账号、服务端策略和网络状况。</sub></p>

## 网盘支持

| 网盘 | 当前状态 | 可用功能与后续方向 |
| --- | --- | --- |
| **夸克网盘** | **已支持** | 扫码登录、目录浏览、文件预览、多选下载、断点续传与校验 |
| 百度网盘 | 暂未支持 | 未来可能接入，尚无确定的上线时间 |
| 其他网盘 | 暂未支持 | 欢迎在 [Issues](https://github.com/Humbleboo/Jike-Downloader/issues) 里说明你希望支持的网盘和使用场景 |

即刻由 [Humbleboo](https://github.com/Humbleboo) 独立开发，与夸克官方无关联。请仅下载有权访问的内容，并遵守服务条款。

## 快速开始

需要 **Windows x64 和 Microsoft Edge**。使用发布包无需安装 Python。当前程序未签名，可在[发布页](https://github.com/Humbleboo/Jike-Downloader/releases/latest)核对来源和 SHA-256。

1. **打开即刻**。完整解压 ZIP，保留旁边的 `_internal` 文件夹，双击 `即刻.exe`。单文件 EXE 启动时需要在可写的工作目录临时解压。
2. **登录夸克**。点左下角「登录 / 切换账号」，用夸克 App 扫码确认。扫码不可用时可选「浏览器登录」。
3. **选择文件**。进入「夸克网盘」，双击文件夹进入目录，按空格预览选中的文件。核对保存目录后点「开始下载」。多个文件可点「多选」勾选，再点「批量下载」。
4. **继续或查看结果**。中断后进入「正在下载」，选中任务并点「继续下载」。完成的文件会出现在「已下载」。若找不到旧任务，先切回原保存目录。

| 网格预览 · 多选文件 | 深色列表 · 批量下载 |
| :---: | :---: |
| ![夸克网盘网格视图，选中视频和音频](docs/images/grid.png) | ![深色模式下的列表多选与批量下载按钮](docs/images/files.png) |

## 下载原理

**为什么多路下载有时更快？** 当单个请求没能用满带宽时，同时读取不同区间，能让其他请求在某一路等待响应时继续收数据。如果总带宽或服务端的整体速率已经达到上限，继续加并发可能只会增加等待和重试。

| 阶段 | 即刻如何处理 | 对应源码 |
| --- | --- | --- |
| ① 确认文件 | 用当前账号获取所选文件的下载链接，先读取 1 字节，检查服务器返回的区间和文件大小。 | [drive.py](drive.py) · [transfer.py](transfer.py) |
| ② 并行读取 | 使用 HTTP Range 请求不同字节区间。智能模式从最多 32 路起步，结合有效速度和失败情况调整后续请求数。 | [AdaptiveLimit](transfer.py#L131) |
| ③ 动态分片 | 根据近期速度调整每次请求的数据量，通常在 128 KiB 到 2 MiB 之间。临近结束时缩小分片，减少等待最后几路的时间。 | [Scheduler](transfer.py#L177) |
| ④ 保存断点 | 每完成 512 KiB 就记录该块的 SHA-256，文件末尾按实际长度保存。恢复时重读并检查已保存的块，只补缺失或校验失败的部分。 | [断点恢复](transfer.py#L245) |
| ⑤ 完成校验 | 文件大小和本地分片通过检查后，若有远端校验值，MD5 或 CRC64 任一匹配即可通过。两者都缺失时标记为仅本地校验。 | [校验与异常处理](MVP.md#校验异常) |

### 怎么选并发上限

<table>
<tr>
<td width="36%"><img src="docs/images/lanes.png" alt="连接监控示例，232 个活动请求，目标和上限均为 256"></td>
<td valign="top">

**先用默认智能模式。** 256 路是单个文件的分片请求上限。批量任务按顺序执行，一次下载一个文件。

**下载时看「连接监控」。** 每格代表一个分片请求位置。绿色表示正在接收，蓝色正在等待，橙色偏慢，红色停滞，灰色空闲。悬停可查看速度和重试次数。

**速度波动时看「网络诊断」。** 快速检测只测连通性。深度测速会实际读取文件数据，完整一轮约消耗 122 MiB 流量。报告会推荐档位，由你决定是否调整。

[查看测速方法与推荐依据](MVP.md#快速检测与深度测速)

</td>
</tr>
</table>

## 常见问题

<details>
<summary>能直接粘贴夸克分享链接，或一次下载整个文件夹吗？</summary>

当前从已登录账号的网盘目录选择文件。对于有权下载的分享内容，可先在夸克官方页面转存到自己的网盘，再回到即刻刷新。暂不支持直接解析分享链接或批量下载整个文件夹。

</details>

<details>
<summary>为什么显示校验异常？需要立即重下吗？</summary>

先点「处理异常」查看校验报告。可以保留副本、稍后处理或确认重新下载。若 MD5 和 CRC64 的结论不同，报告会分别列出结果。完整性校验不能证明文件来源安全。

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
