"""MT6 regression: upstream fixtures, minimal archives, and existing PE samples.

Run with the main venv (no installation):
  .venv/Scripts/python.exe -B 工具/pyinstxtractor_upstream_check.py --compare
--compare tests fixed upstream HEAD and the installed 2025.1.6 before the fix.
Temporary extraction files are sent to the Recycle Bin, never hard-deleted.
"""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import marshal
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from Crypto.Cipher import AES
from Crypto.Util import Counter
from send2trash import send2trash
from xdis.load import load_module

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "third_party" / "src" / "pyinstxtractor-ng"
BASE = "60fcd65d3e3dc4f29d93527a9fb509ca751abb83"
DEFAULT_SAMPLES = [
    ROOT / "临时" / "样本" / "dist" / "sample_app.exe",
    ROOT / "临时" / "样本" / "dist38" / "sample_app38.exe",
]


def run(args, cwd):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)


def fixtures(source, tests, expected_failure=False):
    code = (
        "import importlib.util,sys,unittest; "
        "spec=importlib.util.spec_from_file_location('pyinstxtractor_ng',sys.argv[1]); "
        "module=importlib.util.module_from_spec(spec); "
        "sys.modules['pyinstxtractor_ng']=module; spec.loader.exec_module(module); "
        "suite=unittest.defaultTestLoader.discover(sys.argv[2]); "
        "result=unittest.TextTestRunner(verbosity=2).run(suite); "
        "sys.exit(not result.wasSuccessful())"
    )
    result = run([sys.executable, "-B", "-c", code, str(source), str(tests)], ROOT)
    if result.returncode and not expected_failure:
        print(result.stderr.strip())
    else:
        for line in result.stderr.splitlines():
            if line.startswith(("test_", "Ran ", "FAILED", "OK")):
                print(line)
    return result.returncode


def pyz(entries):
    data = bytearray(b"PYZ\0" + importlib.util.MAGIC_NUMBER + b"\0" * 4)
    toc = []
    for name, typecode, payload in entries:
        toc.append((name, (typecode, len(data), len(payload))))
        data.extend(payload)
    data[8:12] = struct.pack("!i", len(data))
    data.extend(marshal.dumps(toc))
    return bytes(data)


def carchive(entries):
    data, toc = bytearray(), bytearray()
    for name, typecode, payload, compressed in entries:
        encoded = name.encode("utf-8") + b"\0"
        toc.extend(struct.pack("!iIIIBc", 18 + len(encoded), len(data),
                               len(payload), len(payload), compressed, typecode))
        toc.extend(encoded)
        data.extend(payload)
    cookie = struct.pack("!8sIIii64s", b"MEI\014\013\012\013\016",
                         len(data) + len(toc) + 88, len(data), len(toc),
                         sys.version_info.major * 100 + sys.version_info.minor,
                         b"python311.dll")
    return b"MZ" + b"\0" * 62 + data + toc + cookie


def cli(source, input_path, destination, flags=()):
    destination.mkdir()
    return run([sys.executable, "-B", str(source), *flags, str(input_path)], destination)


def minimal_archives(source, workspace):
    code = marshal.dumps(compile("value = 42", "fixture.py", "exec"))
    good = ("main", b"s", code, 0)
    compressed = zlib.compress(code)
    corrupt = compressed[:-1] + bytes([compressed[-1] ^ 1])
    cases = [
        ("namespace", [good, ("PYZ.pyz", b"z", pyz([
            ("namespace", 3, b""), ("package", 1, compressed),
            ("module", 0, compressed), ("empty", 0, b""),
        ]), 0)], 0, None),
        ("corrupt", [good, ("PYZ.pyz", b"z", pyz([("bad", 0, corrupt)]), 0)], 1, corrupt),
        ("carchive", [good, ("bad", b"b", b"bad", 1)], 1, None),
        ("toc", [good, ("PYZ.pyz", b"z", b"PYZ\0" + importlib.util.MAGIC_NUMBER
                           + struct.pack("!i", 12) + b"!", 0)], 1, None),
    ]
    key, iv = b"0123456789abcdef", bytes(range(16))
    key_code = marshal.dumps(compile("key = '0123456789abcdef'", "key.py", "exec"))
    for mode in ("ctr", "cfb"):
        if mode == "ctr":
            cipher = AES.new(key, AES.MODE_CTR, counter=Counter.new(
                128, initial_value=int.from_bytes(iv, "big")))
        else:
            cipher = AES.new(key, AES.MODE_CFB, iv)
        ciphertext = iv + cipher.encrypt(compressed)
        encrypted = ("PYZ.pyz", b"z", pyz([("encrypted", 0, ciphertext)]), 0)
        cases.append((mode, [good, ("pyimod00_crypto_key", b"m", key_code, 0), encrypted], 0, None))
        if mode == "ctr":
            cases.append(("unknown_key", [good, encrypted], 1, ciphertext))

    results = []
    for name, entries, expected_status, raw in cases:
        archive = workspace / (name + ".exe")
        archive.write_bytes(carchive(entries))
        destination = workspace / (name + "_out")
        result = cli(source, archive, destination)
        assert result.returncode == expected_status, (name, result.stdout, result.stderr)
        extracted = destination / (archive.name + "_extracted")
        assert (extracted / "main.pyc").read_bytes()[16:] == code
        assert ("Successfully extracted pyinstaller archive" in result.stdout) == (expected_status == 0)
        if expected_status:
            assert "Incomplete extraction" in result.stderr
        if raw is not None:
            retained = list(extracted.rglob("*.encrypted"))
            assert len(retained) == 1 and retained[0].read_bytes() == raw
        if name == "namespace":
            pyz_root = extracted / "PYZ.pyz_extracted"
            assert (pyz_root / "namespace").is_dir()
            assert not (pyz_root / "namespace.pyc").exists()
            assert (pyz_root / "package" / "__init__.pyc").read_bytes()[16:] == code
            assert not list(extracted.rglob("*.encrypted"))
            info = cli(source, archive, workspace / "info_out", ("--info",))
            assert info.returncode == 0 and "Archive Info" in info.stdout
            assert not list((workspace / "info_out").iterdir())
            flat = cli(source, archive, workspace / "flat_out", ("-d",))
            flat_root = workspace / "flat_out" / (archive.name + "_extracted")
            assert flat.returncode == 0 and (flat_root / "namespace").is_dir()
            assert not (flat_root / "namespace.pyc").exists()
        if name in ("ctr", "cfb"):
            assert (extracted / "PYZ.pyz_extracted" / "encrypted.pyc").read_bytes()[16:] == code
        results.append({"fixture": name, "returncode": result.returncode})
    missing = run([sys.executable, "-B", str(source), str(workspace / "missing.exe")], workspace)
    assert missing.returncode == 1
    return results


def real_sample(source, sample, destination):
    result = cli(source, sample, destination)
    assert result.returncode == 0, (sample.name, result.stderr)
    extracted = destination / (sample.name + "_extracted")
    encrypted = list(extracted.rglob("*.encrypted"))
    assert not encrypted, encrypted
    main = extracted / "sample_app.pyc"
    loaded = load_module(str(main))
    assert loaded[3].co_name == "<module>"
    assert "kuaichai_marker_feature" in loaded[3].co_names
    return {"sample": sample.name, "returncode": result.returncode,
            "python": list(loaded[0]), "pycs": len(list(extracted.rglob("*.pyc"))),
            "encrypted": len(encrypted), "main_sha256": hashlib.sha256(main.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--source", type=Path, default=SOURCE / "pyinstxtractor_ng.py")
    parser.add_argument("--sample", type=Path, action="append")
    parser.add_argument("--temp-root", type=Path, default=Path(tempfile.gettempdir()) / "opencode")
    args = parser.parse_args()
    assert args.temp_root.is_dir(), args.temp_root
    workspace = Path(tempfile.mkdtemp(prefix="pykc-mt6-", dir=args.temp_root))
    try:
        original = run(["git", "show", BASE + ":pyinstxtractor_ng.py"], SOURCE)
        assert original.returncode == 0, original.stderr
        patch_check = workspace / "patch_check"
        patch_check.mkdir()
        (patch_check / "pyinstxtractor_ng.py").write_text(original.stdout, encoding="utf-8")
        patch_path = ROOT / "工具" / "补丁" / "pyinstxtractor-release.patch"
        checked = run(["git", "apply", "--check", str(patch_path)], patch_check)
        assert checked.returncode == 0, checked.stderr
        print("PATCH git apply --check PASS; base=" + BASE)
        if args.compare:
            baseline = workspace / "upstream_original.py"
            baseline.write_text(original.stdout, encoding="utf-8")
            print("UPSTREAM ORIGINAL " + BASE)
            assert fixtures(baseline, SOURCE / "tests", expected_failure=True) != 0
            spec = importlib.util.find_spec("pyinstxtractor_ng")
            print("INSTALLED " + importlib.metadata.version("pyinstxtractor-ng"))
            assert fixtures(Path(spec.origin), SOURCE / "tests", expected_failure=True) != 0
        print("PATCHED " + str(args.source))
        assert fixtures(args.source, SOURCE / "tests") == 0
        results = {"base": BASE, "xdis_runtime": importlib.metadata.version("xdis"),
                   "minimal_archives": minimal_archives(args.source, workspace),
                   "real_samples": []}
        for index, sample in enumerate(args.sample or DEFAULT_SAMPLES):
            assert sample.is_file(), sample
            results["real_samples"].append(real_sample(
                args.source, sample.resolve(), workspace / ("sample_" + str(index))))
        print(json.dumps(results, ensure_ascii=False, indent=2))
    finally:
        send2trash(str(workspace))


if __name__ == "__main__":
    main()
