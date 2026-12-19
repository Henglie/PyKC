#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Python 快拆 · 一键启动。

职责：选解释器 → 备好 venv 与依赖 → 拉起后端 → 探活后开浏览器。
跨平台：Windows 双击（py launcher 关联）/ macOS·Linux `python3 点我启动.py`。
"""
import argparse
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV_DIR = os.path.join(ROOT, ".venv")
SERVER = os.path.join(ROOT, "backend", "server.py")
REQS = os.path.join(ROOT, "requirements.txt")
BASE_PORT = 8765

# 工具链宿主的优先级：3.11/3.12 兼容面最好，3.13/3.14 兜底
WANTED = ["3.12", "3.11", "3.13", "3.14"]


def log(msg):
    print(f"[快拆] {msg}", flush=True)


def venv_python() -> str:
    sub = "Scripts" if os.name == "nt" else "bin"
    return os.path.join(VENV_DIR, sub, "python.exe" if os.name == "nt" else "python")


def probe(cmd) -> str | None:
    """跑 `python -c print(sys.executable)`，返回解释器路径或 None。"""
    try:
        r = subprocess.run(cmd + ["-c", "import sys;print(sys.executable)"],
                           capture_output=True, text=True, timeout=60)
        out = r.stdout.strip()
        if r.returncode == 0 and os.path.isfile(out):
            return out
    except Exception:
        pass
    return None


def find_host_python() -> str | None:
    """找一个可用的宿主解释器建 venv（venv 已存在则直接用它）。"""
    if os.path.isfile(venv_python()):
        r = subprocess.run([venv_python(), "-c", "import sys;sys.exit(sys.version_info < (3, 11))"],
                           capture_output=True, timeout=30)
        if r.returncode != 0:
            log("现有 .venv 需 Python 3.11+；请将旧环境移出项目后重试。")
            return None
        return venv_python()
    candidates = []
    py = "py.exe" if os.name == "nt" else "python3"
    for ver in WANTED:
        candidates.append([py, f"-{ver}"] if os.name == "nt" else [f"python{ver}"])
    candidates.append([py])
    candidates.append(["python3"], )
    if (sys.version_info[:2] >= (3, 11)) and os.path.isfile(sys.executable):
        candidates.append([sys.executable])
    for cmd in candidates:
        exe = probe(cmd)
        if exe:
            try:
                r = subprocess.run([exe, "-c", "import sys;print('%d.%d'%sys.version_info[:2])"],
                                   capture_output=True, text=True, timeout=30)
                ver = r.stdout.strip()
                if r.returncode != 0 or tuple(int(n) for n in ver.split(".")) < (3, 11):
                    continue
            except Exception:
                continue
            log(f"宿主解释器 {exe} ({ver})")
            return exe
    return None


def run_quiet(exe, args, timeout=900):
    return subprocess.run([exe, *args], cwd=ROOT, timeout=timeout,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def ensure_deps(vp: str):
    need = [f"import {name}" for name in
            ("flask", "pyinstxtractor_ng", "send2trash", "xdis", "uncompyle6", "decompyle3")]
    r = subprocess.run([vp, "-c", ";".join(need)], capture_output=True, timeout=120)
    if r.returncode == 0:
        return
    # 离线发行包自带 wheels 优先用（无网也能装）；装不全再回退在线
    wheels = os.path.join(ROOT, "wheels")
    if os.path.isdir(wheels) and os.listdir(wheels):
        log("使用离线依赖包装配……")
        r = run_quiet(vp, ["-m", "pip", "install", "--disable-pip-version-check",
                           "--no-index", "--find-links", wheels, "-r", REQS])
        if r.returncode == 0:
            return
        log("离线装配不全，转在线……")
    log("首次运行：装配工具链（pip 安装，需联网）……")
    r = run_quiet(vp, ["-m", "pip", "install", "--disable-pip-version-check", "-r", REQS])
    if r.returncode != 0:
        log("依赖安装失败，请检查网络后重试；或手动执行：")
        log(f'  "{vp}" -m pip install -r requirements.txt')
        raise SystemExit(1)


def free_port() -> int:
    for port in range(BASE_PORT, BASE_PORT + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit("没有可用端口（8765-8784 全被占用）")


def wait_alive(port, proc, timeout=60) -> bool:
    url = f"http://127.0.0.1:{port}/api/version"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with opener.open(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def main():
    parser = argparse.ArgumentParser(description="Python 快拆")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    host_py = find_host_python()
    if host_py is None:
        log("找不到 Python 3.11+，请先安装 Python（推荐 3.11 / 3.12）。")
        raise SystemExit(1)

    if not os.path.isfile(venv_python()):
        log("创建独立运行环境 .venv ……")
        r = run_quiet(host_py, ["-m", "venv", VENV_DIR])
        if r.returncode != 0:
            log("venv 创建失败")
            raise SystemExit(1)
    vp = venv_python()
    ensure_deps(vp)
    extractor_setup = os.path.join(ROOT, "工具", "pyinstxtractor_env.py")
    if os.path.isfile(os.path.join(ROOT, "third_party", "provenance", "pyinstxtractor-ng.json")):
        log("校验并装配修复版解包引擎 ……")
        r = run_quiet(vp, [extractor_setup])
        if r.returncode != 0:
            raise SystemExit("修复版解包引擎装配失败；请检查 wheel 校验或运行 工具/装配.py --pyinstxtractor")

    port = free_port()
    log(f"启动服务：http://127.0.0.1:{port}")
    proc = subprocess.Popen(
        [vp, SERVER, "--port", str(port), "--no-browser"],
        cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        if wait_alive(port, proc):
            log("就绪（关闭本窗口即退出）")
            if not args.no_browser:
                webbrowser.open(f"http://127.0.0.1:{port}")
        else:
            log("服务启动失败，请把上方报错反馈给作者。")
        proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        log("已退出。")


if __name__ == "__main__":
    main()
