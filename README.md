# Python 快拆（PyKC）

> 全能型 Python 打包程序解包与源码还原工具：拖进去，自动识别打包器与 Python 版本，解包并还原出源码。Windows / macOS / Linux 全平台，网页界面。

<!-- 截图：主界面在浏览器打开后截拖放+一键拆解区域；结果态在拆解完成后截 -->

## 功能

- **智能适配，一键拆解**：拖入 exe/elf/zipapp/pyz/pyc，自动识别 PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka，自动判定 Python 版本（2.0–3.14 魔数表），解包并还原源码；主 pyc 源码直接在网页预览（语法着色、一键复制）
- **双下载**：「下载源码文件」与「下载解包文件」一键分开拿
- **进度反馈**：长任务在「一键拆解」按钮上方实时进度条，分阶段状态与当前文件可见，可随时取消
- **最近任务**：刷新或重开页面不丢结果，一键恢复预览与下载；不用的工作区一键清理（送回收站）
- **手动模式**：懂行的用户可自选解包工具与反编译器（uncompyle6 / decompyle3 / pycdc / pylingual），按自己的理解重跑
- **反编译链**（集成成熟开源项目，本地运行，自动按版本选优）：
  - pyinstxtractor-ng — PyInstaller 解包（含加密归档）
  - decompyle3 — Python 3.7–3.8 还原（优选）
  - uncompyle6 — Python 2.4–3.8 还原
  - pycdc（Decompyle++）— 3.9+ 本地兜底
  - pylingual（本地部署，可选装配）— 3.7–3.13，还原质量最好
  - pydisasm — 全版本反汇编兜底
- **纯本地处理**：解包与反编译全部在本机完成，文件不出门（首次装配工具链需联网；离线包自带依赖，全程无网可用）

## 界面预览

<p align="center">
  <img src="介绍图片/主界面-浅色.png" alt="Python 快拆主界面（浅色）" width="80%" />
</p>
<p align="center"><i>拖入即拆：智能适配 + 源码预览 + 双下载（Material 3 · Python 蓝黄主题）</i></p>

## 安装与运行

需要 Python 3.9+（推荐 3.11 / 3.12）：

1. 双击 `点我启动.py`（macOS/Linux 终端执行 `python3 点我启动.py`）
2. 首次启动自动装配工具链（pip 依赖 + 外部工具，见 NOTICE）；离线发行包自带 wheels，无网也能装
3. 浏览器自动打开 `http://127.0.0.1:8765`，拖入文件即可

可选装配（提升 3.9–3.13 还原质量，需下载 GB 级模型）：

```
py 工具/装配.py --pylingual
```

## 常见问题

- **杀毒软件报毒 / Windows Defender 拦截**：工具里的反编译器（尤其本机编译的 pycdc.exe）没有数字签名，容易被启发式误报。本工具只监听 127.0.0.1、文件不出本机，请自行权衡后在杀软里加白名单或恢复被隔离文件。
- **Nuitka 程序能还原吗**：不能。Nuitka 把 Python 编译成 C 再编原生码，字节码都不存在，快拆会明确提示「无法还原」。
- **3.9+ 还原效果一般**：pycdc 的还原常有缩进瑕疵；装配 pylingual 后质量显著提升。
- **cx_Freeze 拖单 exe 没东西**：cx_Freeze 的库在程序目录里，请把整个目录打包成 zip 再拖入（页面会提示）。
- **仅供找回自己的源码**：仅应用于恢复自己丢失源码的程序，其他用途责任自负。

## 更新日志

### v0.0.1（内测）

- 首个内测版：智能适配一键拆解、六类打包器识别（PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka / 裸 pyc）、反编译链自动选优（decompyle3 / uncompyle6 / pycdc / pylingual / pydisasm）、网页源码预览（语法着色）、双下载、进度条与取消、手动模式、最近任务恢复与回收站清理、Material 3 官方组件库 + Python 蓝黄动态主题、中英双语、昼夜跟随系统。

## 开源协议与第三方许可

本项目采用 [GPL-3.0](LICENSE) 协议（与集成的反编译工具链同证，最大化兼容）。集成的第三方项目及其许可证见 [NOTICE](NOTICE)。

## 作者

恒烈（Henglie / EternalBlaze） · github.com/Henglie/PyKC
