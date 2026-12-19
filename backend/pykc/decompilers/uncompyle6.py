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
        return self._run_to_source(job, cli, pyc_path, out_path)
