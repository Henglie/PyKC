# Python 快拆（PyKC）

> 全能型 Python 打包程序解包与源码还原工具：拖进去，自动识别打包器与 Python 版本，解包并还原出源码。Windows / macOS / Linux 全平台，网页界面。

<!-- 截图占位：主界面（拖放区 + 一键拆解）。启动后在浏览器主界面截，放 介绍图片/ 目录 -->

## 功能

- **智能适配，一键拆解**：拖入 exe/elf/zipapp/pyz，自动识别 PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka，自动判定 Python 版本，解包并还原源码；主 pyc 源码直接在网页预览
- **双下载**：「下载解包文件」与「下载源码文件」一键分开拿
- **进度反馈**：长任务在「一键拆解」按钮上方实时进度条，分阶段状态可见
- **手动模式**：懂行的用户可自选解包工具与反编译器（uncompyle6 / decompyle3 / pycdc / pylingual），按自己的理解重跑
- **反编译链**（集成成熟开源项目，本地运行）：
  - pyinstxtractor-ng — PyInstaller 解包
  - uncompyle6 — Python 2.7–3.8 还原
  - decompyle3 — Python 3.7–3.8 还原（质量更优）
  - pycdc（Decompyle++）— 3.9+ 本地兜底
  - pylingual（本地部署）— 3.7–3.13，还原质量最好
- **纯本地处理**：解包与反编译全部在本机完成，文件不出门（首次装配工具链需联网下载）

## 界面预览

<p align="center">
  <img src="介绍图片/主界面.png" alt="Python 快拆主界面" width="80%" />
</p>
<p align="center"><i>拖入即拆：智能适配 + 源码预览 + 双下载</i></p>

## 安装与运行

需要 Python 3.11+（3.11 / 3.12 最佳）：

1. 双击 `点我启动.py`（macOS/Linux 终端执行 `python3 点我启动.py`）
2. 首次启动自动装配工具链（pip 依赖 + 外部工具，见 NOTICE），之后全程离线
3. 浏览器自动打开 `http://127.0.0.1:8765`，拖入文件即可

## 更新日志

### v0.0.1（内测）

- 首个内测版：智能适配一键拆解、多打包器识别、四反编译器、网页预览、双下载、进度条、手动模式。

## 开源协议与第三方许可

本项目采用 [MIT](LICENSE) 协议。集成的第三方项目及其许可证见 [NOTICE](NOTICE)（其中反编译工具多为 GPL 系，经独立进程调用、单独分发并保留原许可）。

## 作者

恒烈（Henglie / EternalBlaze） · github.com/Henglie/PyKC
