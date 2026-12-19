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

from pykc import config, service  # noqa: E402
from pykc.jobs import manager  # noqa: E402
from pykc.mcp import blueprint as mcp_blueprint  # noqa: E402
from pykc.version import APP_NAME, APP_NAME_EN, APP_VERSION  # noqa: E402

app = Flask(__name__, static_folder=config.WEB_DIR, static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 * 1024  # 2GB 上限
app.register_blueprint(mcp_blueprint)

TERMINAL_STATES = ("done", "error", "canceled")


@app.errorhandler(service.ServiceError)
def service_error(exc):
    return jsonify(error=exc.code), exc.status


# ── 页面 ──
@app.route("/")
def index():
    return send_from_directory(config.WEB_DIR, "index.html")


# ── 基础信息 ──
@app.get("/api/version")
def api_version():
    return jsonify(service.version_info())


@app.get("/api/tools")
def api_tools():
    refresh = request.args.get("refresh") == "1"
    return jsonify(service.tools_info(refresh))


# ── 任务 ──
@app.post("/api/job")
def api_job_create():
    f = request.files.get("file")
    if f is None or not f.filename:
        return jsonify(error="no_file"), 400
    job = manager.create(f.filename, publish=False)
    try:
        f.save(job.upload_path)
        size = os.path.getsize(job.upload_path)
    except Exception:
        from send2trash import send2trash
        send2trash(job.workdir)
        raise service.ServiceError("upload_failed") from None
    manager.publish(job)
    return jsonify(job_id=job.id, name=job.upload_name, size=size)


@app.post("/api/job/<job_id>/start")
def api_job_start(job_id):
    service.start_job(job_id, request.get_json(silent=True))
    return jsonify(ok=True)


@app.post("/api/job/<job_id>/cancel")
def api_job_cancel(job_id):
    return jsonify(service.cancel_job(job_id))


@app.post("/api/job/<job_id>/cleanup")
def api_job_cleanup(job_id):
    """清理任务工作区（送回收站，不硬删）。"""
    try:
        return jsonify(service.cleanup_job(job_id))
    except OSError as exc:
        return jsonify(error=str(exc)), 500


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
        try:
            for ev in replay:
                yield sse_pack(ev)
                if ev.get("type") == "finish":
                    return
            while True:
                try:
                    ev = q.get(timeout=15)
                    yield sse_pack(ev)
                    if ev.get("type") == "finish":
                        return
                except queue.Empty:
                    if job.state in TERMINAL_STATES:
                        yield sse_pack({"type": "finish", "state": job.state, "error": job.error})
                        return
                    yield ": ping\n\n"
        finally:
            job.unsubscribe(q)

    resp = Response(gen(), mimetype="text/event-stream")
    resp.headers["Cache-Control"] = "no-cache"
    resp.headers["X-Accel-Buffering"] = "no"
    return resp


def sse_pack(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"


@app.get("/api/job/<job_id>/preview")
def api_job_preview(job_id):
    return jsonify(service.preview(job_id))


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
    return jsonify(service.analyze_file(request.args.get("path", "")))


def main():
    parser = argparse.ArgumentParser(description=f"{APP_NAME} ({APP_NAME_EN}) server")
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT)
    parser.add_argument("--host", default=config.HOST, choices=[config.HOST])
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
