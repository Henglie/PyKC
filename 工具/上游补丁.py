"""Pinned upstream patches, corresponding-source archives and artifact provenance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PATCHES = ROOT / "工具" / "补丁"


def digest(path):
    result = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def manifest(engine):
    data = json.loads((PATCHES / "manifest.json").read_text(encoding="utf-8"))[engine]
    for patch in data["patches"]:
        if digest(PATCHES / patch["file"]) != patch["sha256"]:
            raise RuntimeError("Patch checksum mismatch: " + patch["file"])
    return data


def git(source, *args, check=True):
    return subprocess.run(["git", "-C", str(source), *args], check=check,
                          capture_output=True, text=True, encoding="utf-8")


def apply_patches(engine, source):
    source = Path(source)
    data = manifest(engine)
    if git(source, "rev-parse", "HEAD").stdout.strip() != data["base"]:
        raise RuntimeError(f"{engine}: expected pinned source {data['base']}; preserve this checkout and use a separate pinned clone")
    patch_files = [str(PATCHES / entry["file"]) for entry in data["patches"]]
    # Reverse-check all patches together; dependency-free patches also apply in order.
    if git(source, "apply", "--reverse", "--check", *patch_files, check=False).returncode == 0:
        verify_source(source, data)
        return data
    for patch_file in patch_files:
        if git(source, "apply", "--reverse", "--check", patch_file, check=False).returncode == 0:
            continue
        git(source, "apply", "--check", patch_file)
        git(source, "apply", patch_file)
    git(source, "apply", "--reverse", "--check", *patch_files)
    verify_source(source, data)
    return data


def verify_source(source, data):
    names = set()
    for entry in data["patches"]:
        for line in (PATCHES / entry["file"]).read_text(encoding="utf-8").splitlines():
            if line.startswith("+++ b/"):
                names.add(line[6:])
    changed = set(git(source, "diff", "--name-only", data["base"]).stdout.splitlines())
    if changed - names:
        raise RuntimeError("Unrelated source edits; preserve checkout: " + ", ".join(sorted(changed - names)))
    parent = ROOT / "临时"
    parent.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="source-index-", dir=parent))
    env = {**os.environ, "GIT_INDEX_FILE": str(folder / "index")}
    try:
        cmd = ["git", "-C", str(source)]
        subprocess.run([*cmd, "read-tree", data["base"]], env=env, check=True, capture_output=True)
        subprocess.run([*cmd, "apply", "--cached", *[str(PATCHES / p["file"]) for p in data["patches"]]], env=env, check=True, capture_output=True)
        for name in sorted(names):
            expected = subprocess.check_output([*cmd, "rev-parse", ":" + name], env=env, text=True).strip()
            actual = git(source, "hash-object", "--path=" + name, name).stdout.strip()
            if actual != expected:
                raise RuntimeError("Patched source does not match pinned tree: " + name)
    finally:
        from send2trash import send2trash
        send2trash(str(folder))


def source_files(source, data):
    names = set(git(source, "ls-files", "-z").stdout.split("\0")) - {""}
    for entry in data["patches"]:
        for line in (PATCHES / entry["file"]).read_text(encoding="utf-8").splitlines():
            if line.startswith("+++ b/"):
                names.add(line[6:])
    return sorted(name for name in names if (Path(source) / name).is_file())


def export_source(engine, source):
    source = Path(source)
    data = apply_patches(engine, source)
    folder = ROOT / "third_party" / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / (engine + "-source.zip")
    if output.exists():
        from send2trash import send2trash
        send2trash(str(output))
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in source_files(source, data):
            archive.write(source / name, engine + "/" + name)
        archive.writestr(engine + "/PYKC_PROVENANCE.json", json.dumps(data, indent=2))
    return output


def record_install(engine, source, artifacts=()):
    data = manifest(engine)
    record = {**data, "source_files": {name: digest(Path(source) / name) for name in source_files(source, data)},
              "artifacts": {str(Path(path).relative_to(ROOT)).replace("\\", "/"): digest(path) for path in artifacts}}
    folder = ROOT / "third_party" / "provenance"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (engine + ".json")).write_text(json.dumps(record, indent=2), encoding="utf-8")


def deploy_pycdc():
    source = ROOT / "third_party/src/pycdc"
    apply_patches("pycdc", source)
    built = source / "build-mt4/Release"
    expected = {"pycdc.exe": "e5d12c4d0789a11944430e9697266cc684b101f6a574e1249053f29e67b0dd94",
                "pycdas.exe": "f5bee32d4b4113c5f0965a2ef447ddc7055eea6b30b382f33c59a8ddf1cfef80"}
    for name, checksum in expected.items():
        if digest(built / name) != checksum:
            raise RuntimeError("Unverified candidate binary: " + name)
    destination = ROOT / "third_party/bin"
    destination.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in expected:
        target = destination / name
        if target.exists():
            from send2trash import send2trash
            send2trash(str(target))
        shutil.copy2(built / name, target)
        copied.append(target)
    export_source("pycdc", source)
    record_install("pycdc", source, copied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["pycdc", "pylingual", "pyinstxtractor-ng"])
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--deploy-candidate", action="store_true")
    args = parser.parse_args()
    source = ROOT / "third_party/src" / args.engine
    apply_patches(args.engine, source)
    if args.deploy_candidate:
        if args.engine != "pycdc":
            parser.error("--deploy-candidate is only for the verified Windows pycdc build")
        deploy_pycdc()
    if args.export:
        print(export_source(args.engine, source))
    if args.record:
        record_install(args.engine, source)
    print("PINNED PATCHES PASS:", args.engine)


if __name__ == "__main__":
    main()
