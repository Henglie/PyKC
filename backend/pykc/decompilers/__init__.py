"""反编译器注册表 + 智能链选择。新增反编译器 = 新文件 + 此处一行 import。"""
from .base import BaseDecompiler, parse_version

DECOMPILERS: dict[str, type[BaseDecompiler]] = {}


def register_decompiler(cls: type[BaseDecompiler]) -> type[BaseDecompiler]:
    DECOMPILERS[cls.id] = cls
    return cls


def get_decompiler(dec_id: str) -> type[BaseDecompiler] | None:
    return DECOMPILERS.get(dec_id)


def list_decompilers() -> list[dict]:
    return [
        {"id": c.id, "label_key": c.label_key, "label": c.label,
         "priority": c.priority, "available": c().available()}
        for c in sorted(DECOMPILERS.values(), key=lambda c: c.priority)
    ]


def auto_chain(version: str | None) -> list[str]:
    """智能适配：按 pyc 版本给出「可用且装了」的反编译器尝试顺序。

    未识别版本按现代版本处理（pylingual → pycdc → 反汇编）。
    """
    v = parse_version(version)
    chain = []
    if v is None:
        chain = ["pylingual", "pycdc", "uncompyle6", "disasm"]
    elif v <= (3, 6):
        chain = ["uncompyle6", "pylingual", "disasm"]
    elif v <= (3, 8):
        chain = ["decompyle3", "uncompyle6", "pylingual", "pycdc", "disasm"]
    else:
        chain = ["pylingual", "pycdc", "disasm"]
    from ..tools import pylingual_available
    installed = [c for c in chain if DECOMPILERS[c]().available()
                 and (c != "pylingual" or pylingual_available(version))]
    if not installed:
        installed = ["disasm"]
    return installed


from . import uncompyle6  # noqa: E402,F401  (import 即注册)
from . import decompyle3  # noqa: E402,F401
from . import pycdc       # noqa: E402,F401
from . import pylingual   # noqa: E402,F401
from . import disasm      # noqa: E402,F401
