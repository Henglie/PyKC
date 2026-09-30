"""外部工具定位：CLI 脚本路径、pycdc 二进制、pylingual 可用性。

venv 内安装的工具统一从这里解析路径；未安装的返回 None 并给出引导安装 key。
"""
import os
import shutil

from . import config


def cli_path(name: str) -> str | None:
    """venv Scripts 目录里的 CLI（Windows .exe / POSIX 无后缀），找不到再扫 PATH。"""
    base = os.path.dirname(config.SELF_PYTHON)
    for cand in (name + ".exe", name):
        p = os.path.join(base, cand)
        if os.path.isfile(p):
            return p
    return shutil.which(name)


def pycdc_path() -> str | None:
    """third_party/bin 下的 pycdc（装配脚本编译/下载放入），PATH 兜底。"""
    name = "pycdc.exe" if os.name == "nt" else "pycdc"
    p = os.path.join(config.THIRD_PARTY_BIN, name)
    if os.path.isfile(p):
        return p
    return shutil.which("pycdc")


def _module_available(mod: str) -> bool:
    """轻量探测 venv 里是否装了某包（find_spec 不执行包代码，torch 类重包也秒回）。"""
    import subprocess
    try:
        r = subprocess.run(
            [config.SELF_PYTHON, "-c",
             f"import importlib.util;print(importlib.util.find_spec('{mod}') is not None)"],
            capture_output=True, text=True, timeout=30,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        return r.stdout.strip().endswith("True")
    except Exception:
        return False


_AVAIL_CACHE: dict[str, bool] = {}


def module_available(mod: str, refresh: bool = False) -> bool:
    if refresh or mod not in _AVAIL_CACHE:
        _AVAIL_CACHE[mod] = _module_available(mod)
    return _AVAIL_CACHE[mod]


def tool_status(refresh: bool = False) -> dict:
    """全部外部工具的可用性快照（/api/tools 直接返回它）。"""
    return {
        "pyinstxtractor": module_available("pyinstxtractor_ng", refresh),
        "uncompyle6": cli_path("uncompyle6") is not None,
        "decompyle3": cli_path("decompyle3") is not None,
        "pydisasm": cli_path("pydisasm") is not None,
        "pycdc": pycdc_path() is not None,
        "pylingual": module_available("pylingual", refresh),
    }
