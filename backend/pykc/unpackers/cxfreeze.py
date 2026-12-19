"""cx_Freeze 提取：优先整目录（拖 zip 进来），单 exe 时尽力解内嵌 zip。

cx_Freeze 常规产物是「exe + lib/ 目录」结构，库在 lib/ 下的 pyc 与内层 library.zip；
只拖单 exe 时能拿到的东西有限——此时给提示让用户把整个目录打包成 zip 再拖。
"""
import os
import zipfile

from .. import config
from . import register_unpacker
from .base import BaseUnpacker
from .archive import ExtractionBudget, extract_zip


@register_unpacker
class CxFreezeUnpacker(BaseUnpacker):
    id = "cxfreeze"
    label_key = "unpacker.cxfreeze"
    label = "cx_Freeze extractor"
    packager = "cxfreeze"
    restorable = True

    def available(self) -> bool:
        return True

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        out_root = os.path.join(workdir, config.EXTRACT_SUBDIR)
        os.makedirs(out_root, exist_ok=True)
        budget = ExtractionBudget()

        # zip（用户打包了整个目录）或带内嵌 zip 的 exe：先解外层
        try:
            with zipfile.ZipFile(file_path) as zf:
                extract_zip(job, zf, out_root, budget)
        except zipfile.BadZipFile:
            pass  # 非 zip，指纹命中的字符串型样本，只能裸放

        notes = []
        if not os.listdir(out_root):
            notes.append("cxfreeze_needs_dir_zip")
            return {"extract_dir": out_root, "pyc_files": [], "notes": notes}

        # 内层 library.zip 再解一层
        for base, _dirs, files in os.walk(out_root):
            for fn in files:
                if fn.lower() == "library.zip":
                    inner = os.path.join(base, fn)
                    try:
                        with zipfile.ZipFile(inner) as zf:
                            extract_zip(job, zf, os.path.join(base, "library_zip"), budget)
                        notes.append("library_zip_extracted")
                    except zipfile.BadZipFile:
                        pass

        pyc_files = []
        for base, _dirs, files in os.walk(out_root):
            for fn in files:
                if fn.lower().endswith((".pyc", ".pyo")):
                    pyc_files.append(os.path.join(base, fn))
        job.log(f"cx_Freeze: {len(pyc_files)} bytecode files")
        return {"extract_dir": out_root, "pyc_files": pyc_files, "notes": notes}
