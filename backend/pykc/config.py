"""路径与常量：全部由仓库根推导，绝不含写死的机器路径。"""
import os
import sys

# backend/pykc/config.py -> 仓库根
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WEB_DIR = os.path.join(ROOT, "web")
WORKSPACE_ROOT = os.path.join(ROOT, "工作区")
THIRD_PARTY_DIR = os.path.join(ROOT, "third_party")      # 运行时装配区（gitignore）
THIRD_PARTY_BIN = os.path.join(THIRD_PARTY_DIR, "bin")   # pycdc 等二进制
PYLINGUAL_ENV = os.path.join(THIRD_PARTY_DIR, "pylingual-venv")
PYLINGUAL_MODELS = os.path.join(THIRD_PARTY_DIR, "pylingual-models")
PYINSTXTRACTOR_ENV = os.path.join(THIRD_PARTY_DIR, "pyinstxtractor-venv")
UPLOAD_SUBDIR = "上传"
SOURCE_SUBDIR = "还原源码"
EXTRACT_SUBDIR = "解包产物"
ZIPS_SUBDIR = "打包"

# 服务只绑本机
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

# 单文件反编译超时（秒）；超时视为该工具对该文件失败，链路自动降级
PER_FILE_TIMEOUT = 180
# 解包整体超时
UNPACK_TIMEOUT = 600

# Release safeguards: budgets are shared across nested ZIPs / simultaneous jobs.
MAX_TOOL_PROCESSES = 8
TOOL_OUTPUT_LIMIT = 16 * 1024 * 1024
ZIP_EXPANDED_LIMIT = 4 * 1024 * 1024 * 1024
ZIP_MEMBER_LIMIT = 100_000
ZIP_FILE_LIMIT = 2 * 1024 * 1024 * 1024

# 后端进程自身用的解释器（venv 内），外部工具全部经它以 -m 方式调用
SELF_PYTHON = sys.executable


def job_dir(job_id: str) -> str:
    return os.path.join(WORKSPACE_ROOT, job_id)


def ensure_dirs() -> None:
    for d in (WORKSPACE_ROOT, THIRD_PARTY_BIN):
        os.makedirs(d, exist_ok=True)


def rel_to_root(path: str) -> str:
    """把绝对路径转成相对仓库根的展示路径，失败原样返回。"""
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path
