"""Stateless MCP Streamable HTTP, sharing the GUI's local service/job manager.

Protocol: 2025-11-25 / 2025-06-18 / 2025-03-26. JSON responses, GET 405.
Long jobs are asynchronous: start -> poll job -> preview/artifacts or cancel.
"""
import json
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request

from . import service
from .decompilers import DECOMPILERS
from .jobs import manager
from .unpackers import UNPACKERS

blueprint = Blueprint("mcp", __name__)
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def string(description):
    return {"type": "string", "description": description, "minLength": 1, "maxLength": 32768}


def integer(default, maximum):
    return {"type": "integer", "minimum": 0, "maximum": maximum, "default": default}


JOB = string("Job ID returned by pykc_start or pykc_jobs.")
PATH = string("Absolute path to a file on this computer. No file upload or remote URL.")
OPTIONS = {
    "mode": {"type": "string", "enum": ["auto", "manual"], "default": "auto"},
    "unpacker": {"type": "string", "enum": sorted(name for name, cls in UNPACKERS.items() if cls.restorable)},
    "decompiler": {"type": "string", "enum": sorted(DECOMPILERS)},
}


def tool(name, title, description, properties=None, required=(), readonly=True, destructive=False):
    return {"name": "pykc_" + name, "title": title, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {},
                            "required": list(required), "additionalProperties": False},
            "annotations": {"readOnlyHint": readonly, "destructiveHint": destructive,
                            "idempotentHint": readonly or name in ("cancel",), "openWorldHint": False}}


TOOLS = [
    tool("version", "版本与接口", "Get PyKC version and local MCP endpoint information."),
    tool("tools", "本地工具链", "List unpackers/decompilers and their local availability."),
    tool("analyze", "识别本机文件", "Identify packager and Python version without creating a job.", {"path": PATH}, ["path"]),
    tool("start", "开始拆解", "Copy a local file into a workspace and start asynchronously. Poll pykc_job until done/error/canceled. Manual mode requires a decompiler.", {"path": PATH, **OPTIONS}, ["path"], readonly=False),
    tool("rerun", "重跑任务", "Rerun an existing job with auto or manual tools; prior output is moved to Recycle Bin. Poll pykc_job.", {"job_id": JOB, **OPTIONS}, ["job_id"], readonly=False, destructive=True),
    tool("job", "进度与结果", "Get job state, latest progress, result tree and paged events; use next_event_offset for the next poll.", {"job_id": JOB, "event_offset": integer(0, 10000000), "event_limit": integer(100, 500)}, ["job_id"]),
    tool("jobs", "最近任务", "List jobs in the current GUI/server session."),
    tool("preview", "主脚本预览", "Read main source. A disasm tool marker means assembly, not runnable Python.", {"job_id": JOB, "limit": integer(120000, 2000000)}, ["job_id"]),
    tool("read_source", "读取源码文件", "Read a source-tree file by relative path, with character offset and bounded output. Paths cannot leave this job's source directory.", {"job_id": JOB, "relative_path": string("Source-relative path from result.tree[].out_rel."), "offset": integer(0, 10000000), "limit": integer(120000, 2000000)}, ["job_id", "relative_path"]),
    tool("artifacts", "下载产物", "Get absolute ZIP paths, sizes and local HTTP download URLs. No large binary data in the tool response.", {"job_id": JOB}, ["job_id"]),
    tool("cancel", "取消任务", "Cancel a running job and terminate its tool processes.", {"job_id": JOB}, ["job_id"], readonly=False),
    tool("cleanup", "回收站清理", "Move a non-running job's workspace to the system Recycle Bin and remove it from this session.", {"job_id": JOB}, ["job_id"], readonly=False, destructive=True),
]
BY_NAME = {item["name"]: item for item in TOOLS}


def validate(arguments, schema):
    if not isinstance(arguments, dict):
        raise RpcError(-32602, "arguments must be an object")
    properties = schema["properties"]
    if set(arguments) - set(properties):
        raise ValueError("Unknown arguments: " + ", ".join(sorted(set(arguments) - set(properties))))
    for key in schema["required"]:
        if key not in arguments:
            raise ValueError("Missing argument: " + key)
    for key, value in arguments.items():
        definition = properties[key]
        if definition["type"] == "string":
            if not isinstance(value, str) or not definition.get("minLength", 0) <= len(value) <= definition.get("maxLength", 32768):
                raise ValueError(key + " must be a valid string")
        elif type(value) is not int or not definition["minimum"] <= value <= definition["maximum"]:
            raise ValueError(key + " is outside its integer range")
        if "enum" in definition and value not in definition["enum"]:
            raise ValueError("Unsupported " + key)


def call_tool(name, arguments):
    if name not in BY_NAME:
        raise RpcError(-32602, "Unknown tool: " + str(name))
    try:
        validate(arguments, BY_NAME[name]["inputSchema"])
        short = name.removeprefix("pykc_")
        job_id = arguments.get("job_id")
        opts = {key: value for key, value in arguments.items() if key in OPTIONS}
        if short == "version":
            data = service.version_info()
        elif short == "tools":
            data = service.tools_info(refresh=True)
        elif short == "analyze":
            data = service.analyze_file(arguments["path"])
        elif short == "start":
            job = service.start_file(arguments["path"], opts)
            data = {"job_id": job.id, "name": job.upload_name, "state": job.state}
        elif short == "rerun":
            job = service.start_job(job_id, opts)
            data = {"job_id": job.id, "state": job.state}
        elif short == "job":
            data = service.snapshot(job_id, arguments.get("event_offset", 0), arguments.get("event_limit", 100))
        elif short == "jobs":
            data = {"jobs": manager.all()}
        elif short == "preview":
            data = service.preview(job_id, arguments.get("limit", 120000))
        elif short == "read_source":
            data = service.read_source(job_id, arguments["relative_path"], arguments.get("offset", 0), arguments.get("limit", 120000))
        elif short == "artifacts":
            data = service.artifacts(job_id, request.host_url.rstrip("/"))
        elif short == "cancel":
            data = service.cancel_job(job_id)
        else:
            data = service.cleanup_job(job_id)
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data, "isError": False}
    except (service.ServiceError, ValueError, OSError) as exc:
        data = {"error": str(exc)}
        return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data, "isError": True}


def resources():
    result = []
    for job in manager.all():
        result.append({"uri": f"pykc://job/{job['id']}/snapshot", "name": job["name"] + " · 任务", "mimeType": "application/json"})
        if job["result"].get("main"):
            result.append({"uri": f"pykc://job/{job['id']}/preview", "name": job["name"] + " · 主脚本", "mimeType": "text/x-python"})
    return result


def dispatch(method, params):
    if method == "initialize":
        version = params.get("protocolVersion")
        if not isinstance(version, str):
            raise RpcError(-32602, "protocolVersion is required")
        return {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}, "resources": {"subscribe": False, "listChanged": False}},
                "serverInfo": {"name": "PyKC", "version": service.APP_VERSION},
                "instructions": "Local-only PyKC, sharing the browser GUI session. Use an absolute local file path. Start returns a job ID immediately; poll pykc_job for progress. Read preview/source and artifact paths when done. Use pykc_cancel to stop a job; cleanup moves files to Recycle Bin. Disassembly is not runnable Python source."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        if not isinstance(params.get("name"), str):
            raise RpcError(-32602, "tool name is required")
        return call_tool(params["name"], params.get("arguments", {}))
    if method == "resources/list":
        items = resources()
        cursor = params.get("cursor", "0")
        if not isinstance(cursor, str) or not cursor.isdigit() or len(cursor) > 10:
            raise RpcError(-32602, "Invalid cursor")
        offset = int(cursor)
        page = {"resources": items[offset:offset + 100]}
        if offset + 100 < len(items):
            page["nextCursor"] = str(offset + 100)
        return page
    if method == "resources/templates/list":
        return {"resourceTemplates": [
            {"uriTemplate": "pykc://job/{job_id}/snapshot", "name": "任务进度与结果", "mimeType": "application/json"},
            {"uriTemplate": "pykc://job/{job_id}/preview", "name": "主脚本源码", "mimeType": "text/x-python"}]}
    if method == "resources/read":
        uri = params.get("uri", "")
        if not isinstance(uri, str):
            raise RpcError(-32602, "uri must be a string")
        parsed = urlsplit(uri)
        parts = parsed.path.strip("/").split("/")
        if parsed.scheme != "pykc" or parsed.netloc != "job" or parsed.query or parsed.fragment or len(parts) != 2:
            raise RpcError(-32602, "Invalid PyKC resource URI")
        try:
            if parts[1] == "snapshot":
                text = json.dumps(service.snapshot(parts[0]), ensure_ascii=False)
                mime = "application/json"
            elif parts[1] == "preview":
                text = service.preview(parts[0], 2000000)["source"]
                mime = "text/x-python"
            else:
                raise RpcError(-32602, "Unknown PyKC resource")
        except service.ServiceError as exc:
            raise RpcError(-32002, str(exc)) from None
        return {"contents": [{"uri": uri, "mimeType": mime, "text": text}]}
    raise RpcError(-32601, "Method not found: " + method)


def error_response(request_id, code, message, status=200):
    return jsonify(jsonrpc="2.0", id=request_id, error={"code": code, "message": message}), status


@blueprint.route("/mcp", methods=["POST", "GET", "DELETE"])
def endpoint():
    # Mandatory Streamable HTTP Origin validation; local service never exposes a LAN listener.
    try:
        host = urlsplit("http://" + request.host).hostname
        origin = urlsplit(request.headers["Origin"]) if "Origin" in request.headers else None
        if host not in LOOPBACK or (origin and (origin.hostname not in LOOPBACK or origin.scheme not in ("http", "https") or origin.username or origin.path not in ("", "/") or origin.query or origin.fragment)):
            return error_response(None, -32000, "Local Origin required", 403)
    except ValueError:
        return error_response(None, -32000, "Invalid Origin", 403)
    if request.method != "POST":
        return "", 405, {"Allow": "POST"}
    if request.headers.get("MCP-Protocol-Version", VERSIONS[-1]) not in VERSIONS:
        return error_response(None, -32600, "Unsupported MCP-Protocol-Version", 400)
    if not request.is_json:
        return error_response(None, -32600, "Content-Type must be application/json", 415)
    if request.content_length and request.content_length > 1024 * 1024:
        return error_response(None, -32600, "MCP request too large", 413)
    message = request.get_json(silent=True)
    if message is None:
        return error_response(None, -32700, "Parse error", 400)
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error_response(None, -32600, "Invalid request", 400)
    request_id = message.get("id")
    if "id" in message and (request_id is None or type(request_id) not in (str, int)):
        return error_response(None, -32600, "Invalid request ID", 400)
    method = message.get("method")
    if method is None and "id" in message and ("result" in message or "error" in message):
        return "", 202
    if not isinstance(method, str) or not isinstance(message.get("params", {}), dict):
        return error_response(request_id, -32600, "Invalid request", 400)
    if "id" not in message:
        return "", 202
    try:
        result = dispatch(method, message.get("params", {}))
        return jsonify(jsonrpc="2.0", id=request_id, result=result)
    except RpcError as exc:
        return error_response(request_id, exc.code, str(exc))
    except Exception:
        from flask import current_app
        current_app.logger.exception("MCP request failed")
        return error_response(request_id, -32603, "Internal error")
