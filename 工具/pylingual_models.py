"""Prefetch PyLingual's 3.8/3.11 models into the project-local cache."""
import argparse
import json
import os
from importlib.resources import files
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "third_party" / "pylingual-models"
os.environ["HF_HOME"] = str(CACHE)
os.environ.pop("HF_HUB_OFFLINE", None)

from huggingface_hub import snapshot_download
import yaml

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--versions", default="3.8,3.11", help="comma-separated Python versions")
    versions = parser.parse_args().versions.split(",")
    manifest = yaml.safe_load(files("pylingual").joinpath("decompiler_config.yaml").read_text(encoding="utf-8"))
    for version in versions:
        if "v" + version not in manifest:
            raise SystemExit(f"Unsupported model version: {version}")
    CACHE.mkdir(parents=True, exist_ok=True)
    ready = CACHE / "ready.json"
    installed = set(json.loads(ready.read_text(encoding="utf-8"))["versions"]) if ready.is_file() else set()
    for version in versions:
        section = manifest["v" + version]
        repos = {component[key] for component in section.values() for key in ("REPO", "TOKENIZER")}
        for repo in sorted(repos):
            print(f"Downloading Python {version}: {repo}", flush=True)
            snapshot_download(repo, allow_patterns=["*.json", "*.safetensors", "pytorch_model.bin", "*.txt", "*.model"])
        installed.add(version)
        ready.write_text(json.dumps({"versions": sorted(installed)}), encoding="utf-8")
    print("Models ready: " + ", ".join(sorted(installed)), flush=True)
