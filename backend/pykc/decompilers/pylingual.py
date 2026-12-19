"""pylingual 本地部署（GPL，独立 Python 3.12 环境 + 项目内模型缓存）。

代码与模型由 工具/装配.py --pylingual 装进 third_party/（gitignore）。
默认装配 3.8/3.11 模型，未装模型的版本自动跳过；日常推理禁止联网下载。
"""
import os
import json
import shutil
import threading

from .. import analyzer, config, proc
from ..tools import pylingual_available, pylingual_python
from . import register_decompiler
from .base import BaseDecompiler, validate_source

_MODEL_LOCK = threading.Lock()


@register_decompiler
class PylingualDecompiler(BaseDecompiler):
    id = "pylingual"
    label_key = "decompiler.pylingual"
    label = "pylingual (local)"
    priority = 5
    long_running = True

    def available(self) -> bool:
        return pylingual_available()

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        version = analyzer.pyc_version_from_file(pyc_path)
        if not pylingual_available(version):
            return {"ok": False, "note": "models_not_installed"}
        # Model subprocesses are memory-heavy: only one per app at a time.
        while not _MODEL_LOCK.acquire(timeout=.2):
            if job.cancel_requested:
                raise proc.JobCanceled()
        try:
            if job.cancel_requested:
                raise proc.JobCanceled()
            folder = os.path.join(os.path.dirname(out_path), ".pylingual-" + os.path.basename(out_path))
            os.makedirs(folder, exist_ok=True)
            job.log("pylingual: " + os.path.basename(pyc_path))
            quality_path = os.path.join(folder, "quality.json")
            runner = os.path.join(os.path.dirname(os.path.dirname(__file__)), "pylingual_runner.py")
            args = [pylingual_python(), runner, "--quiet", "--force",
                    "--out-dir", folder, pyc_path]
            rc, _out, err, timed_out = proc.run_tool(job, args, timeout=900, env={
                "HF_HOME": config.PYLINGUAL_MODELS,
                "HF_HUB_OFFLINE": "1", "UV_OFFLINE": "1", "TOKENIZERS_PARALLELISM": "false",
                "PYKC_QUALITY_PATH": quality_path,
            })
            generated = os.path.join(folder, "decompiled_" + os.path.splitext(os.path.basename(pyc_path))[0] + ".py")
            if timed_out:
                return {"ok": False, "note": "timeout"}
            if rc != 0 or not _file_has_text(generated):
                return {"ok": False, "note": f"exit_{rc}", "err": err[-1000:]}
            shutil.copy2(generated, out_path)
            validated = validate_source(pyc_path, out_path)
            if not validated["ok"]:
                return validated
            try:
                with open(quality_path, encoding="utf-8") as stream:
                    summary = json.load(stream)
            except (OSError, ValueError):
                summary = {"quality": "unverified"}
            return {"ok": True, "note": "partial_reconstruction" if summary["quality"] == "partial" else None,
                    **summary}
        finally:
            _MODEL_LOCK.release()
            if 'folder' in locals() and os.path.isdir(folder):
                from send2trash import send2trash
                send2trash(folder)


def _file_has_text(path: str) -> bool:
    import os
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return False
