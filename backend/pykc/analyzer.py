"""智能识别：打包器指纹 + pyc 魔数定版本。

识别优先级（强指纹优先）：
  PyInstaller（MEI cookie，带 Python 版本号） > Nuitka（字符串指纹，明确不可还原）
  > py2exe（内嵌 ZIP 且含 PYTHONSCRIPT） > zipapp（shebang/zip + __main__.py）
  > cx_Freeze（字符串指纹 + 内嵌 ZIP）。
pyc 魔数优先查 xdis 的全量表（随依赖安装），内建表兜底常见版本。
"""
import io
import os
import re
import struct
import sys
import zipfile

PYI_COOKIE_MAGIC = b"MEI\x0c\x0b\x0a\x0b"

# 内建魔数表（int → 版本串），xdis 缺失/不认识时兜底
_BUILTIN_MAGIC = {
    20121: "1.5", 50695: "2.0", 50826: "2.1", 60202: "2.2", 62011: "2.3",
    62061: "2.4", 62131: "2.5", 62151: "2.6", 62211: "2.7",
    3000: "3.0", 3010: "3.1", 3020: "3.2", 3030: "3.3", 3310: "3.4",
    3320: "3.5", 3379: "3.6", 3394: "3.7", 3413: "3.8", 3425: "3.9",
    3439: "3.10", 3495: "3.11", 3531: "3.12", 3571: "3.13", 3627: "3.14",
}


def _magic_versions() -> dict:
    table = dict(_BUILTIN_MAGIC)
    try:
        from xdis.magics import magics  # version string -> magic bytes
        for ver, mbytes in magics.items():
            match = re.match(r"(\d+\.\d+)", ver)
            if match and isinstance(mbytes, (bytes, bytearray)) and len(mbytes) >= 2:
                table[int.from_bytes(mbytes[:2], "little")] = match.group(1)
    except Exception:
        pass
    return table


MAGIC_TABLE = _magic_versions()


def pyc_version_from_bytes(head: bytes) -> str | None:
    """pyc 文件头前 4 字节（魔数+CRLF）→ 版本串。"""
    if len(head) < 4 or head[2:4] != b"\r\n":
        return None
    num = int.from_bytes(head[:2], "little")
    return MAGIC_TABLE.get(num)


def pyc_version_from_file(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            return pyc_version_from_bytes(f.read(4))
    except OSError:
        return None


def _read_tail(path: str, size: int = 65536) -> bytes:
    try:
        sz = os.path.getsize(path)
        with open(path, "rb") as f:
            if sz > size:
                f.seek(-size, os.SEEK_END)
            return f.read(size)
    except OSError:
        return b""


def _read_head(path: str, size: int = 4096) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read(size)
    except OSError:
        return b""


def _contains(path: str, needle: bytes) -> bool:
    """整文件流式找字节串，大文件不整读。"""
    try:
        with open(path, "rb") as f:
            window = b""
            while True:
                chunk = f.read(1 << 20)
                if not chunk:
                    return False
                window = window + chunk if len(window) < len(needle) else window[-(len(needle) - 1):] + chunk
                if needle in window:
                    return True
    except OSError:
        return False


def _find_pyi_cookie(tail: bytes):
    """在文件尾部找 PyInstaller cookie，返回 (pyver_int, pylibname, cookie_off_in_tail)。"""
    idx = tail.rfind(PYI_COOKIE_MAGIC)
    while idx != -1:
        # cookie: '!8sIIii64s' = magic, lengthofPackage, toc, tocLen, pyver, pylibname
        if idx + 88 <= len(tail):
            _magic, _lenpkg, _toc, _toclen, pyver, pylib = struct.unpack(
                "!8sIIii64s", tail[idx:idx + 88])
            return pyver, pylib.split(b"\x00")[0].decode("ascii", "replace"), idx
        idx = tail.rfind(PYI_COOKIE_MAGIC, 0, idx)
    return None


def _pyver_int_to_str(pyver: int) -> str | None:
    if pyver <= 0:
        return None
    # cookie 里 pyver 形如 27 / 38 / 311
    if pyver < 100:
        return f"{pyver // 10}.{pyver % 10}"
    return f"{pyver // 100}.{pyver % 100}"


def _pylib_to_ver(pylib: str) -> str | None:
    # python311.dll / libpython3.12.so.1.0
    import re
    m = re.search(r"python(\d)(\d+)", pylib)
    if m:
        return f"{m.group(1)}.{m.group(2)}"
    return None


def _zip_names(path: str) -> list[str] | None:
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.namelist()
    except Exception:
        return None


def identify(path: str) -> dict:
    """识别打包器。返回 {packager, python_version, restorable, evidence, hint}。

    packager: pyinstaller / nuitka / py2exe / cxfreeze / zipapp / unknown
    restorable: 是否可能还原源码（Nuitka 明确 False）
    """
    result = {"packager": "unknown", "python_version": None,
              "restorable": None, "evidence": "", "hint": None}

    if not os.path.isfile(path):
        result["hint"] = "file_not_found"
        return result

    head = _read_head(path)
    tail = _read_tail(path)

    # 1) PyInstaller：尾部 MEI cookie
    cookie = _find_pyi_cookie(tail)
    if cookie:
        pyver, pylib, _off = cookie
        ver = _pyver_int_to_str(pyver) or _pylib_to_ver(pylib)
        result.update(packager="pyinstaller", python_version=ver, restorable=True,
                      evidence=f"PyInstaller cookie (pyver={pyver}, {pylib})")
        return result

    # 2) Nuitka：字符串指纹（onefile 附带 nuitka 標记），编译为 C 无法还原
    if _contains(path, b"Nuitka") or b"__nuitka" in head + tail:
        result.update(packager="nuitka", restorable=False,
                      evidence="Nuitka fingerprint",
                      hint="nuitka_compiled")
        return result

    # 3) 内嵌 ZIP 类（py2exe / zipapp / cx_Freeze onefile）
    names = _zip_names(path)

    if names:
        lower = [n.lower() for n in names]
        if any("pythonscript" in n for n in lower):
            ver = _pyver_from_zip_dll(names)
            result.update(packager="py2exe", python_version=ver, restorable=True,
                          evidence="embedded ZIP with PYTHONSCRIPT")
            return result
        entry = next((n for n in lower if n.rsplit("/", 1)[-1] in ("__main__.py", "__main__.pyc", "__main__.pyo")), None)
        if entry:
            # zipapp：shebang + zip，或纯 zip 带 __main__.py
            ev = "zip with " + entry
            if head.startswith(b"#!"):
                ev = "shebang + zip with " + entry
            result.update(packager="zipapp", restorable=True, evidence=ev)
            return result

    # 4) cx_Freeze：字符串指纹
    if _contains(path, b"cx_Freeze") or _contains(path, b"cxfreeze"):
        result.update(packager="cxfreeze", restorable=True,
                      evidence="cx_Freeze fingerprint", hint="cxfreeze_dir_maybe")
        return result

    # 5) 裸 pyc 直接拖进来：也接（识别它的版本，走反编译链）
    if head[:4].endswith(b"\r\n"):
        ver = pyc_version_from_bytes(head[:4])
        if ver:
            result.update(packager="pyc", python_version=ver, restorable=True,
                          evidence=f"pyc magic ({ver})")
            return result

    result["hint"] = "unknown_format"
    return result


def _pyver_from_zip_dll(names: list[str]) -> str | None:
    import re
    for n in names:
        m = re.search(r"python(\d\d)\.dll", n, re.IGNORECASE)
        if m:
            v = int(m.group(1))
            return f"{v // 10}.{v % 10}"
    return None


def scan_pyc_files(root: str) -> list[str]:
    """收集目录下全部 pyc（含无扩展名的 PyInstaller 主脚本，由解包器负责补头）。"""
    found = []
    for base, _dirs, files in os.walk(root):
        for fn in files:
            low = fn.lower()
            if low.endswith(".pyc") or low.endswith(".pyo"):
                found.append(os.path.join(base, fn))
    return found


def stdlib_top_names() -> set[str]:
    """宿主解释器的标准库顶层名集合，用于过滤解包产物里的标准库噪音。"""
    names = set(getattr(sys, "stdlib_module_names", ()))
    # 宿主版本可能低于目标，补一批长期稳定的纯 py 标准库包名
    names.update({
        "asyncio", "email", "http", "xml", "json", "logging", "unittest",
        "importlib", "collections", "encodings", "ctypes", "distutils",
        "multiprocessing", "pydoc_data", "tkinter", "sqlite3", "urllib",
        "wsgiref", "xmlrpc", "lib2to3", "concurrent", "compression",
    })
    return names
