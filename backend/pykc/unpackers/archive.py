"""Bounded, cancellable ZIP extraction, including shared nested-archive budgets."""
import os
import stat

from .. import config
from ..proc import JobCanceled


class ExtractionBudget:
    def __init__(self):
        self.bytes = 0
        self.members = 0


def extract_zip(job, archive, destination, budget=None):
    budget = budget or ExtractionBudget()
    root = os.path.realpath(destination)
    members = archive.infolist()
    budget.members += len(members)
    if budget.members > config.ZIP_MEMBER_LIMIT:
        raise ValueError("archive_member_limit")
    if budget.bytes + sum(m.file_size for m in members) > config.ZIP_EXPANDED_LIMIT:
        raise ValueError("archive_expanded_limit")
    seen = set()
    for member in members:
        if job.cancel_requested:
            raise JobCanceled()
        parts = member.filename.replace("\\", "/").split("/")
        if parts[0] == "" or ".." in parts or any(":" in part for part in parts):
            raise ValueError("unsafe_archive_path")
        if stat.S_ISLNK(member.external_attr >> 16):
            raise ValueError("archive_symlink")
        if member.file_size > config.ZIP_FILE_LIMIT:
            raise ValueError("archive_file_limit")
        target = os.path.realpath(os.path.join(root, *parts))
        if os.path.commonpath([root, target]) != root:
            raise ValueError("unsafe_archive_path")
        if member.is_dir():
            os.makedirs(target, exist_ok=True)
            continue
        key = target.casefold()
        if key in seen:
            raise ValueError("duplicate_archive_path")
        seen.add(key)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with archive.open(member) as src, open(target, "wb") as dst:
            while True:
                if job.cancel_requested:
                    raise JobCanceled()
                chunk = src.read(128 * 1024)
                if not chunk:
                    break
                budget.bytes += len(chunk)
                if budget.bytes > config.ZIP_EXPANDED_LIMIT:
                    raise ValueError("archive_expanded_limit")
                dst.write(chunk)
    return budget
