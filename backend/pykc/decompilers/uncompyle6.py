"""uncompyle6：Python 2.4–3.8（GPL 独立进程）。"""
from ..tools import cli_path
from . import register_decompiler
from .base import BaseDecompiler


@register_decompiler
class Uncompyle6Decompiler(BaseDecompiler):
    id = "uncompyle6"
    label_key = "decompiler.uncompyle6"
    label = "uncompyle6"
    priority = 20
    timeout = 90

    def available(self) -> bool:
        return cli_path("uncompyle6") is not None

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        cli = cli_path("uncompyle6")
        res = self._run_capture(job, [cli, pyc_path])
        if not res["ok"]:
            return res
        text = res["out"]
        # 头部可能的版本注释行不影响语法，原样保留
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        return {"ok": True, "note": None}
