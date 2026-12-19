"""MCP stdio bridge to the running PyKC GUI service (stdout = JSON-RPC only)."""
import argparse
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from pykc.version import APP_NAME_EN


def local_endpoint(value):
    parsed = urlsplit(value)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.query or parsed.fragment:
        raise argparse.ArgumentTypeError("Use a local http://127.0.0.1:<port>/mcp endpoint")
    return value.rstrip("/")


def discover(opener):
    for port in range(8765, 8785):
        base = f"http://127.0.0.1:{port}"
        try:
            with opener.open(base + "/api/version", timeout=1) as response:
                info = json.load(response)
            if info.get("name_en") == APP_NAME_EN and info.get("mcp", {}).get("path") == "/mcp":
                return base + "/mcp"
        except (OSError, ValueError):
            continue
    raise RuntimeError("Start PyKC with 点我启动.py first, or specify --url http://127.0.0.1:<port>/mcp")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", type=local_endpoint, help="default: discover the running PyKC server on 8765-8784")
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stderr.reconfigure(encoding="utf-8")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    endpoint = args.url
    version = "2025-11-25"
    for line in sys.stdin:
        if not line.strip():
            continue
        request_id = None
        notification = False
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("JSON-RPC message must be an object")
            request_id = message.get("id")
            notification = "id" not in message
            if endpoint is None:
                endpoint = discover(opener)
            request = urllib.request.Request(endpoint, data=json.dumps(message).encode("utf-8"), headers={
                "Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": version,
            })
            try:
                response = opener.open(request, timeout=60)
            except urllib.error.HTTPError as exc:
                response = exc
            with response:
                text = response.read().decode("utf-8")
            if not text:
                continue
            result = json.loads(text)
            if message.get("method") == "initialize":
                version = result.get("result", {}).get("protocolVersion", version)
        except Exception as exc:
            if notification:
                print(str(exc), file=sys.stderr, flush=True)
                continue
            result = {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32000, "message": str(exc)}}
        if not notification:
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
