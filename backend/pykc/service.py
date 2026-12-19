"""Shared local job operations for the GUI API and MCP."""
import os
import shutil
from pathlib import Path

from . import analyzer, config, pipeline, tools
from .decompilers import get_decompiler, list_decompilers
from .jobs import manager
from .unpackers import get_unpacker, list_unpackers
from .version import APP_NAME, APP_NAME_EN, APP_VERSION


class ServiceError(Exception):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def version_info():
    return {"version": APP_VERSION, "name": APP_NAME, "name_en": APP_NAME_EN,
            "mcp": {"path": "/mcp", "transport": "streamable-http"}}


def tools_info(refresh=False):
    return {"tools": tools.tool_status(refresh), "decompilers": list_decompilers(),
            "unpackers": list_unpackers()}


def get_job(job_id):
    job = manager.get(job_id)
    if job is None:
        raise ServiceError("no_job", 404)
    return job


def local_file(path):
    if not os.path.isabs(path):
        raise ServiceError("absolute_path_required")
    result = Path(path).resolve()
    if not result.is_file():
        raise ServiceError("file_not_found", 404)
    return result


def analyze_file(path):
    return analyzer.identify(str(local_file(path)))


def start_job(job_id, opts=None):
    if opts is None:
        opts = {"mode": "auto"}
    if not isinstance(opts, dict) or opts.get("mode", "auto") not in ("auto", "manual"):
        raise ServiceError("invalid_options")
    if opts.get("mode") == "manual":
        if not opts.get("decompiler"):
            raise ServiceError("no_decompiler")
        if not isinstance(opts["decompiler"], str):
            raise ServiceError("unknown_decompiler")
        dec = get_decompiler(opts["decompiler"])
        if dec is None:
            raise ServiceError("unknown_decompiler")
        if not dec().available():
            raise ServiceError("tool_not_installed:" + opts["decompiler"])
        if opts.get("unpacker"):
            if not isinstance(opts["unpacker"], str):
                raise ServiceError("unknown_unpacker")
            unpacker = get_unpacker(opts["unpacker"])
            if unpacker is None or not unpacker.restorable:
                raise ServiceError("unknown_unpacker")
            if not unpacker().available():
                raise ServiceError("tool_not_installed:" + opts["unpacker"])
    job = get_job(job_id)
    with job.operation_lock:
        if manager.get(job_id) is not job:
            raise ServiceError("no_job", 404)
        try:
            manager.start(job, pipeline.run_job, opts)
        except RuntimeError:
            raise ServiceError("running", 409) from None
    return job


def start_file(path, opts=None):
    source = local_file(path)
    if source.stat().st_size > 2 * 1024 * 1024 * 1024:
        raise ServiceError("file_too_large", 413)
    job = manager.create(source.name, origin="mcp", publish=False)
    try:
        shutil.copyfile(source, job.upload_path)
        manager.publish(job)
        start_job(job.id, opts)
    except Exception:
        if manager.get(job.id) is job:
            cleanup_job(job.id)
        else:
            from send2trash import send2trash
            send2trash(job.workdir)
        raise
    return job


def cancel_job(job_id):
    job = get_job(job_id)
    if job.state != "running":
        return {"ok": False, "state": job.state}
    return {"ok": manager.request_cancel(job)}


def cleanup_job(job_id):
    job = get_job(job_id)
    with job.operation_lock:
        if manager.get(job_id) is not job:
            raise ServiceError("no_job", 404)
        if job.thread and job.thread.is_alive():
            raise ServiceError("running", 409)
        from send2trash import send2trash
        send2trash(job.workdir)
        with manager._lock:
            manager._jobs.pop(job_id, None)
    return {"ok": True}


def snapshot(job_id, event_offset=0, event_limit=100):
    job = get_job(job_id)
    result = job.snapshot()
    with job._lock:
        events = job.events[event_offset:event_offset + event_limit]
        progress = next((ev for ev in reversed(job.events) if ev["type"] == "progress"), None)
        result.update(progress=progress, events=list(events), next_event_offset=event_offset + len(events))
    return result


def preview(job_id, limit=2 * 1024 * 1024):
    job = get_job(job_id)
    main = job.result.get("main")
    if not main or not os.path.isfile(main.get("source_path", "")):
        raise ServiceError("no_preview", 404)
    with open(main["source_path"], encoding="utf-8", errors="replace") as f:
        text = f.read(limit + 1)
    return {"name": main["pyc"], "tool": main["tool"], "pyver": main["pyver"],
            "source": text[:limit], "truncated": len(text) > limit}


def read_source(job_id, relative_path, offset=0, limit=120000):
    job = get_job(job_id)
    root = Path(job.workdir, config.SOURCE_SUBDIR).resolve()
    path = (root / relative_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ServiceError("source_file_not_found", 404)
    with path.open(encoding="utf-8", errors="replace") as f:
        f.read(offset)
        text = f.read(limit + 1)
    return {"name": path.relative_to(root).as_posix(), "source": text[:limit],
            "truncated": len(text) > limit, "next_offset": offset + min(limit, len(text))}


def artifacts(job_id, base_url):
    job = get_job(job_id)
    files = []
    for kind, item in job.result.get("downloads", {}).items():
        if os.path.isfile(item["path"]):
            files.append({"kind": kind, "name": item["name"], "path": item["path"],
                          "size": os.path.getsize(item["path"]),
                          "url": f"{base_url}/api/job/{job_id}/download/{kind}"})
    return {"job_id": job_id, "state": job.state, "artifacts": files}
