"""Verify real pylingual quality metadata on provided bytecode, offline."""
import argparse
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from pykc import analyzer, config
from pykc.decompilers.pylingual import PylingualDecompiler
from pykc.jobs import Job
from send2trash import send2trash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pyc", action="append", required=True)
    args = parser.parse_args()
    (ROOT / "临时").mkdir(exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="pykc-quality-", dir=ROOT / "临时"))
    try:
        with patch.object(config, "WORKSPACE_ROOT", str(temp)):
            for filename in args.pyc:
                source = Path(filename).resolve()
                job = Job(source.name)
                destination = Path(job.workdir) / "verified.py"
                destination.parent.mkdir(parents=True)
                result = PylingualDecompiler().run(job, str(source), str(destination))
                assert result.get("ok"), result
                assert result.get("quality") == "equivalent", result
                assert result.get("checked", 0) > 0 and result["checked"] == result["passed"], result
                print(f"REAL QUALITY PASS Python {analyzer.pyc_version_from_file(str(source))}: {result['passed']}/{result['checked']} code objects")
    finally:
        send2trash(str(temp))


if __name__ == "__main__":
    main()
