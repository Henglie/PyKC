# Python 快拆（PyKC）

> 全能型 Python 打包程序解包与源码还原工具：拖进去，自动识别打包器与 Python 版本，解包并还原出源码。Windows / macOS / Linux 全平台，网页界面。

<!-- 截图：主界面在浏览器打开后截拖放+一键拆解区域；结果态在拆解完成后截 -->

## 功能

- **智能适配，一键拆解**：拖入 exe/elf/zipapp/pyz/pyc，自动识别 PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka，自动判定 Python 版本（2.0–3.14 魔数表），解包并还原源码；主 pyc 源码直接在网页预览（语法着色、一键复制）
- **双下载**：「下载源码文件」与「下载解包文件」一键分开拿
- **进度反馈**：长任务在「一键拆解」按钮上方实时进度条，分阶段状态与当前文件可见，可随时取消
- **最近任务**：刷新或重开页面不丢结果，一键恢复预览与下载；不用的工作区一键清理（送回收站）
- **手动模式**：懂行的用户可自选解包工具与反编译器（uncompyle6 / decompyle3 / pycdc / pylingual），按自己的理解重跑
- **本地 MCP**：AI 客户端可识别本机文件、启动/重跑任务、查询进度、读取源码、获取双 ZIP、取消与回收站清理；与网页共享任务
- **实心双头扳手**：蓝黄两端一体相连；右上配色面板可调两端颜色、渐变范围与方向，顶栏和 favicon 同步，自动记忆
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
<p align="center">
  <img src="介绍图片/拆解结果-浅色.png" alt="源码预览与双下载" width="80%" />
</p>
<p align="center">
  <img src="介绍图片/双头扳手配色.png" alt="实心双头扳手与可调渐变" width="320" />
</p>

## 开发验证

启动本地服务后执行 `.venv\Scripts\python.exe 工具\e2e_check.py`，双样本判据为 16/16。样本位于 `临时/样本/dist/sample_app.exe`（3.11）与 `临时/样本/dist38/sample_app38.exe`（3.8），入口源码需含 `kuaichai_marker_feature`。

浏览器回归：安装 Playwright 后执行 `node 工具/ui_check.cjs`；使用本机 Edge 时设置 `PYKC_BROWSER_CHANNEL=msedge`。脚本自动启动独立服务会话，覆盖双语、明暗、320/360/1280px 布局与任务交互；加 `--screenshots` 更新 `介绍图片/`。双 ZIP 通过 HTTP 校验，不依赖浏览器下载事件。

Firefox 回归：`npx playwright install firefox` 后执行 `node 工具/firefox_check.cjs`，覆盖菜单等待/滚动/键盘/鼠标选择、后台刷新、品牌配色与 MCP 任务展示。

MCP 回归：在开发环境安装 `mcp>=2` 与 `requirements.txt`，执行 `python 工具/mcp_check.py`；使用官方 Python SDK 验证 HTTP 和 stdio，会生成独立样本/会话并将测试文件送回收站。SDK 仅用于此验证脚本，应用运行不增加 MCP 依赖。

发布前边界回归：`.venv\Scripts\python.exe 工具\release_check.py`；跨客户端重跑/清理同步：`node 工具/sync_check.cjs`。真实等价检查：`.venv\Scripts\python.exe 工具\quality_check.py --pyc <字节码绝对路径>`，可重复 `--pyc`。完整结论与上游问题见 [发布前审查](发布前审查.md)。

## 安装与运行

需要 Python 3.11+（推荐 3.11 / 3.12）：

1. 双击 `点我启动.py`（macOS/Linux 终端执行 `python3 点我启动.py`）
2. 首次启动自动装配工具链（pip 依赖 + 外部工具，见 NOTICE）；离线发行包自带 wheels，并校验/安装修复版解包器的独立环境，无网也能装
3. 浏览器自动打开 `http://127.0.0.1:8765`，拖入文件即可

端口占用时自动改用 8766–8784。最近任务在当前服务会话内保留；刷新页面后可恢复，退出服务后不恢复任务列表，产物仍在 `工作区/`。

## MCP 接入

启动 `点我启动.py` 后，页面「工具箱状态」显示当前服务的 MCP 地址，可直接复制。默认：

```text
http://127.0.0.1:8765/mcp
```

采用 **Streamable HTTP**（JSON 响应、无独立 SSE 会话）；支持 MCP `2025-11-25`、`2025-06-18`、`2025-03-26`。GUI 与 MCP 使用同一任务管理器，MCP 创建的任务自动显示在「最近任务」。只监听本机，验证 HTTP Origin/Host，文件与模型推理保持本地。

OpenCode 的远程 MCP 配置示例（端口以页面复制的地址为准）：

```json
{
  "mcp": {
    "pykc": {
      "type": "remote",
      "url": "http://127.0.0.1:8765/mcp",
      "enabled": true
    }
  }
}
```

支持 stdio 的客户端可启动桥接器，自动发现 8765–8784 内的 PyKC 服务；请先启动应用：

```text
<项目根>/.venv/Scripts/python.exe <项目根>/backend/mcp_stdio.py
```

macOS/Linux 解释器路径为 `<项目根>/.venv/bin/python`。指定服务时添加 `--url http://127.0.0.1:<端口>/mcp`。stdio 的 stdout 只输出 UTF-8 JSON-RPC，日志写 stderr。

本仓库的 `opencode.json` 已为 Windows 开发环境配置 stdio 自动发现：先启动 PyKC，再从项目根目录启动 OpenCode。桥接器只依赖 Python 标准库，不需要安装 MCP SDK。

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "pykc": {
      "type": "local",
      "command": ["py", "-3.11", "backend/mcp_stdio.py"],
      "enabled": true
    }
  }
}
```

macOS/Linux 将 `command` 改为 `["python3", "backend/mcp_stdio.py"]`。离线内测包用户可在应用目录创建同样配置。保存配置后退出并重启 OpenCode，执行 `opencode mcp list` 应显示 `pykc connected`；已有会话不会自动加载新增工具。若打开多个 PyKC 实例，自动发现使用首个支持 MCP 的服务；需要固定实例时在 `command` 末尾添加 `"--url", "http://127.0.0.1:<端口>/mcp"`。

工具清单：`pykc_version`、`pykc_tools`、`pykc_analyze`、`pykc_start`、`pykc_rerun`、`pykc_job`、`pykc_jobs`、`pykc_preview`、`pykc_read_source`、`pykc_artifacts`、`pykc_cancel`、`pykc_cleanup`。

调用顺序：
1. `pykc_analyze(path)`：`path` 为本机绝对路径。
2. `pykc_start(path, mode="auto")`：返回 `job_id`，后台执行；手动模式指定 `mode="manual"` 和 `decompiler`，`unpacker` 可省略自动识别。
3. `pykc_job(job_id)`：轮询 `state`、最新 `progress` 和事件。事件通过 `event_offset/event_limit` 分页，下一页使用 `next_event_offset`。
4. 完成后调用 `pykc_preview` / `pykc_read_source` 或 `pykc_artifacts`。后者返回两个 ZIP 的绝对路径、大小及本地下载 URL，不把二进制塞进工具响应。
5. `pykc_cancel` 停止运行任务；`pykc_cleanup` 将未运行的任务工作区送回收站。

资源模板：`pykc://job/{job_id}/snapshot` 与 `pykc://job/{job_id}/preview`。`disasm` 标记代表反汇编，不能视为可运行 Python 源码。

可选装配（提升 3.9–3.13 还原质量，需下载 GB 级模型）：

```
py 工具/装配.py --pylingual
```

pylingual 使用 `third_party/pylingual-venv/` 独立 Python 3.12 环境，避免与老反编译器的 xdis 版本冲突。装配脚本下载 Python 3.8/3.11 模型到 `third_party/pylingual-models/` 并预装校验用解释器；日常推理强制离线，智能链只对已装模型的版本启用 pylingual。模型与独立环境位于本地装配区，轻量内测 ZIP 附带装配脚本。
其它版本通过 `--models` 指定，例如 `py 工具/装配.py --pylingual --models 3.12,3.13`。

## 常见问题

- **源码是否保证完全正确**：产物有语法/等价状态；pylingual 的逐代码对象等价结果保存在任务树。未验证或部分失败会明确提示，语法合法不等于逻辑一致。
- **安装包可以直接拆吗**：当前处理 Python 打包程序及字节码，安装器需先提取内部程序；C#/.NET 等程序不属于 Python 还原工具链。识别出 Python 版本也不保证现有引擎能完整还原该版本。
- **解压和并发上限**：内置 ZIP 提取共用 4 GiB 展开/100,000 成员预算，单成员 2 GiB；工具调用全局最多 8 路，stdout/stderr 每路最多 16 MiB，超限终止并保留诊断。
- **杀毒软件报毒 / Windows Defender 拦截**：工具里的反编译器（尤其本机编译的 pycdc.exe）没有数字签名，容易被启发式误报。本工具只监听 127.0.0.1、文件不出本机，请自行权衡后在杀软里加白名单或恢复被隔离文件。
- **Nuitka 程序能还原吗**：不能。Nuitka 把 Python 编译成 C 再编原生码，字节码都不存在，快拆会明确提示「无法还原」。
- **3.9+ 还原效果一般**：pycdc 的还原常有缩进瑕疵；装配 pylingual 后质量显著提升。
- **结果标记为 disasm**：这是反汇编文本，不能当作可运行 Python 源码；页面会显示降级提示。
- **cx_Freeze 拖单 exe 没东西**：cx_Freeze 的库在程序目录里，请把整个目录打包成 zip 再拖入（页面会提示）。
- **仅供找回自己的源码**：仅应用于恢复自己丢失源码的程序，其他用途责任自负。

## 更新日志

### v0.0.1（内测）

- 首个内测版：智能适配一键拆解、六类打包器识别（PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka / 裸 pyc）、反编译链自动选优（decompyle3 / uncompyle6 / pycdc / pylingual / pydisasm）、网页源码预览（语法着色）、双下载、进度条与取消、手动模式、最近任务恢复与回收站清理、Material 3 官方组件库 + Python 蓝黄动态主题、中英双语、昼夜跟随系统。
- 界面整改：上传完成才允许拆解，运行时锁定文件，语言切换保留进度与工具选择，刷新加载最近任务，清理全部送回收站；窄窗口适配、蓝黄双扳手标识；重跑隔离旧结果与进度事件，离线包补齐官方组件资源。
- 还原校验：源码与解析器调试输出分离，语法失败自动尝试下一工具；pylingual 独立环境、本地模型缓存与离线推理已接通，双样本主脚本语法及锚点校验通过。
- MCP：本地 Streamable HTTP 与 stdio 桥、12 个工具、任务/源码资源，GUI 共享会话；补齐裸 pyc 直接处理适配器。
- Firefox：移除 `md-select` 外层原生 label，消除重复关联点击导致的菜单秒收缩；改为实心双头扳手并支持可调色调与渐变。
- 发布前整改：ZIP 预算与分块取消、排队取消、同名源码防覆盖、纯源码/字节码 zipapp、手动解包纠正未知格式、Windows 文件名与上传回滚、混合版本链、跨客户端重跑同步、xdis 魔数表修正；全局工具预算、Windows Job Object 与限额输出；部分提取/等价验证状态可见。

## 开源协议与第三方许可

### 上游修复与可重现来源

发布版包含已验证的引擎补丁；以 Henglie 身份提交了以下上游 PR，目前等待维护者审核：

- [pycdc #617](https://github.com/zrax/pycdc/pull/617)：现代函数/调用/栈语义及 Python 3.14 魔数/映射。
- [pylingual #154](https://github.com/syssec-utd/pylingual/pull/154)：分段纠正事务回滚与结果映射。
- [pylingual #155](https://github.com/syssec-utd/pylingual/pull/155)：Python 3.11 嵌套异常重建。
- [pyinstxtractor-ng #24](https://github.com/pyinstxtractor/pyinstxtractor-ng/pull/24)：namespace 提取、失败诊断与部分提取状态。

`工具/补丁/manifest.json` 固定官方源码基线、补丁 SHA256 与 PR 提交；`third_party/provenance/` 记录源码/产物校验，`third_party/sources/` 附完整对应源码。装配脚本先校验并幂等应用补丁，再编译/安装，已有不匹配源码会报错并保留。

修复版 pyinstxtractor-ng 2026.7.3 使用独立 xdis 6.3.0，避免与主环境旧反编译器冲突。发行包包含该环境的离线 wheels；开发环境执行 `.venv\Scripts\python.exe 工具\装配.py --pyinstxtractor`。pylingual 仍为按需装配，模型保持本地离线。

具体复现、验证与剩余能力边界见 `发布前审查.md`；这些 PR 不代表所有 Python 版本/所有字节码都能正确还原。

本项目采用 [GPL-3.0](LICENSE) 协议（与集成的反编译工具链同证，最大化兼容）。集成的第三方项目及其许可证见 [NOTICE](NOTICE)。

## 作者

恒烈（Henglie / EternalBlaze） · github.com/Henglie/PyKC
