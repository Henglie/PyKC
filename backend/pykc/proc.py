"""子进程工具执行：统一超时、取消、编码处理。

所有外部工具（解包器/反编译器）都是独立进程调用——既是架构红线（GPL 隔离），
也换来每个文件独立超时与可取消。
"""
import os
import subprocess

from . import config


def _base_env() -> dict:
    env = os.environ.copy()
    # Windows 下子进程输出统一 UTF-8，防 GBK 乱码
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_tool(job, args, cwd=None, timeout=config.PER_FILE_TIMEOUT, stdout_to_file=None):
    """跑一个外部工具。

    job: 用于登记当前进程（可取消）。stdout_to_file: 指定则 stdout 重定向写文件（大结果省内存）。
    返回 (returncode, stdout_text, stderr_text, timed_out)
    """
    timed_out = False
    out_fh = None
    popen_kwargs = {}
    if os.name == "nt":
        # 外部工具绝不弹窗（控制台闪窗/断言框都尽量压制；弹窗会挂死等待交互）
        popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        out_fh = open(stdout_to_file, "wb") if stdout_to_file else subprocess.PIPE
        proc = subprocess.Popen(
            [str(a) for a in args],
            cwd=cwd,
            stdout=out_fh if stdout_to_file else subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_base_env(),
            **popen_kwargs,
        )
        job.current_procs.add(proc)
        try:
            _out, _err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill(proc)
            _out, _err = proc.communicate()
        rc = proc.returncode
    finally:
        job.current_procs.discard(proc)
        if out_fh and stdout_to_file:
            out_fh.close()

    if stdout_to_file:
        out_text = ""
        err_text = (_err or b"").decode("utf-8", "replace")
    else:
        out_text = (_out or b"").decode("utf-8", "replace")
        err_text = (_err or b"").decode("utf-8", "replace")
    if job.cancel_requested:
        raise JobCanceled()
    return rc, out_text, err_text, timed_out


def _kill(proc):
    try:
        proc.kill()
    except OSError:
        pass


class JobCanceled(Exception):
    """用户取消，冒泡到 pipeline 收口。"""


def python_tool_args(module: str, extra: list) -> list:
    """venv 解释器 + -m 方式调用，跨平台不依赖 Scripts 目录进 PATH。"""
    return [config.SELF_PYTHON, "-m", module, *extra]
