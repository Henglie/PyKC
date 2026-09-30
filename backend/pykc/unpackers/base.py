"""解包器基类与公共小工具。"""
import os


class BaseUnpacker:
    id = ""            # 展示用 id（英文）
    label_key = ""     # i18n key（前端翻译）
    label = ""         # 英文兜底标签
    packager = ""      # 对应 analyzer 识别出的 packager id
    restorable = True  # 该打包器是否可能还原源码

    def available(self) -> bool:
        raise NotImplementedError

    def unpack(self, job, file_path: str, workdir: str) -> dict:
        """解包到 workdir 下。返回 {extract_dir, pyc_files, notes}。"""
        raise NotImplementedError


def find_extract_dir(workdir: str, prefer_stem: str = "") -> str | None:
    """在 workdir 里找解包产物目录：优先 <原名>_extracted，其次任意 *_extracted /
    唯一子目录。pyinstxtractor-ng 等工具的输出目录命名随版本有差异，这里只认目录形态。"""
    candidates = []
    for name in os.listdir(workdir):
        p = os.path.join(workdir, name)
        if os.path.isdir(p):
            candidates.append(p)
    if not candidates:
        return None
    for p in candidates:
        base = os.path.basename(p)
        if base == f"{prefer_stem}_extracted" or base.endswith("_extracted"):
            return p
    if len(candidates) == 1:
        return candidates[0]
    return max(candidates, key=lambda p: dir_file_count(p))


def dir_file_count(path: str) -> int:
    total = 0
    for _base, _dirs, files in os.walk(path):
        total += len(files)
    return total
