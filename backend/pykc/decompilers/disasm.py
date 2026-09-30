"""兜底反汇编：pydisasm（xdis 自带，跨版本反汇编）。还原不了源码时至少给人能读的字节码。"""
from ..tools import cli_path
from . import register_decompiler
from .base import BaseDecompiler


@register_decompiler
class DisasmDecompiler(BaseDecompiler):
    id = "disasm"
    label_key = "decompiler.disasm"
    label = "pydisasm (fallback)"
    priority = 90
    timeout = 25  # 反汇编是兜底，不值得久等

    def available(self) -> bool:
        return cli_path("pydisasm") is not None

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        cli = cli_path("pydisasm")
        res = self._run_capture(job, [cli, pyc_path])
        if not res["ok"]:
            return res
        header = "# 还原失败，以下为反汇编（pydisasm）\n" \
                 "# source restore failed, disassembly fallback below\n\n"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(header + res["out"])
        return {"ok": True, "note": "disasm_fallback"}
