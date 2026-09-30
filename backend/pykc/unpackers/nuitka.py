"""Nuitka：只检测，不解包——编译到 C，源码不可还原，给用户明确结论。"""
from . import register_unpacker
from .base import BaseUnpacker


@register_unpacker
class NuitkaUnpacker(BaseUnpacker):
    id = "nuitka"
    label_key = "unpacker.nuitka"
    label = "Nuitka (detect only)"
    packager = "nuitka"
    restorable = False

    def available(self) -> bool:
        return True

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        return {"extract_dir": None, "pyc_files": [], "notes": ["nuitka_not_restorable"]}
