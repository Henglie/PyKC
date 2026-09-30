// English — must mirror zh.js key structure exactly
export default {
  "app.title": "PyKC",
  "app.foot": "Everything stays local · Only recover source code you own",

  "drop.title": "Drop a Python-packaged program",
  "drop.hint": "PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka / .pyc — smart detect does the rest",
  "drop.browse": "Browse file",
  "drop.badfile": "Cannot tell what this is — try smart teardown or pick another file",

  "btn.tear": "Tear it down",
  "btn.cancel": "Cancel",

  "file.ready": "Ready",

  "stage.identify": "Identifying packager",
  "stage.unpack": "Unpacking",
  "stage.collect": "Listing bytecode",
  "stage.decompile": "Restoring source",
  "stage.package": "Packaging outputs",
  "stage.waiting": "Waiting",

  "result.packager": "Packager",
  "result.version": "Python",
  "result.files": "Source files",
  "result.failed": "Failed",
  "result.skipped": "Stdlib skipped",
  "result.chain": "Tool chain",
  "result.main": "Main script",

  "packager.pyinstaller": "PyInstaller",
  "packager.py2exe": "py2exe",
  "packager.cxfreeze": "cx_Freeze",
  "packager.zipapp": "zipapp",
  "packager.nuitka": "Nuitka",
  "packager.pyc": "raw pyc",
  "packager.unknown": "Unknown",

  "preview.title": "Main script source",
  "preview.copy": "Copy source",
  "preview.copied": "Copied to clipboard",
  "preview.none": "(no previewable restored source)",

  "download.source": "Download source files",
  "download.unpacked": "Download unpacked files",
  "download.notready": "Not finished yet",

  "manual.title": "Manual mode",
  "manual.hint": "For pros: pick tools yourself and rerun",
  "manual.unpacker": "Unpacker",
  "manual.decompiler": "Decompiler",
  "manual.run": "Rerun with my picks",
  "manual.auto": "(smart)",

  "tools.title": "Toolbox status",
  "tools.ok": "ready",
  "tools.missing": "missing",
  "tools.howto": "Assemble: py 工具/装配.py --all",

  "unpacker.pyinstaller": "pyinstxtractor-ng · PyInstaller",
  "unpacker.py2exe": "ZIP extract · py2exe",
  "unpacker.cxfreeze": "Dir extract · cx_Freeze",
  "unpacker.zipapp": "zipapp extract",
  "unpacker.nuitka": "Nuitka (detect only)",

  "decompiler.uncompyle6": "uncompyle6 · 2.4-3.8",
  "decompiler.decompyle3": "decompyle3 · 3.7-3.8 best",
  "decompiler.pycdc": "pycdc · 3.9+ fallback",
  "decompiler.pylingual": "pylingual · 3.7-3.13 best",
  "decompiler.disasm": "Disasm fallback · pydisasm",

  "theme.auto": "Theme: follow system",
  "theme.light": "Theme: light",
  "theme.dark": "Theme: dark",
  "theme.seed": "Theme color",

  "state.running": "Working",
  "state.done": "Done",
  "state.error": "Failed",
  "state.canceled": "Canceled",

  "err.unknown_format": "Unknown pack format (not a raw pyc either)",
  "err.nuitka_compiled": "Nuitka detected: compiled to C, source is not recoverable",
  "err.no_bytecode_found": "Unpacked but no bytecode found",
  "err.no_user_code": "Only stdlib inside, no user code",
  "err.tool_not_installed": "Required tool not installed",
  "err.timeout": "Tool timed out",
  "err.job_failed": "Job failed",
  "err.upload_first": "Drop a file first",
  "err.pick_tools": "Pick tools first",

  "toast.started": "Started",
  "toast.canceled": "Canceled",
  "toast.rerun": "Rerunning with your picks",
};
