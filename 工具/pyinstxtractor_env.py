"""Install/verify the patched extractor in a dependency-isolated offline environment."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / "third_party" / "pyinstxtractor-venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
WHEELS = ROOT / "third_party" / "wheels" / "pyinstxtractor"
RECORD = ROOT / "third_party" / "provenance" / "pyinstxtractor-ng.json"


def mark_ready(expected):
    (ENV / "PYKC_READY.json").write_text(json.dumps({"source_sha256": expected}), encoding="utf-8")


def ensure():
    if not RECORD.is_file():
        raise RuntimeError("Patched extractor provenance missing; run 工具/装配.py --pyinstxtractor")
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    expected = record["source_files"]["pyinstxtractor_ng.py"]
    if PYTHON.is_file():
        probe = subprocess.run([str(PYTHON), "-c",
            "import hashlib,importlib.util;from pathlib import Path;print(hashlib.sha256(Path(importlib.util.find_spec('pyinstxtractor_ng').origin).read_bytes()).hexdigest())"],
            capture_output=True, text=True, timeout=15)
        if probe.returncode == 0 and probe.stdout.strip() == expected:
            mark_ready(expected)
            return str(PYTHON)
    for name, checksum in record["artifacts"].items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise RuntimeError("Extractor wheel checksum mismatch: " + name)
    if not WHEELS.is_dir() or not list(WHEELS.glob("pyinstxtractor_ng-*.whl")):
        raise RuntimeError("Patched extractor offline wheels missing")
    if not PYTHON.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(ENV)], check=True)
    subprocess.run([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "--no-index",
                    "--find-links", str(WHEELS), "--force-reinstall", "pyinstxtractor-ng==2026.7.3",
                    "xdis==6.3.0", "pycryptodome==3.17"], check=True)
    probe = subprocess.check_output([str(PYTHON), "-c",
        "import hashlib,importlib.util;from pathlib import Path;print(hashlib.sha256(Path(importlib.util.find_spec('pyinstxtractor_ng').origin).read_bytes()).hexdigest())"], text=True).strip()
    if probe != expected:
        raise RuntimeError("Installed extractor does not match the verified patched source")
    mark_ready(expected)
    return str(PYTHON)


if __name__ == "__main__":
    print("PATCHED EXTRACTOR READY:", ensure())
