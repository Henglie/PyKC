"""py2exe 提取：exe 尾部内嵌 ZIP，整包解开；PYTHONSCRIPT 资源尽力还原。

py2exe 把主脚本 marshal 进 PYTHONSCRIPT 资源、依赖库打进内嵌 zip。
zip 部分直接提取；PYTHONSCRIPT 的 marshal 随目标 Python 版本而异，
本机能解多少解多少，解不动时保留原样并给提示（真样本验收挂 HUMAN-1）。
"""
import os
import zipfile

from .. import config
from . import register_unpacker
from .base import BaseUnpacker
from .archive import extract_zip


def _extract_zip(job, file_path: str, out_root: str) -> str:
    os.makedirs(out_root, exist_ok=True)
    with zipfile.ZipFile(file_path) as zf:
        extract_zip(job, zf, out_root)
    return out_root


@register_unpacker
class Py2ExeUnpacker(BaseUnpacker):
    id = "py2exe"
    label_key = "unpacker.py2exe"
    label = "py2exe ZIP extractor"
    packager = "py2exe"
    restorable = True

    def available(self) -> bool:
        return True  # 纯 zipfile，宿主自带

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        out_root = os.path.join(workdir, config.EXTRACT_SUBDIR)
        _extract_zip(job, file_path, out_root)

        notes = []
        pyc_files = []
        for base, _dirs, files in os.walk(out_root):
            for fn in files:
                low = fn.lower()
                if low.endswith((".pyc", ".pyo")):
                    pyc_files.append(os.path.join(base, fn))
                elif low == "pythonscript":
                    out_pyc = self._try_pythonscript(os.path.join(base, fn), out_root)
                    if out_pyc:
                        pyc_files.append(out_pyc)
                    else:
                        notes.append("pythonscript_kept_raw")

        job.log(f"py2exe: {len(pyc_files)} bytecode files")
        return {"extract_dir": out_root, "pyc_files": pyc_files, "notes": notes}

    def _try_pythonscript(self, res_path: str, out_root: str) -> str | None:
        """PYTHONSCRIPT 资源：头部若干字节元信息后跟 marshal 的 code 对象。
        用本机 marshal 试各偏移，解出即写 pyc；解不出返回 None。"""
        import marshal
        with open(res_path, "rb") as f:
            data = f.read()
        for off in range(0, min(64, len(data))):
            try:
                code = marshal.loads(data[off:])
            except Exception:
                continue
            if hasattr(code, "co_code"):
                import importlib.util
                magic = importlib.util.MAGIC_NUMBER
                out = res_path + ".pyc"
                with open(out, "wb") as w:
                    w.write(magic + b"\x00" * 12)  # 头部魔数按本机补，仅供阅读
                    w.write(data[off:])
                return out
        return None
