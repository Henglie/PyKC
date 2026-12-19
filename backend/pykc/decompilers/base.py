"""反编译器基类：统一「run(pyc) → (成功与否, 源码文本/错误)」契约。"""
from ..proc import run_tool


def parse_version(version: str | None) -> tuple[int, int] | None:
    if not version:
        return None
    parts = version.split(".")
    try:
        return (int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


def validate_source(pyc_path, out_path):
    import ast
    import os
    import sys
    from .. import config
    from ..analyzer import pyc_version_from_file
    if os.path.getsize(out_path) > config.TOOL_OUTPUT_LIMIT:
        return {"ok": False, "note": "source_output_limit"}
    with open(out_path, encoding="utf-8", errors="replace") as stream:
        source = stream.read()
    if not source.strip() or not any(line.strip() and not line.lstrip().startswith("#") for line in source.splitlines()):
        return {"ok": False, "note": "empty_output"}
    version = parse_version(pyc_version_from_file(pyc_path))
    quality = "unverified"
    if version and (3, 7) <= version <= sys.version_info[:2]:
        try:
            ast.parse(source, feature_version=version)
        except SyntaxError:
            return {"ok": False, "note": "invalid_source"}
        quality = "syntax_checked"
    return {"ok": True, "note": None, "quality": quality}


class BaseDecompiler:
    id = ""
    label_key = ""
    label = ""
    priority = 100        # 越小越靠前（仅展示排序用，链顺序由 auto_chain 定）
    long_running = False  # pylingual 这类首跑加载模型的标 True（前端提示）
    timeout = 120         # 单文件超时（秒），挂死工具的止损线

    def available(self) -> bool:
        raise NotImplementedError

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        """反编译单个 pyc。成功时源码写入 out_path。
        返回 {ok, note}，note 为失败/降级原因 key。"""
        raise NotImplementedError

    # ---- 子类共用 ----
    def _run_capture(self, job, args):
        rc, out, err, timed_out = run_tool(job, args, timeout=self.timeout)
        if timed_out:
            return {"ok": False, "note": "timeout", "rc": rc, "out": "", "err": ""}
        if rc != 0:
            tail = "\n".join(err.strip().splitlines()[-3:]) or out.strip()[-300:]
            return {"ok": False, "note": f"exit_{rc}", "rc": rc, "out": out, "err": tail}
        return {"ok": True, "rc": rc, "out": out, "err": err}

    def _run_to_source(self, job, cli, pyc_path, out_path):
        """Keep CLI parser diagnostics on stdout, separate from the source file."""
        # These CLIs require an existing --output path (Click Path exists=True).
        with open(out_path, "w", encoding="utf-8"):
            pass
        res = self._run_capture(job, [cli, "--output", out_path, pyc_path])
        if not res["ok"]:
            return res
        return validate_source(pyc_path, out_path)
