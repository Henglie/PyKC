"""子进程工具执行：统一超时、取消、编码处理。

所有外部工具（解包器/反编译器）都是独立进程调用——超时可控、可取消，
也顺带把故障（崩溃/挂死）隔离在进程边界内。
"""
import os
import signal
import subprocess

from . import config


def _base_env() -> dict:
    env = os.environ.copy()
    # Windows 下子进程输出统一 UTF-8，防 GBK 乱码
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _popen_kwargs() -> dict:
    if os.name == "nt":
        # 外部工具绝不弹窗（控制台闪窗/断言框都尽量压制；弹窗会挂死等待交互）
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    # POSIX 建新进程组，超时/取消可整组击杀
    return {"start_new_session": True}


def kill_tree(proc):
    """杀掉子进程及其全部后代。

    Windows 上 venv 的 CLI 启动器会再拉真解释器子进程，只杀壳会留孤儿
    继续吃 CPU——必须 taskkill /T；POSIX 走进程组。
    """
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return
        except OSError:
            pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            try:
                proc.kill()
            except OSError:
                pass


def run_tool(job, args, cwd=None, timeout=config.PER_FILE_TIMEOUT, stdout_to_file=None):
    """跑一个外部工具。

    job: 用于登记当前进程（可取消）。stdout_to_file: 指定则 stdout 重定向写文件（大结果省内存）。
    返回 (returncode, stdout_text, stderr_text, timed_out)
    """
    timed_out = False
    out_fh = None
    try:
        out_fh = open(stdout_to_file, "wb") if stdout_to_file else subprocess.PIPE
        proc = subprocess.Popen(
            [str(a) for a in args],
            cwd=cwd,
            stdout=out_fh if stdout_to_file else subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_base_env(),
            **_popen_kwargs(),
        )
        job.current_procs.add(proc)
        try:
            _out, _err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_tree(proc)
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


class JobCanceled(Exception):
    """用户取消，冒泡到 pipeline 收口。"""


def python_tool_args(module: str, extra: list) -> list:
    """venv 解释器 + -m 方式调用，跨平台不依赖 Scripts 目录进 PATH。"""
    return [config.SELF_PYTHON, "-m", module, *extra]
