"""子进程工具执行：统一超时、取消、编码处理。

所有外部工具（解包器/反编译器）都是独立进程调用——超时可控、可取消，
也顺带把故障（崩溃/挂死）隔离在进程边界内。
"""
import os
import signal
import subprocess
import threading
import time

from . import config

_TOOL_SLOTS = threading.BoundedSemaphore(config.MAX_TOOL_PROCESSES)


def _base_env() -> dict:
    env = os.environ.copy()
    # Windows 下子进程输出统一 UTF-8，防 GBK 乱码
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _popen_kwargs() -> dict:
    if os.name == "nt":
        # 外部工具绝不弹窗（控制台闪窗/断言框都尽量压制；弹窗会挂死等待交互）
        return {"creationflags": subprocess.CREATE_NO_WINDOW | 0x00000004}  # CREATE_SUSPENDED until assigned to a Job Object
    # POSIX 建新进程组，超时/取消可整组击杀
    return {"start_new_session": True}


def kill_tree(proc):
    """杀掉子进程及其全部后代。

    Windows 上 venv 的 CLI 启动器会再拉真解释器子进程，只杀壳会留孤儿
    继续吃 CPU——必须 taskkill /T；POSIX 走进程组。
    """
    if os.name == "nt" and proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=10,
            )
            if result.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            proc.kill()
        except OSError:
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            try:
                proc.kill()
            except OSError:
                pass


def run_tool(job, args, cwd=None, timeout=config.PER_FILE_TIMEOUT, stdout_to_file=None, env=None):
    """跑一个外部工具。

    job: 用于登记当前进程（可取消）。stdout_to_file: 指定则 stdout 重定向写文件（大结果省内存）。
    返回 (returncode, stdout_text, stderr_text, timed_out)
    """
    if job.cancel_requested:
        raise JobCanceled()
    while not _TOOL_SLOTS.acquire(timeout=.1):
        if job.cancel_requested:
            raise JobCanceled()
    timed_out, out_fh, proc = False, None, None
    process_group = None
    readers = []
    buffers = [bytearray(), bytearray()]
    overflow = threading.Event()
    stop_reading = threading.Event()
    reader_errors = []

    def drain(pipe, index):
        total = 0
        try:
            while not stop_reading.is_set():
                chunk = pipe.read(64 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > config.TOOL_OUTPUT_LIMIT:
                    overflow.set()
                    # Keep draining until the supervisor kills the process tree.
                    continue
                if index == 0 and out_fh is not None:
                    out_fh.write(chunk)
                else:
                    buffers[index].extend(chunk)
        except Exception as exc:
            if not stop_reading.is_set():
                reader_errors.append(exc)
                overflow.set()
        finally:
            pipe.close()

    try:
        if job.cancel_requested:
            raise JobCanceled()
        out_fh = open(stdout_to_file, "wb") if stdout_to_file else None
        proc = subprocess.Popen(
            [str(a) for a in args],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            env={**_base_env(), **(env or {})},
            **_popen_kwargs(),
        )
        if os.name == "nt":
            from .process_group import WindowsProcessGroup, resume_process
            process_group = WindowsProcessGroup(proc)
            resume_process(proc)
        with job.process_lock:
            job.current_procs.add(proc)
        for index, pipe in enumerate((proc.stdout, proc.stderr)):
            reader = threading.Thread(target=drain, args=(pipe, index), daemon=True)
            readers.append(reader)
            reader.start()
        deadline = time.monotonic() + timeout
        while proc.poll() is None or any(reader.is_alive() for reader in readers):
            if job.cancel_requested or overflow.is_set():
                if process_group is not None:
                    process_group.close()
                kill_tree(proc)
                break
            if time.monotonic() >= deadline:
                timed_out = True
                if process_group is not None:
                    process_group.close()
                kill_tree(proc)
                break
            time.sleep(.05)
        proc.wait()
        if timed_out or job.cancel_requested or overflow.is_set():
            stop_reading.set()
            proc.stdout.close()
            proc.stderr.close()
        for reader in readers:
            reader.join(timeout=1)
        rc = proc.returncode
    finally:
        if proc is not None:
            if process_group is not None:
                process_group.close()
            if proc.poll() is None:
                kill_tree(proc)
                proc.wait()
            stop_reading.set()
            if proc.stdout is not None:
                proc.stdout.close()
            if proc.stderr is not None:
                proc.stderr.close()
            for reader in readers:
                reader.join(timeout=1)
            with job.process_lock:
                job.current_procs.discard(proc)
        if out_fh is not None:
            out_fh.close()
        _TOOL_SLOTS.release()

    if job.cancel_requested:
        raise JobCanceled()
    if reader_errors:
        raise reader_errors[0]
    if overflow.is_set():
        raise ToolOutputLimitExceeded("tool_output_limit_exceeded")
    out_text, err_text = (bytes(buffer).decode("utf-8", "replace") for buffer in buffers)
    return rc, out_text, err_text, timed_out


class JobCanceled(Exception):
    """用户取消，冒泡到 pipeline 收口。"""


class ToolOutputLimitExceeded(RuntimeError):
    """A broken external tool exceeded its bounded output budget."""


def python_tool_args(module: str, extra: list) -> list:
    """venv 解释器 + -m 方式调用，跨平台不依赖 Scripts 目录进 PATH。"""
    return [config.SELF_PYTHON, "-m", module, *extra]
