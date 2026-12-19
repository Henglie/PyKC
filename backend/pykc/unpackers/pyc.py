"""Raw bytecode needs no extraction: preserve a copy in the unpacked tree."""
import os
import shutil

from .. import config
from . import register_unpacker
from .base import BaseUnpacker


@register_unpacker
class BytecodeUnpacker(BaseUnpacker):
    id = "pyc"
    packager = "pyc"
    label = "Raw Python bytecode"
    label_key = "unpacker.pyc"
    restorable = True

    def available(self):
        return True

    def unpack(self, job, file_path, workdir):
        root = os.path.join(workdir, config.EXTRACT_SUBDIR)
        os.makedirs(root, exist_ok=True)
        name = os.path.basename(file_path)
        if not name.lower().endswith((".pyc", ".pyo")):
            name += ".pyc"
        target = os.path.join(root, name)
        shutil.copyfile(file_path, target)
        return {"extract_dir": root, "pyc_files": [target], "notes": []}
