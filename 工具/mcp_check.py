"""MCP regression with the official SDK (optional dev dependency: mcp>=2).

Uses its own HTTP server/session and generated pyc fixture; no model inference.
Checks Streamable HTTP + stdio, shared GUI state, progress, reads, ZIPs and cleanup.
"""
import asyncio
import io
import json
import logging
import os
from pathlib import Path
import py_compile
import sys
import tempfile
import threading
import time
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
import httpx2
from werkzeug.serving import make_server
from send2trash import send2trash

import server

CHECKS = 0


def check(value, message):
    global CHECKS
    if not value:
        raise AssertionError(message)
    CHECKS += 1


def dump(value):
    return value.model_dump(by_alias=True, exclude_none=True)


async def call(session, name, arguments=None, error=False):
    result = dump(await session.call_tool("pykc_" + name, arguments or {}))
    check(bool(result.get("isError")) == error, f"{name}: unexpected tool error {result}")
    return result.get("structuredContent") or json.loads(result["content"][0]["text"])


async def wait_job(session, jid):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = await call(session, "job", {"job_id": jid})
        if result["state"] in ("done", "error", "canceled"):
            return result
        await asyncio.sleep(.1)
    raise AssertionError("job timeout")


async def run(base, pyc):
    endpoint = base + "/mcp"
    async with httpx2.AsyncClient(trust_env=False) as http:
        bad = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Origin": "https://example.invalid"})
        check(bad.status_code == 403, "reject remote Origin")
        bad = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Host": "example.invalid"})
        check(bad.status_code == 403, "reject rebinding Host")
        check((await http.get(endpoint)).status_code == 405, "GET 405 for JSON-only streamable transport")
        malformed = await http.post(endpoint, content=b"{", headers={"Content-Type": "application/json"})
        check(malformed.json()["error"]["code"] == -32700, "parse error is JSON-RPC")
        notification = await http.post(endpoint, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        check(notification.status_code == 202 and not notification.content, "notification receives empty 202")
        bad_version = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"MCP-Protocol-Version": "invalid"})
        check(bad_version.status_code == 400, "unsupported protocol header rejected")
        unknown = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 7, "method": "unknown"})
        check(unknown.json()["error"]["code"] == -32601, "unknown method protocol error")

        async with streamable_http_client(endpoint, http_client=http) as streams:
            async with ClientSession(*streams[:2]) as session:
                initialized = dump(await session.initialize())
                check(initialized["serverInfo"]["name"] == "PyKC", "SDK initialize")
                listed = dump(await session.list_tools())["tools"]
                check(len(listed) == 12, "SDK discovers 12 tools")
                check((await call(session, "version"))["mcp"]["path"] == "/mcp", "endpoint discovery")
                check((await call(session, "tools"))["tools"]["pydisasm"], "tool availability")
                check((await call(session, "analyze", {"path": str(pyc)}))["packager"] == "pyc", "analyze absolute local path")
                await call(session, "analyze", {"path": "relative.pyc"}, error=True)
                await call(session, "preview", {"job_id": "missing"}, error=True)
                await call(session, "job", {"job_id": "missing", "event_limit": True}, error=True)

                started = await call(session, "start", {"path": str(pyc), "mode": "manual", "decompiler": "disasm"})
                jid = started["job_id"]
                jobs = (await http.get(base + "/api/jobs")).json()["jobs"]
                check(any(j["id"] == jid and j["origin"] == "mcp" for j in jobs), "GUI and MCP share the same job")
                result = await wait_job(session, jid)
                check(result["state"] == "done", "real bytecode pipeline completes")
                check(result["progress"]["percent"] == 100, "real progress")
                paged = await call(session, "job", {"job_id": jid, "event_limit": 1})
                check(len(paged["events"]) == 1 and paged["next_event_offset"] == 1, "event pagination")
                preview = await call(session, "preview", {"job_id": jid, "limit": 20})
                check(len(preview["source"]) <= 20 and preview["truncated"], "bounded preview")
                source_name = result["result"]["main"]["source_rel"]
                read = await call(session, "read_source", {"job_id": jid, "relative_path": source_name})
                check("mcp_marker" in read["source"], "source-tree read")
                await call(session, "read_source", {"job_id": jid, "relative_path": "../../上传/anything"}, error=True)
                artifacts = (await call(session, "artifacts", {"job_id": jid}))["artifacts"]
                check({a["kind"] for a in artifacts} == {"source", "unpacked"}, "dual artifacts")
                for artifact in artifacts:
                    data = (await http.get(artifact["url"])).content
                    with zipfile.ZipFile(io.BytesIO(data)) as archive:
                        check(bool(archive.namelist()) and archive.testzip() is None, "HTTP ZIP integrity")
                resources = dump(await session.list_resources())["resources"]
                uri = next(r["uri"] for r in resources if r["uri"].endswith("/preview"))
                read = dump(await session.read_resource(uri))
                check("mcp_marker" in read["contents"][0]["text"], "SDK resource read")
                check(len(dump(await session.list_resource_templates())["resourceTemplates"]) == 2, "SDK resource templates")

                async with stdio_client(StdioServerParameters(command=sys.executable, args=[str(ROOT / "backend" / "mcp_stdio.py"), "--url", endpoint])) as stdio:
                    async with ClientSession(*stdio[:2]) as second:
                        check(dump(await second.initialize())["serverInfo"]["name"] == "PyKC", "SDK stdio initialize; stdout is clean")
                        check(len(dump(await second.list_tools())["tools"]) == 12, "SDK stdio tool discovery")
                        check(any(j["id"] == jid for j in (await call(second, "jobs"))["jobs"]), "stdio shares HTTP/GUI job")

                await call(session, "rerun", {"job_id": jid, "mode": "manual", "decompiler": "disasm"})
                finished = await wait_job(session, jid)
                check(sum(ev["type"] == "finish" for ev in finished["events"]) == 1, "rerun has fresh event history")
                await call(session, "rerun", {"job_id": jid, "mode": "manual", "decompiler": "disasm"})
                await call(session, "cancel", {"job_id": jid})
                check((await wait_job(session, jid))["state"] in ("done", "canceled"), "cancellation reaches terminal state")
                # The finish event precedes worker teardown by a few microseconds.
                await asyncio.sleep(.1)
                check((await call(session, "cleanup", {"job_id": jid}))["ok"], "cleanup sends to Recycle Bin")
                check((await http.get(base + "/api/job/" + jid)).status_code == 404, "cleanup visible in GUI API")
                check(not (await call(session, "jobs"))["jobs"], "test session clean")
    print(f"MCP ALL PASS ({CHECKS} checks; official SDK HTTP + stdio)")


def main():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = make_server("127.0.0.1", 0, server.app, threaded=True)
    thread = threading.Thread(target=app.serve_forever, daemon=True)
    thread.start()
    temp = Path(tempfile.mkdtemp(prefix="pykc-mcp-"))
    try:
        source = temp / "样本.py"
        source.write_text("def mcp_marker(x):\n    return x + 7\n", encoding="utf-8")
        pyc = temp / "样本.pyc"
        py_compile.compile(str(source), cfile=str(pyc), doraise=True)
        asyncio.run(run(f"http://127.0.0.1:{app.server_port}", pyc))
    finally:
        app.shutdown()
        app.server_close()
        send2trash(str(temp))


if __name__ == "__main__":
    main()
