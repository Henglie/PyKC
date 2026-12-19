"""zipapp 提取：shebang + zip（或纯 zip 带 __main__.py），直接解开。

__main__.py 若是源码本身就是成品；是 pyc 则进反编译链。
"""
import os
import zipfile

from .. import config
from . import register_unpacker
from .base import BaseUnpacker
from .archive import extract_zip


@register_unpacker
class ZipAppUnpacker(BaseUnpacker):
    id = "zipapp"
    label_key = "unpacker.zipapp"
    label = "zipapp extractor"
    packager = "zipapp"
    restorable = True

    def available(self) -> bool:
        return True

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        out_root = os.path.join(workdir, config.EXTRACT_SUBDIR)
        os.makedirs(out_root, exist_ok=True)
        with zipfile.ZipFile(file_path) as zf:
            extract_zip(job, zf, out_root)

        notes = []
        pyc_files = []
        source_files = []
        has_main_py = False
        for base, _dirs, files in os.walk(out_root):
            for fn in files:
                p = os.path.join(base, fn)
                low = fn.lower()
                if low.endswith((".pyc", ".pyo")):
                    pyc_files.append(p)
                elif low.endswith(".py"):
                    source_files.append(p)
                    if low == "__main__.py":
                        has_main_py = True
        if has_main_py:
            notes.append("zipapp_has_source_main")
        job.log(f"zipapp: {len(pyc_files)} bytecode files")
        return {"extract_dir": out_root, "pyc_files": pyc_files,
                "source_files": source_files, "notes": notes}
