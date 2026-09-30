// 中文（简体）—— i18n 主表，结构必须与 en.js 镜像
export default {
  "app.title": "Python 快拆",
  "app.foot": "全程本地处理，文件不出门 · 仅用于找回你自己的源码",

  "drop.title": "拖入 Python 打包程序",
  "drop.hint": "支持 PyInstaller / py2exe / cx_Freeze / zipapp / Nuitka / .pyc，识别交给智能适配",
  "drop.browse": "选择文件",
  "drop.badfile": "这个文件看不出来历，试试智能拆解或换一个文件",

  "btn.tear": "一键拆解",
  "btn.cancel": "取消",

  "file.ready": "已就绪",

  "stage.identify": "识别打包器",
  "stage.unpack": "解包",
  "stage.collect": "清点字节码",
  "stage.decompile": "还原源码",
  "stage.package": "打包产出",
  "stage.waiting": "等待开始",

  "result.packager": "打包器",
  "result.version": "Python 版本",
  "result.files": "源码文件",
  "result.failed": "还原失败",
  "result.skipped": "跳过标准库",
  "result.chain": "工具链",
  "result.main": "主脚本",

  "packager.pyinstaller": "PyInstaller",
  "packager.py2exe": "py2exe",
  "packager.cxfreeze": "cx_Freeze",
  "packager.zipapp": "zipapp",
  "packager.nuitka": "Nuitka",
  "packager.pyc": "裸 pyc",
  "packager.unknown": "未识别",

  "preview.title": "主脚本源码",
  "preview.copy": "复制源码",
  "preview.copied": "已复制到剪贴板",
  "preview.none": "（该文件没有可预览的还原源码）",

  "download.source": "下载源码文件",
  "download.unpacked": "下载解包文件",
  "download.notready": "还没拆完，稍等",

  "manual.title": "手动模式",
  "manual.hint": "懂行的进：自选工具重跑当前文件",
  "manual.unpacker": "解包工具",
  "manual.decompiler": "反编译工具",
  "manual.run": "按我的选择重跑",
  "manual.auto": "（智能适配）",

  "tools.title": "工具箱状态",
  "tools.ok": "就绪",
  "tools.missing": "未安装",
  "tools.howto": "装配：py 工具/装配.py --all",

  "unpacker.pyinstaller": "pyinstxtractor-ng · PyInstaller",
  "unpacker.py2exe": "ZIP 提取 · py2exe",
  "unpacker.cxfreeze": "目录提取 · cx_Freeze",
  "unpacker.zipapp": "zipapp 提取",
  "unpacker.nuitka": "Nuitka（仅识别）",

  "decompiler.uncompyle6": "uncompyle6 · 2.4-3.8",
  "decompiler.decompyle3": "decompyle3 · 3.7-3.8 优选",
  "decompiler.pycdc": "pycdc · 3.9+ 兜底",
  "decompiler.pylingual": "pylingual · 3.7-3.13 最佳",
  "decompiler.disasm": "反汇编兜底 · pydisasm",

  "theme.auto": "主题：跟随系统",
  "theme.light": "主题：浅色",
  "theme.dark": "主题：深色",
  "theme.seed": "主题色",

  "state.running": "拆解中",
  "state.done": "完成",
  "state.error": "失败",
  "state.canceled": "已取消",

  "err.unknown_format": "认不出这个打包格式（也不是裸 pyc）",
  "err.nuitka_compiled": "检测到 Nuitka：已编译为 C，源码无法还原",
  "err.no_bytecode_found": "解包完成但没找到字节码文件",
  "err.no_user_code": "里面全是标准库，没有用户代码",
  "err.tool_not_installed": "所需工具未安装",
  "err.timeout": "工具处理超时",
  "err.job_failed": "任务失败",
  "err.upload_first": "先拖入文件",
  "err.pick_tools": "先选好工具",

  "toast.started": "开始拆解",
  "toast.canceled": "已取消",
  "toast.rerun": "按你选的工具重跑",
};
