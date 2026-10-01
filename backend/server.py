"""Python 快拆 · 服务入口。

启动：python backend/server.py [--port 8765] [--no-browser]
只监听 127.0.0.1；web/ 静态托管；SSE 推进度。
"""
import argparse
import json
import os
import queue
import sys
import threading
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, Response, jsonify, request, send_from_directory  # noqa: E402

from pykc import analyzer, config, pipeline, tools  # noqa: E402
from pykc.decompilers import list_decompilers  # noqa: E402
from pykc.jobs import manager  # noqa: E402
from pykc.unpackers import list_unpackers  # noqa: E402
from pykc.version import APP_NAME, APP_NAME_EN, APP_VERSION  # noqa: E402

app = Flask(__name__, static_folder=config.WEB_DIR, static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 * 1024  # 2GB 上限

TERMINAL_STATES = ("done", "error", "canceled")


# ── 页面 ──
@app.route("/")
def index():
    return send_from_directory(config.WEB_DIR, "index.html")


# ── 基础信息 ──
@app.get("/api/version")
def api_version():
    return jsonify(version=APP_VERSION, name=APP_NAME, name_en=APP_NAME_EN)


@app.get("/api/tools")
def api_tools():
    refresh = request.args.get("refresh") == "1"
    return jsonify(tools=tools.tool_status(refresh),
                   decompilers=list_decompilers(),
                   unpackers=list_unpackers())


# ── 任务 ──
@app.post("/api/job")
def api_job_create():
    f = request.files.get("file")
    if f is None or not f.filename:
        return jsonify(error="no_file"), 400
    job = manager.create(f.filename)
    f.save(job.upload_path)
    size = os.path.getsize(job.upload_path)
    return jsonify(job_id=job.id, name=job.upload_name, size=size)


@app.post("/api/job/<job_id>/start")
def api_job_start(job_id):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    if job.thread and job.thread.is_alive():
        return jsonify(error="running"), 409
    opts = request.get_json(silent=True) or {}
    if opts.get("mode") == "manual":
        if not opts.get("decompiler"):
            return jsonify(error="no_decompiler"), 400
    # 重跑：清掉上次结果与事件，保留工作目录（覆盖写）
    job.result.clear()
    job.error = None
    job.cancel_requested = False
    manager.start(job, pipeline.run_job, opts)
    return jsonify(ok=True)


@app.post("/api/job/<job_id>/cancel")
def api_job_cancel(job_id):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    return jsonify(ok=manager.request_cancel(job))


@app.post("/api/job/<job_id>/cleanup")
def api_job_cleanup(job_id):
    """清理任务工作区（送回收站，不硬删）。"""
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    if job.thread and job.thread.is_alive():
        return jsonify(error="running"), 409
    from send2trash import send2trash
    try:
        send2trash(job.workdir)
    except Exception as exc:
        return jsonify(error=str(exc)), 500
    with manager._lock:
        manager._jobs.pop(job_id, None)
    return jsonify(ok=True)


@app.get("/api/job/<job_id>")
def api_job_get(job_id):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    return jsonify(job.snapshot())


@app.get("/api/jobs")
def api_jobs():
    return jsonify(jobs=manager.all())


@app.get("/api/job/<job_id>/events")
def api_job_events(job_id):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404

    def gen():
        replay, q = job.subscribe()
        for ev in replay:
            yield sse_pack(ev)
        while True:
            try:
                ev = q.get(timeout=15)
                yield sse_pack(ev)
                if ev.get("type") == "finish":
                    break
            except queue.Empty:
                if job.state in TERMINAL_STATES:
                    yield sse_pack({"type": "finish", "state": job.state, "error": job.error})
                    break
                yield ": ping\n\n"

    resp = Response(gen(), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


def sse_pack(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


@app.get("/api/job/<job_id>/preview")
def api_job_preview(job_id):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    main = job.result.get("main")
    if not main or not os.path.isfile(main.get("source_path", "")):
        return jsonify(error="no_preview"), 404
    with open(main["source_path"], "r", encoding="utf-8", errors="replace") as f:
        source = f.read(2 * 1024 * 1024)
    return jsonify(name=main["pyc"], tool=main["tool"], pyver=main["pyver"],
                   source=source, truncated=len(source) >= 2 * 1024 * 1024)


@app.get("/api/job/<job_id>/download/<which>")
def api_job_download(job_id, which):
    job = manager.get(job_id)
    if job is None:
        return jsonify(error="no_job"), 404
    dl = job.result.get("downloads", {}).get(which)
    if not dl or not os.path.isfile(dl["path"]):
        return jsonify(error="not_ready"), 404
    from flask import send_file
    return send_file(dl["path"], as_attachment=True, download_name=dl["name"])


@app.get("/api/analyze")
def api_analyze():
    """快速识别（不建任务）：?path= 服务端本地路径。调试用。"""
    path = request.args.get("path", "")
    if not os.path.isfile(path):
        return jsonify(error="file_not_found"), 400
    return jsonify(analyzer.identify(path))


def main():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} ({APP_NAME_EN}) server")
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    parser.add_argument("--host", default=config.HOST)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    config.ensure_dirs()
    url = f"http://{args.host}:{args.port}"
    print(f"[{APP_NAME}] v{APP_VERSION}  {url}", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    # 本地单人工具：flask 内置线程服务器足够，不开 reloader
    app.run(host=args.host, port=args.port, threaded=True, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
