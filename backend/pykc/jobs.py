"""任务管理：上传文件建任务，后台线程跑流水线，SSE 推进度。

单用户本地工具，不做持久化——进程退出工作区仍在磁盘，任务表只在内存。
"""
import os
import queue
import re
import threading
import time
import uuid

from . import config


class Job:
    def __init__(self, upload_name: str, origin="gui"):
        self.id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.upload_name = upload_name
        self.origin = origin
        self.workdir = config.job_dir(self.id)
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(upload_name.replace("\\", "/"))).rstrip(". ")
        safe = safe or "upload.bin"
        if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", safe.split(".")[0], re.I):
            safe = "_" + safe
        stem, ext = os.path.splitext(safe)
        safe = stem[:120] + ext[:20]
        self.upload_path = os.path.join(self.workdir, config.UPLOAD_SUBDIR, safe)
        self.state = "uploaded"  # uploaded / running / done / error / canceled
        self.error = None
        self.result = {}
        self.events = []
        self.created = time.time()
        self.generation = 0
        self.thread = None
        self.cancel_requested = False
        self._subs = []
        self._lock = threading.Lock()
        self.operation_lock = threading.Lock()
        # 供取消时杀掉当前在跑的全部子进程（并行还原时有多个）
        self.current_procs = set()
        self.process_lock = threading.Lock()

    # ---- 事件 ----
    def emit(self, ev_type: str, **data):
        ev = {"type": ev_type, "time": round(time.time(), 3), **data}
        with self._lock:
            self.events.append(ev)
            dead = []
            for q in self._subs:
                try:
                    q.put_nowait(ev)
                except Exception:
                    dead.append(q)
            for q in dead:
                self._subs.remove(q)

    def subscribe(self):
        q = queue.Queue()
        with self._lock:
            self._subs.append(q)
            replay = list(self.events)
        return replay, q

    def unsubscribe(self, q):
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def progress(self, percent, stage, detail="", phase=None):
        self.emit("progress", percent=round(percent, 1), stage=stage, detail=detail, phase=phase)

    def log(self, message, level="info"):
        self.emit("log", message=message, level=level)

    # ---- 状态流转 ----
    def finish(self, state: str, error: str | None = None):
        self.state = state
        self.error = error
        self.emit("finish", state=state, error=error)

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "name": self.upload_name,
            "origin": self.origin,
            "state": self.state,
            "error": self.error,
            "created": self.created,
            "generation": self.generation,
            "result": self.result,
        }


class JobManager:
    def __init__(self):
        self._jobs = {}
        self._lock = threading.Lock()

    def create(self, upload_name: str, origin="gui", publish=True) -> Job:
        job = Job(upload_name, origin)
        os.makedirs(os.path.dirname(job.upload_path), exist_ok=True)
        if publish:
            self.publish(job)
        return job

    def publish(self, job):
        with self._lock:
            self._jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def all(self) -> list[dict]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j.created, reverse=True)
        return [j.snapshot() for j in jobs]

    def start(self, job: Job, runner, opts: dict):
        def _wrap():
            try:
                runner(job, opts or {})
            except Exception as exc:  # 兜底：任何未捕获异常都收口成任务失败
                import traceback
                job.log(traceback.format_exc(limit=4), level="error")
                job.finish("error", f"{type(exc).__name__}: {exc}")

        with job._lock:
            if job.thread and job.thread.is_alive():
                raise RuntimeError("job already running")
            job.result.clear()
            job.events.clear()
            job.error = None
            job.cancel_requested = False
            job.state = "running"
            job.generation += 1
            job.thread = threading.Thread(target=_wrap, name=f"job-{job.id}", daemon=True)
            job.thread.start()

    def request_cancel(self, job: Job) -> bool:
        from .proc import kill_tree
        with job.process_lock:
            job.cancel_requested = True
            procs = list(job.current_procs)
        for proc in procs:
            kill_tree(proc)
        return True


manager = JobManager()
