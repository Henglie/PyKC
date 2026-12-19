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
import 上游补丁 as patches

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


def git_clone(url: str, dest: str, revision=None):
    if os.path.isdir(os.path.join(dest, ".git")):
        log(f"已存在，跳过克隆：{dest}")
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    sh(["git", *GIT_PROXY, "clone", "--depth", "1", url, dest])
    if revision:
        head = subprocess.check_output(["git", "-C", dest, "rev-parse", "HEAD"], text=True).strip()
        if head != revision:
            sh(["git", *GIT_PROXY, "-C", dest, "fetch", "--depth", "1", "origin", revision])
            sh(["git", "-C", dest, "checkout", "--detach", revision])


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
    metadata = patches.manifest("pycdc")
    git_clone(metadata["repository"], src, metadata["base"])
    patches.apply_patches("pycdc", src)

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
    patches.export_source("pycdc", src)
    artifacts = [os.path.join(BIN_DIR, os.path.basename(exe))]
    if os.path.isfile(pycdas):
        artifacts.append(os.path.join(BIN_DIR, os.path.basename(pycdas)))
    patches.record_install("pycdc", src, artifacts)


# ───────────────────────── pylingual ─────────────────────────
def install_pylingual(versions="3.8,3.11"):
    if not os.path.isfile(VENV_PY):
        raise SystemExit("先跑 点我启动.py 生成 .venv 再装 pylingual")
    # Upstream needs Python >=3.12 and newer xdis than uncompyle6 accepts.
    # Keep it isolated from the main app's interpreter and dependencies.
    uv = shutil.which("uv")
    if not uv:
        sh([VENV_PY, "-m", "pip", "install", "uv"])
        uv = os.path.join(os.path.dirname(VENV_PY), "uv.exe" if os.name == "nt" else "uv")
    src = os.path.join(SRC_DIR, "pylingual")
    metadata = patches.manifest("pylingual")
    git_clone(metadata["repository"], src, metadata["base"])
    patches.apply_patches("pylingual", src)
    env_dir = os.path.join(THIRD, "pylingual-venv")
    py = os.path.join(env_dir, "Scripts" if os.name == "nt" else "bin",
                      "python.exe" if os.name == "nt" else "python")
    if not os.path.isfile(py):
        sh([uv, "venv", "--python", "3.12", env_dir])
    probe = subprocess.run([py, "-c", "import importlib.util; print(importlib.util.find_spec('pylingual') is not None)"], capture_output=True, text=True)
    if probe.returncode == 0 and probe.stdout.strip() == "True":
        sh([uv, "pip", "install", "--python", py, "--no-deps", "--reinstall-package", "pylingual", src])
    else:
        sh([uv, "pip", "install", "--python", py, src])
    patches.export_source("pylingual", src)
    patches.record_install("pylingual", src)
    sh([uv, "python", "install", *versions.split(",")])
    sh([py, os.path.join(ROOT, "工具", "pylingual_models.py"), "--versions", versions])
    log(f"pylingual 独立环境与 {versions} 模型就位，日常推理强制离线。")


def install_pyinstxtractor():
    engine = "pyinstxtractor-ng"
    metadata = patches.manifest(engine)
    src = os.path.join(SRC_DIR, engine)
    git_clone(metadata["repository"], src, metadata["base"])
    patches.apply_patches(engine, src)
    folder = os.path.join(THIRD, "pyinstxtractor-venv")
    py = os.path.join(folder, "Scripts" if os.name == "nt" else "bin", "python.exe" if os.name == "nt" else "python")
    if not os.path.isfile(py):
        sh([VENV_PY, "-m", "venv", folder])
    sh([py, "-m", "pip", "install", "--disable-pip-version-check", "--force-reinstall", src])
    wheels = os.path.join(THIRD, "wheels", "pyinstxtractor")
    if os.path.isdir(wheels):
        from send2trash import send2trash
        send2trash(wheels)
    os.makedirs(wheels)
    sh([py, "-m", "pip", "wheel", "--disable-pip-version-check", "--no-deps", "--wheel-dir", wheels, src])
    sh([py, "-m", "pip", "download", "--disable-pip-version-check", "--dest", wheels,
        "xdis==6.3.0", "pycryptodome==3.17"])
    patches.export_source(engine, src)
    patches.record_install(engine, src, [os.path.join(wheels, name) for name in os.listdir(wheels)])
    log("pyinstxtractor-ng patched 2026.7.3：独立 xdis 6.3.0 环境与离线 wheels 就绪")


def main():
    parser = argparse.ArgumentParser(description="PyKC 工具链装配")
    parser.add_argument("--pycdc", action="store_true")
    parser.add_argument("--pylingual", action="store_true")
    parser.add_argument("--pyinstxtractor", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--models", default="3.8,3.11", help="pylingual 模型版本，逗号分隔")
    args = parser.parse_args()
    if not (args.pycdc or args.pylingual or args.pyinstxtractor or args.all):
        parser.print_help()
        return
    if args.all or args.pycdc:
        build_pycdc()
    if args.all or args.pyinstxtractor:
        install_pyinstxtractor()
    if args.all or args.pylingual:
        install_pylingual(args.models)
    log("完成。")


if __name__ == "__main__":
    main()
