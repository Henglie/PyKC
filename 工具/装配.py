#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 快拆 · 工具链装配脚本。

把不进 git 仓库的外部组件装进 third_party/：
  --pycdc     克隆 zrax/pycdc 并本地编译（Windows 走 MSVC/vcvars，其余走 cmake）
  --pylingual 克隆 syssec-utd/pylingual 并 pip 装进 .venv（模型另见输出说明）
  --all       以上全做

用法：py -3.11 工具/装配.py --all
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THIRD = os.path.join(ROOT, "third_party")
SRC_DIR = os.path.join(THIRD, "src")
BIN_DIR = os.path.join(THIRD, "bin")
VENV_PY = os.path.join(ROOT, ".venv", "Scripts" if os.name == "nt" else "bin",
                       "python.exe" if os.name == "nt" else "python")
# github.com 网页域被墙时的一次性代理（按需保留；能直连就去掉）
GIT_PROXY = ["-c", "http.proxy=http://127.0.0.1:10808"]


def log(msg):
    print(f"[装配] {msg}", flush=True)


def sh(cmd, cwd=None, env=None, check=True):
    log("$ " + " ".join(str(c) for c in cmd))
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env)
    if check and r.returncode != 0:
        raise SystemExit(f"命令失败 exit={r.returncode}")
    return r


def git_clone(url: str, dest: str):
    if os.path.isdir(os.path.join(dest, ".git")):
        log(f"已存在，跳过克隆：{dest}")
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    sh(["git", *GIT_PROXY, "clone", "--depth", "1", url, dest])


# ───────────────────────── pycdc ─────────────────────────
def find_vs() -> tuple[str | None, str | None]:
    """返回 (vcvars64.bat, cmake.exe)。VS18 的组件 ID 查询不稳定，直接问安装根再拼已知路径。"""
    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
    root = None
    if os.path.isfile(vswhere):
        try:
            r = subprocess.run([vswhere, "-latest", "-products", "*", "-property", "installationPath"],
                               capture_output=True, text=True, timeout=30)
            root = r.stdout.strip() or None
        except Exception:
            root = None
    vcvars = cmake = None
    if root:
        cand_vc = os.path.join(root, "VC", "Auxiliary", "Build", "vcvars64.bat")
        cand_cm = os.path.join(root, "Common7", "IDE", "CommonExtensions",
                               "Microsoft", "CMake", "CMake", "bin", "cmake.exe")
        vcvars = cand_vc if os.path.isfile(cand_vc) else None
        cmake = cand_cm if os.path.isfile(cand_cm) else None
    return vcvars, cmake


def short_path(path: str) -> str:
    """Windows 8.3 短路径：无空格无中文，绕开 cmd 多重引号地狱。拿不到就原样返回。"""
    if os.name != "nt":
        return path
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
    return buf.value if 0 < n < 1024 else path


def build_pycdc():
    src = os.path.join(SRC_DIR, "pycdc")
    git_clone("https://github.com/zrax/pycdc.git", src)

    lic = os.path.join(src, "LICENSE")
    if os.path.isfile(lic):
        with open(lic, "r", encoding="utf-8", errors="replace") as f:
            print("---- pycdc LICENSE 前 5 行 ----")
            for i, line in enumerate(f):
                if i >= 5:
                    break
                print(line.rstrip())

    build = os.path.join(src, "build")
    os.makedirs(build, exist_ok=True)

    if os.name == "nt":
        vcvars, vs_cmake = find_vs()
        cmake = shutil.which("cmake") or vs_cmake
        if vcvars and cmake:
            # 写 .bat 执行：bat 内容按系统 ANSI 代码页存（cmd 按同码页读），
            # 引号随意用，比在命令行里叠引号稳
            bat = os.path.join(src, "build_win.bat")
            content = "\n".join([
                "@echo off",
                f'call "{vcvars}" >nul',
                f'cd /d "{build}"',
                # Release 必须：Debug STL 的断言会弹模态框卡死子进程（pycdc 对空 deque
                # 调 back() 的已知 bug 在 Debug 下直接弹窗）
                f'"{cmake}" -G Ninja -DCMAKE_BUILD_TYPE=Release .. || exit /b 1',
                f'"{cmake}" --build . --parallel',
                "",
            ])
            try:
                with open(bat, "w", encoding="mbcs") as f:  # noqa: Windows ANSI
                    f.write(content)
            except LookupError:
                with open(bat, "w", encoding="utf-8") as f:
                    f.write(content)
            log("$ " + bat)
            r = subprocess.run(["cmd.exe", "/c", bat])
            if r.returncode != 0:
                raise SystemExit("pycdc 构建失败（MSVC/Ninja），往上翻具体报错")
        else:
            raise SystemExit(f"未找到 cmake({cmake}) 或 MSVC({vcvars})，请先装 Visual Studio C++ 工具集")
        exe = os.path.join(build, "pycdc.exe")
    else:
        sh(["cmake", "-S", src, "-B", build])
        sh(["cmake", "--build", build, "--parallel"])
        exe = os.path.join(build, "pycdc")

    if not os.path.isfile(exe):
        raise SystemExit(f"编译产物不存在：{exe}")
    os.makedirs(BIN_DIR, exist_ok=True)
    shutil.copy2(exe, os.path.join(BIN_DIR, os.path.basename(exe)))
    pycdas = exe.replace("pycdc.exe", "pycdas.exe").replace("/pycdc", "/pycdas")
    if os.path.isfile(pycdas):
        shutil.copy2(pycdas, os.path.join(BIN_DIR, os.path.basename(pycdas)))
    log(f"pycdc 就位：{BIN_DIR}")


# ───────────────────────── pylingual ─────────────────────────
def install_pylingual():
    if not os.path.isfile(VENV_PY):
        raise SystemExit("先跑 点我启动.py 生成 .venv 再装 pylingual")
    # 不落源码进仓库：直接 pip 装 git 包（装进 venv site-packages）
    sh([VENV_PY, "-m", "pip", "install",
        "--disable-pip-version-check",
        "git+https://github.com/syssec-utd/pylingual.git"])
    log("pylingual 代码已装进 .venv")
    log("模型说明：pylingual 首次推理会从 HuggingFace 下载模型（体积大，GB 级）。")
    log("  国内网络可先设镜像：set HF_ENDPOINT=https://hf-mirror.com")
    log("  装完在页面「手动模式」即可选 pylingual；智能链 3.9+ 会自动优先它。")


def main():
    parser = argparse.ArgumentParser(description="PyKC 工具链装配")
    parser.add_argument("--pycdc", action="store_true")
    parser.add_argument("--pylingual", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if not (args.pycdc or args.pylingual or args.all):
        parser.print_help()
        return
    if args.all or args.pycdc:
        build_pycdc()
    if args.all or args.pylingual:
        install_pylingual()
    log("完成。")


if __name__ == "__main__":
    main()
