"""PyInstaller 解包：subprocess 调 pyinstxtractor-ng（GPL 独立进程，支持加密归档）。"""
import os

from .. import analyzer, config, proc
from ..tools import module_available
from . import register_unpacker
from .base import BaseUnpacker, find_extract_dir


@register_unpacker
class PyInstallerUnpacker(BaseUnpacker):
    id = "pyinstaller"
    label_key = "unpacker.pyinstaller"
    label = "pyinstxtractor-ng"
    packager = "pyinstaller"
    restorable = True

    def available(self) -> bool:
        return module_available("pyinstxtractor_ng")

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        stem = os.path.splitext(os.path.basename(file_path))[0]
        out_root = os.path.join(workdir, config.EXTRACT_SUBDIR)
        os.makedirs(out_root, exist_ok=True)

        rc, _out, err, timed_out = proc.run_tool(
            job,
            proc.python_tool_args("pyinstxtractor_ng", [file_path]),
            cwd=out_root, timeout=config.UNPACK_TIMEOUT)

        if timed_out:
            raise TimeoutError("pyinstxtractor-ng timeout")
        extract_dir = find_extract_dir(out_root, prefer_stem=stem)
        if rc != 0 or extract_dir is None:
            # 控制台输出最后几行足够定位，不整段倒
            tail = "\n".join((err or "").strip().splitlines()[-4:])
            raise RuntimeError(f"pyinstxtractor-ng exit={rc} {tail}")

        pyc_files = analyzer.scan_pyc_files(extract_dir)
        # 主脚本无扩展名（pyinstxtractor-ng 已补 pyc 头，可当 pyc 用）
        for name in os.listdir(extract_dir):
            p = os.path.join(extract_dir, name)
            if os.path.isfile(p) and not os.path.splitext(name)[1]:
                pyc_files.append(p)
        job.log(f"pyinstxtractor-ng: {len(pyc_files)} bytecode files")
        return {"extract_dir": extract_dir, "pyc_files": pyc_files, "notes": []}
