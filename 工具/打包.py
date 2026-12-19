#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 快拆 · 内测版打包脚本。

产物：dist/PyKC-<版本>-内测版.zip（Windows 离线开箱包）
  - 项目源码（backend/web/启动器/文档）
  - third_party/bin 外部工具二进制（pycdc 等，GPL 随包带源码获取说明）
  - wheels/：pip 依赖离线包（py launcher 所在平台），无网机器可装配
用法：.venv/Scripts/python.exe 工具/打包.py
"""
import os
import re
import shutil
import subprocess
import sys
import zipfile
from send2trash import send2trash

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV_PY = os.path.join(ROOT, ".venv", "Scripts" if os.name == "nt" else "bin",
                       "python.exe" if os.name == "nt" else "python")
DIST = os.path.join(ROOT, "dist")
VERSION = re.search(r'APP_VERSION = "([^"]+)"',
                    open(os.path.join(ROOT, "backend", "pykc", "version.py"),
                         encoding="utf-8").read()).group(1)

COPY_DIRS = {
    "backend": None, "web": None,
    "工具": None, "介绍图片": None,
    os.path.join("third_party", "bin"): os.path.join("third_party", "bin"),
    os.path.join("third_party", "sources"): os.path.join("third_party", "sources"),
    os.path.join("third_party", "provenance"): os.path.join("third_party", "provenance"),
    os.path.join("third_party", "wheels", "pyinstxtractor"): os.path.join("third_party", "wheels", "pyinstxtractor"),
}
COPY_FILES = ["点我启动.py", "requirements.txt", "LICENSE", "NOTICE", "README.md", "发布前审查.md"]
EXCLUDE_NAMES = {"__pycache__", ".git", ".venv", "工作区", "临时", "dist"}


def log(msg):
    print(f"[打包] {msg}", flush=True)


def copy_tree(src, dst):
    for base, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES and d != "__pycache__"]
        for fn in files:
            if fn.endswith((".pyc", ".pyo")):
                continue
            s = os.path.join(base, fn)
            d = os.path.join(dst, os.path.relpath(s, src))
            os.makedirs(os.path.dirname(d), exist_ok=True)
            shutil.copy2(s, d)


def main():
    if not os.path.isfile(VENV_PY):
        raise SystemExit("先跑 点我启动.py 生成 .venv 再打包")

    stage = os.path.join(DIST, "PyKC")
    if os.path.isdir(stage):
        send2trash(stage)
    os.makedirs(stage)

    # 1) 源码与文档
    for src, rel in COPY_DIRS.items():
        copy_tree(os.path.join(ROOT, src), os.path.join(stage, rel or src))
    for f in COPY_FILES:
        shutil.copy2(os.path.join(ROOT, f), os.path.join(stage, f))
    log("源码就位")

    # 2) pip 依赖离线包（当前平台）
    wheels = os.path.join(stage, "wheels")
    os.makedirs(wheels, exist_ok=True)
    log("下载 pip 依赖 wheels（需联网）……")
    r = subprocess.run([VENV_PY, "-m", "pip", "download", "--disable-pip-version-check",
                        "-r", os.path.join(ROOT, "requirements.txt"), "-d", wheels],
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    if r.returncode != 0:
        raise SystemExit("pip download 失败，检查网络")
    log(f"wheels {len(os.listdir(wheels))} 个")

    # 3) 启动说明
    with open(os.path.join(stage, "启动说明.txt"), "w", encoding="utf-8") as f:
        f.write(f"""Python 快拆 PyKC v{VERSION} 内测版
================================

1. 本机需已装 Python 3.11+（推荐 3.11 / 3.12，应用商店版无效请装官方版）
2. 双击 点我启动.py：首次自动装配（离线包自带依赖，全程可无网），浏览器自动打开
3. 拖入 exe / zipapp / pyc 即用；详见 README.md
4. MCP：页面「工具箱状态」复制当前 /mcp 地址；stdio 桥为 backend/mcp_stdio.py
5. 右上配色面板可调整实心双头扳手颜色与渐变；Firefox 手动菜单已修复

杀软提示：pycdc.exe 为无签名本地编译程序，可能被误报，请酌情加白。
许可：GPL-3.0（详见 LICENSE 与 NOTICE；third_party/bin 的 GPL 工具源码获取方式见 NOTICE）。
""")

    # 4) 压 zip
    zip_path = os.path.join(DIST, f"PyKC-{VERSION}-内测版.zip")
    if os.path.isfile(zip_path):
        send2trash(zip_path)
    n = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _dirs, files in os.walk(stage):
            for fn in files:
                p = os.path.join(base, fn)
                zf.write(p, os.path.join("PyKC", os.path.relpath(p, stage)))
                n += 1
    size_mb = os.path.getsize(zip_path) / (1 << 20)
    log(f"zip 就位：{zip_path}（{n} 个文件，{size_mb:.1f} MB）")

    # 5) 自检：关键文件必须都在
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        need = ["PyKC/点我启动.py", "PyKC/backend/server.py", "PyKC/web/index.html",
                "PyKC/backend/mcp_stdio.py", "PyKC/backend/pykc/mcp.py", "PyKC/backend/pykc/service.py",
                "PyKC/backend/pykc/unpackers/pyc.py", "PyKC/web/src/brand.js",
                "PyKC/backend/pykc/unpackers/archive.py", "PyKC/backend/pykc/process_group.py",
                "PyKC/backend/pykc/pylingual_runner.py", "PyKC/工具/release_check.py",
                "PyKC/工具/sync_check.cjs", "PyKC/工具/quality_check.py", "PyKC/发布前审查.md",
                "PyKC/工具/pyinstxtractor_env.py", "PyKC/工具/补丁/manifest.json",
                "PyKC/third_party/sources/pycdc-source.zip", "PyKC/third_party/sources/pyinstxtractor-ng-source.zip",
                "PyKC/third_party/provenance/pycdc.json", "PyKC/third_party/provenance/pyinstxtractor-ng.json",
                "PyKC/web/logo.svg", "PyKC/web/third_party/@material/web/button/filled-button.js",
                "PyKC/工具/装配.py", "PyKC/介绍图片/主界面-浅色.png",
                "PyKC/LICENSE", "PyKC/NOTICE", "PyKC/启动说明.txt"]
        need += [f"PyKC/third_party/bin/{n}" for n in os.listdir(os.path.join(stage, "third_party", "bin"))]
        missing = [x for x in need if x not in names]
        if missing:
            raise SystemExit(f"自检失败，缺：{missing}")
    log("自检通过")


if __name__ == "__main__":
    main()
