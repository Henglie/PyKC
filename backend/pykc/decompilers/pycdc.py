"""pycdc（Decompyle++）：3.9+ 本地兜底，C++ 二进制（third_party/bin，装配脚本放入）。"""
from ..tools import pycdc_path
from . import register_decompiler
from .base import BaseDecompiler, validate_source


@register_decompiler
class PycdcDecompiler(BaseDecompiler):
    id = "pycdc"
    label_key = "decompiler.pycdc"
    label = "pycdc (Decompyle++)"
    priority = 30
    timeout = 90

    def available(self) -> bool:
        return pycdc_path() is not None

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        binary = pycdc_path()
        if binary is None:
            return {"ok": False, "note": "not_installed"}
        res = self._run_capture(job, [binary, pyc_path])
        if not res["ok"]:
            return res
        # pycdc 输出行距翻倍（\r\n 风格），压掉免得预览松散
        import re as _re
        text = _re.sub(r"\n{3,}", "\n\n", res["out"].replace("\r\n", "\n"))
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        if "unsupported" in res["err"].lower():
            return {"ok": False, "note": "unsupported_bytecode"}
        return validate_source(pyc_path, out_path)
