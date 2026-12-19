#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E2E 判据脚本：测试样本 → 调 API 拆解 → 断言全链。

用法：.venv/Scripts/python.exe 工具/e2e_check.py [--exe 路径（可重复）]
不传 --exe 时自动使用已有的全部样本（3.11 与 3.8 各一，若存在）。
判据（每个样本全过 = PASS）：
  1. 识别为 pyinstaller 且版本正确（文件名带 38 → 3.8，否则 3.11）
  2. 主 pyc 还原成功且源码含锚点 kuaichai_marker_feature
  3. 预览接口返回主脚本源码
  4. 两个下载 zip 存在、可解压、非空
"""
import argparse
import ast
import io
import json
import os
import sys
import time
import urllib.request
import uuid
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "http://127.0.0.1:8765"
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
ANCHOR = "kuaichai_marker_feature"
DEFAULT_SAMPLES = [
    os.path.join(ROOT, "临时", "样本", "dist", "sample_app.exe"),
    os.path.join(ROOT, "临时", "样本", "dist38", "sample_app38.exe"),
]


def post_json(url, obj, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(obj).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(OPEN(req, timeout=timeout))


def upload(exe_path):
    boundary = "----pykc" + uuid.uuid4().hex
    with open(exe_path, "rb") as f:
        data = f.read()
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{os.path.basename(exe_path)}"\r\n'
            f'Content-Type: application/octet-stream\r\n\r\n').encode()
    body = head + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/job", data=body,
                                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
    return json.load(OPEN(req, timeout=300))


def wait_job(jid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        snap = json.load(OPEN(f"{BASE}/api/job/{jid}", timeout=30))
        if snap["state"] in ("done", "error", "canceled"):
            return snap
        time.sleep(2)
    raise TimeoutError("job timeout")


def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=BASE, help="本机服务 URL（端口占用自动 +1 时可指定）")
    parser.add_argument("--exe", action="append", default=None,
                        help="测试样本路径，可重复；缺省用已有全部样本")
    args = parser.parse_args()
    BASE = args.base.rstrip("/")

    exes = args.exe or [p for p in DEFAULT_SAMPLES if os.path.isfile(p)]
    if not exes:
        print("没有可用样本（先按 README/PROGRESS 造样本）")
        sys.exit(2)

    all_results = []
    for exe in exes:
        print(f"\n===== 样本 {os.path.basename(exe)} =====")
        all_results.extend(run_sample(exe))

    fails = [n for n, ok, _ in all_results if not ok]
    total = len(all_results)
    print(f"\n{'=' * 40}\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}"
          f"（{total - len(fails)}/{total}）")
    sys.exit(1 if fails else 0)


def run_sample(exe_path: str) -> list:
    expected_ver = "3.8" if "38" in os.path.basename(exe_path) else "3.11"
    results = []

    def check(name, ok, detail=""):
        results.append((f"{os.path.basename(exe_path)}:{name}", ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")

    job = upload(exe_path)
    jid = job["job_id"]
    print(f"job {jid}  {job['name']}  {job['size']} bytes")
    post_json(f"{BASE}/api/job/{jid}/start", {"mode": "auto"})
    snap = wait_job(jid)
    r = snap.get("result", {})

    check("任务状态 done", snap["state"] == "done", snap.get("error") or "")
    ident = r.get("identification", {})
    check("识别 PyInstaller", ident.get("packager") == "pyinstaller", str(ident))
    check(f"识别 Python {expected_ver}", (r.get("python_version") or "").startswith(expected_ver),
          str(r.get("python_version")))

    main_info = r.get("main") or {}
    src_ok = False
    anchor_ok = False
    if main_info.get("source_path") and os.path.isfile(main_info["source_path"]):
        with open(main_info["source_path"], encoding="utf-8", errors="replace") as f:
            src = f.read()
        src_ok = len(src) > 50
        try:
            ast.parse(src, feature_version=tuple(map(int, expected_ver.split("."))))
        except SyntaxError:
            src_ok = False
        anchor_ok = ANCHOR in src
    check("主 pyc 还原出源码", src_ok, main_info.get("pyc", ""))
    check(f"源码含锚点 {ANCHOR}", anchor_ok)

    try:
        pv = json.load(OPEN(f"{BASE}/api/job/{jid}/preview", timeout=30))
        check("预览接口返回源码", ANCHOR in (pv.get("source") or ""), pv.get("tool", ""))
    except Exception as exc:
        check("预览接口返回源码", False, str(exc))

    for which in ("source", "unpacked"):
        try:
            dl = r["downloads"][which]
            with open(dl["path"], "rb") as f:
                zf = zipfile.ZipFile(io.BytesIO(f.read()))
            names = [n for n in zf.namelist() if not n.endswith("/")]
            check(f"下载 {which} zip 非空", len(names) > 0, f"{len(names)} entries")
        except Exception as exc:
            check(f"下载 {which} zip 非空", False, str(exc))
    return results


if __name__ == "__main__":
    main()
