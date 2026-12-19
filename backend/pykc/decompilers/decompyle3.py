"""decompyle3：Python 3.7–3.8 质量更优（GPL 独立进程）。"""
from ..tools import cli_path
from . import register_decompiler
from .base import BaseDecompiler


@register_decompiler
class Decompyle3Decompiler(BaseDecompiler):
    id = "decompyle3"
    label_key = "decompiler.decompyle3"
    label = "decompyle3"
    priority = 10
    timeout = 90

    def available(self) -> bool:
        return cli_path("decompyle3") is not None

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        cli = cli_path("decompyle3")
        return self._run_to_source(job, cli, pyc_path, out_path)
