"""解包器注册表。新增解包器 = 新文件 + 此处一行 import。"""
from .base import BaseUnpacker

UNPACKERS: dict[str, type[BaseUnpacker]] = {}


def register_unpacker(cls: type[BaseUnpacker]) -> type[BaseUnpacker]:
    UNPACKERS[cls.id] = cls
    return cls


def get_unpacker(packager: str) -> type[BaseUnpacker] | None:
    return UNPACKERS.get(packager)


def list_unpackers() -> list[dict]:
    return [
        {"id": c.id, "label_key": c.label_key, "label": c.label,
         "packager": c.packager, "restorable": c.restorable,
         "available": c().available()}
        for c in UNPACKERS.values()
    ]


from . import pyinstaller  # noqa: E402,F401  (import 即注册)
from . import py2exe       # noqa: E402,F401
from . import cxfreeze     # noqa: E402,F401
from . import zipapp       # noqa: E402,F401
from . import nuitka       # noqa: E402,F401
from . import pyc          # noqa: E402,F401
