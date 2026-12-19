"""Short isolated regressions for release-audit findings; no models or user server."""
import importlib.util
import io
import json
import marshal
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
import server
from pykc import analyzer, config, pipeline, proc, service
from pykc.jobs import Job, manager
from pykc.decompilers.base import validate_source
from pykc.unpackers.archive import ExtractionBudget, extract_zip
from pykc.unpackers.pyinstaller import PyInstallerUnpacker
from send2trash import send2trash

CHECKS = 0


def check(value, message):
    global CHECKS
    if not value:
        raise AssertionError(message)
    CHECKS += 1


def expect(error, action, message):
    try:
        action()
    except error:
        check(True, message)
    else:
        raise AssertionError(message)


def bytecode():
    return importlib.util.MAGIC_NUMBER + b"\0" * 12 + marshal.dumps(compile("value = 7\n", "sample.py", "exec"))


def new_zip(name, entries):
    job = manager.create(name)
    with zipfile.ZipFile(job.upload_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, data in entries:
            archive.writestr(filename, data)
    job.state = "running"
    return job


class FakeDecompiler:
    def available(self):
        return True

    def run(self, job, pyc, output):
        marker = "inner" if "_internal" in Path(pyc).parts else "root"
        Path(output).write_text(f"marker = '{marker}'\n", encoding="utf-8")
        return {"ok": True, "quality": "syntax_checked"}


def check_pipeline():
    check(len(analyzer.MAGIC_TABLE) > len(analyzer._BUILTIN_MAGIC), "xdis full magic table is actually loaded")
    check(analyzer.pyc_version_from_bytes((3560).to_bytes(2, "little") + b"\r\n") == "3.13", "xdis prerelease version normalized")
    check(analyzer.pyc_version_from_bytes((3627).to_bytes(2, "little") + b"\r\n") == "3.14", "3.14 stable magic fallback")
    job = new_zip("plain.pyz", [("__main__.py", b"print('source_entry')\n"), ("helper.py", b"value = 2\n")])
    pipeline.run_job(job, {})
    check(job.state == "done", "source-only zipapp succeeds")
    check(job.result["files_done"] == 2, "all source files copied")
    check(job.result["main"]["tool"] == "source", "plain-source main provenance")
    check("source_entry" in service.preview(job.id)["source"], "source-only preview")
    for which in ("source", "unpacked"):
        with zipfile.ZipFile(job.result["downloads"][which]["path"]) as archive:
            check(archive.testzip() is None and "__main__.py" in archive.namelist(), "source-only dual ZIP")

    job = new_zip("collision.pyz", [("__main__.pyc", bytecode()), ("_internal/__main__.pyc", bytecode())])
    with patch.object(pipeline, "get_decompiler", return_value=FakeDecompiler), patch.object(pipeline, "auto_chain", return_value=["fake"]):
        pipeline.run_job(job, {})
    check(job.state == "done", "collision job succeeds")
    check(len({r["out_rel"].casefold() for r in job.result["tree"]}) == 2, "output paths distinct")
    check("root" in service.preview(job.id)["source"], "main preview retains correct original input")
    with zipfile.ZipFile(job.result["downloads"]["source"]["path"]) as archive:
        check(len(archive.namelist()) == 2, "both colliding outputs archived")

    job = new_zip("library.zip", [("user.pyc", bytecode())])
    with patch.object(pipeline, "get_decompiler", return_value=FakeDecompiler):
        pipeline.run_job(job, {"mode": "manual", "unpacker": "zipapp", "decompiler": "fake"})
    check(job.state == "done" and job.result["files_done"] == 1, "manual unpacker overrides unknown format")

    job = new_zip("mixed.pyz", [("__main__.pyc", bytecode()), ("legacy.pyc", b"U\r\r\n" + bytecode()[4:])])
    seen = []
    def chain(version):
        seen.append(version)
        return ["fake"]
    with patch.object(pipeline, "get_decompiler", return_value=FakeDecompiler), patch.object(pipeline, "auto_chain", side_effect=chain):
        pipeline.run_job(job, {})
    check(set(seen) == {"3.8", "3.11"}, "mixed bytecode gets per-version chains")

    job = new_zip("cancel.pyz", [(f"file{i}.pyc", bytecode()) for i in range(40)] + [("__main__.pyc", bytecode())])
    starts, after_cancel = [], []
    class CancelDecompiler(FakeDecompiler):
        def run(self, job, pyc, output):
            if job.cancel_requested:
                after_cancel.append(pyc)
            starts.append(pyc)
            manager.request_cancel(job)
            return super().run(job, pyc, output)
    with patch.object(pipeline, "get_decompiler", return_value=CancelDecompiler), patch.object(pipeline, "auto_chain", return_value=["fake"]):
        pipeline.run_job(job, {})
    check(job.state == "canceled", "parallel cancellation reaches terminal state")
    check(len(starts) < 41 and not after_cancel, "queued files do not start after cancellation")


def check_archives(temp):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("large.bin", b"0" * 4096)
    job = Job("archive.zip")
    with zipfile.ZipFile(raw) as archive, patch.object(config, "ZIP_EXPANDED_LIMIT", 1024):
        expect(ValueError, lambda: extract_zip(job, archive, str(temp / "budget")), "expanded budget rejected before writing")
    check(not (temp / "budget" / "large.bin").exists(), "oversize member not written")
    with zipfile.ZipFile(raw) as archive, patch.object(config, "ZIP_MEMBER_LIMIT", 0):
        expect(ValueError, lambda: extract_zip(job, archive, str(temp / "members")), "member count limited")
    budget = ExtractionBudget()
    budget.bytes = config.ZIP_EXPANDED_LIMIT - 1024
    with zipfile.ZipFile(raw) as archive:
        expect(ValueError, lambda: extract_zip(job, archive, str(temp / "nested"), budget), "nested ZIP shares budget")
    job.cancel_requested = True
    with zipfile.ZipFile(raw) as archive:
        expect(proc.JobCanceled, lambda: extract_zip(job, archive, str(temp / "canceled")), "extraction cancellation checked")
    raw2 = io.BytesIO()
    with zipfile.ZipFile(raw2, "w") as archive:
        archive.writestr("../escape.py", b"x")
    job.cancel_requested = False
    with zipfile.ZipFile(raw2) as archive:
        expect(ValueError, lambda: extract_zip(job, archive, str(temp / "unsafe")), "unsafe ZIP names rejected")


def check_uploads():
    client = server.app.test_client()
    for name in ("bad?.exe", "file.txt:stream", "NUL.exe", "CON", "trail. "):
        response = client.post("/api/job", data={"file": (io.BytesIO(b"abc"), name)}, content_type="multipart/form-data")
        check(response.status_code == 200, "Windows filename normalized: " + name)
        job = manager.get(response.json["job_id"])
        check(Path(job.upload_path).read_bytes() == b"abc" and ":" not in Path(job.upload_path).name, "regular file, not ADS")
    before = len(manager.all())
    with patch("werkzeug.datastructures.FileStorage.save", side_effect=OSError("injected write failure")):
        response = client.post("/api/job", data={"file": (io.BytesIO(b"abc"), "failed.exe")}, content_type="multipart/form-data")
    check(response.status_code == 400, "failed upload returns structured error")
    check(len(manager.all()) == before, "failed upload is never published")
    job = manager.create("generation.exe")
    for generation in (1, 2):
        manager.start(job, lambda item, opts: item.finish("done"), {})
        job.thread.join(timeout=5)
        check(job.snapshot()["generation"] == generation, "rerun generation increments")


def check_processes():
    job = Job("process.exe")
    job.cancel_requested = True
    with patch.object(proc.subprocess, "Popen") as popen:
        expect(proc.JobCanceled, lambda: proc.run_tool(job, [sys.executable, "-c", "pass"]), "pre-canceled process not started")
        check(not popen.called, "Popen was not invoked")
    job.cancel_requested = False
    with patch.object(config, "TOOL_OUTPUT_LIMIT", 1024):
        expect(proc.ToolOutputLimitExceeded, lambda: proc.run_tool(job, [sys.executable, "-c", "import sys;sys.stdout.write('x'*8192)"]), "stdout cap enforced")
        expect(proc.ToolOutputLimitExceeded, lambda: proc.run_tool(job, [sys.executable, "-c", "import sys;sys.stderr.write('x'*8192)"]), "stderr cap enforced")
    result = proc.run_tool(job, [sys.executable, "-c", "import time;time.sleep(5)"], timeout=.1)
    check(result[3], "process timeout terminates")
    started = time.monotonic()
    result = proc.run_tool(job, [sys.executable, "-c", "import subprocess,sys;subprocess.Popen([sys.executable,'-c','import time;time.sleep(3)'])"], timeout=.1)
    check(result[3] and time.monotonic() - started < 2.5, "inherited output pipe cannot bypass timeout")
    check(not job.current_procs, "registered processes released")
    jobs = [Job("parallel.exe") for _ in range(6)]
    peak = 0
    with patch.object(proc, "_TOOL_SLOTS", threading.BoundedSemaphore(2)), ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(proc.run_tool, j, [sys.executable, "-c", "import time;time.sleep(.2)"]) for j in jobs]
        while not all(f.done() for f in futures):
            active = 0
            for item in jobs:
                with item.process_lock:
                    active += len(item.current_procs)
            peak = max(peak, active)
            time.sleep(.01)
        check(all(f.result()[0] == 0 for f in futures), "all throttled jobs complete")
    check(peak == 2, "global process concurrency respects budget")


def check_source_validation(temp):
    pyc = temp / "check.pyc"
    pyc.write_bytes(bytecode())
    source = temp / "check.py"
    for text, note in (("", "empty_output"), ("# header only\n", "empty_output"), ("def broken(:\n", "invalid_source")):
        source.write_text(text, encoding="utf-8")
        check(validate_source(str(pyc), str(source))["note"] == note, "invalid source rejected")
    source.write_text("value = 7\n", encoding="utf-8")
    check(validate_source(str(pyc), str(source))["quality"] == "syntax_checked", "syntax is not mislabeled semantic equivalence")


def check_partial_unpack(temp):
    root = temp / "ng"
    root.mkdir()
    (root / "module.pyc.encrypted").write_bytes(b"original")
    job = manager.create("ng.exe")
    Path(job.upload_path).write_bytes(b"MZ")
    with patch("pykc.unpackers.pyinstaller.proc.run_tool", return_value=(0, "Failed to decrypt", "", False)), patch("pykc.unpackers.pyinstaller.find_extract_dir", return_value=str(root)):
        result = PyInstallerUnpacker().unpack(job, job.upload_path, job.workdir)
    check(result["encrypted_files"] == 1 and "partial_unpack" in result["notes"], "partial extraction is disclosed")
    with patch("pykc.unpackers.pyinstaller.proc.run_tool", return_value=(1, "", "Incomplete extraction; valid files retained", False)), patch("pykc.unpackers.pyinstaller.find_extract_dir", return_value=str(root)):
        result = PyInstallerUnpacker().unpack(job, job.upload_path, job.workdir)
    check(result["partial"] and "partial_unpack" in result["notes"], "nonzero partial extraction remains usable but explicitly incomplete")


def main():
    (ROOT / "临时").mkdir(exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="pykc-release-", dir=ROOT / "临时"))
    try:
        with patch.object(config, "WORKSPACE_ROOT", str(temp / "jobs")):
            check_pipeline()
            check_archives(temp)
            check_uploads()
            check_processes()
            check_source_validation(temp)
            check_partial_unpack(temp)
        print(f"RELEASE ALL PASS ({CHECKS} checks; isolated, no models/user service)")
    finally:
        send2trash(str(temp))


if __name__ == "__main__":
    main()
