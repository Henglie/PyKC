"""pylingual 本地部署：3.7–3.13 质量最好（GPL，装配脚本从官方仓库装进 venv）。

代码与模型不在本仓库：由 工具/装配.py --pylingual 装配（git clone + pip 安装 +
HuggingFace 模型，体积大，下载决策挂 HUMAN-2）。未装配时 available()=False，
智能链自动跳过，3.9+ 降级 pycdc。
"""
from .. import config, proc
from ..tools import cli_path, module_available
from . import register_decompiler
from .base import BaseDecompiler


@register_decompiler
class PylingualDecompiler(BaseDecompiler):
    id = "pylingual"
    label_key = "decompiler.pylingual"
    label = "pylingual (local)"
    priority = 5
    long_running = True

    def available(self) -> bool:
        return module_available("pylingual") or cli_path("pylingual") is not None

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        cli = cli_path("pylingual")
        if cli:
            args = [cli, "decompile", "-o", out_path, pyc_path]
            timeout = 600
            rc, _out, err, timed_out = proc.run_tool(job, args, timeout=timeout)
        else:
            # 未暴露 CLI 时走模块入口（官方仓库形态可能变化，两条路都留）
            args = proc.python_tool_args("pylingual", ["decompile", "-o", out_path, pyc_path])
            rc, _out, err, timed_out = proc.run_tool(job, args, timeout=600)
        if timed_out:
            return {"ok": False, "note": "timeout"}
        if rc != 0 or not _file_has_text(out_path):
            tail = "\n".join((err or "").strip().splitlines()[-3:])
            return {"ok": False, "note": f"exit_{rc}", "err": tail}
        return {"ok": True, "note": None}


def _file_has_text(path: str) -> bool:
    import os
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return False
