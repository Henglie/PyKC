"""Real-bytecode/behaviour regression for the release pycdc (no GUI required).

Use --exe and --base-exe to compare candidate and baseline. Fixtures are authored here;
--issue536 is decompiled only, never executed. Python executables are required
locally; this checker does not download interpreters or attachments.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "third_party/src/pycdc"
FIXTURES = {
    "functions": '''
def combine(a = 3, *, first = 5, required, last = 7):
    return a + first * 10 + required * 100 + last * 1000
result = (combine(required=2), combine(4, last=9, required=1, first=6),
          combine.__defaults__, combine.__kwdefaults__, combine.__annotations__)
''',
    "calls": '''
import json
def add(a, b=2):
    return a * 10 + b
def dispatch(x):
    return add(x, b=4)
result = (dispatch(3), add(5), json.dumps({'b': 2, 'a': 1}, sort_keys=True),
          'abcabc'.replace('a', 'x', 1))
''',
    "closures": '''
def outer(x):
    def inner(a=2, *, scale=3):
        return (x + a) * scale
    return inner
f = outer(10)
result = (f(), f(5, scale=4), (lambda a=9: a + 1)())
''',
    "truth": '''
def choose(value):
    if value:
        return 11
    return 22
def negate(value):
    return not value
def convert(value):
    return not not value
result = (choose([]), choose([1]), negate([]), negate([1]), convert([]), convert([1]))
''',
    "fused": '''
def calc(a, b):
    x = a + 1
    y = b + 2
    return x * 10 + y
def swap(a, b):
    a, b = b, a
    return a * 10 + b
result = (calc(3, 5), swap(1, 2))
''',
    "subscript": '''
def get(values):
    return values[0] + values[1]
result = get([10, 20])
''',
    "old_loop": '''
def parse(items):
    result = []
    for item in items:
        if item:
            result.append(item + 1)
        else:
            result.append(9)
    return result
result = parse([0, 1, 2])
''',
    "kw_order": '''
events = []
def mark(value):
    events.append(value)
    return value
def collect(a, *, first, last):
    return a * 100 + first * 10 + last
result = (collect(mark(1), last=mark(2), first=mark(3)), events)
''',
    "signatures": '''
def collect(a=2, /, b=3, *args, required, last=7, **kwargs):
    return (a, b, args, required, last, kwargs)
def only(*, required, last=8):
    return required * 10 + last
f = lambda a=3, /, *args, required=5, **kwargs: (a, args, required, kwargs)
result = (collect(1, 4, 9, 10, last=6, required=5, x=8), only(required=2),
          f(1, 2, 3, required=4, x=5))
''',
    "decorators": '''
def decorate(f):
    f.tag = f.__name__
    return f
@decorate
def named(a=2):
    x = a + 3
    return x * 2
result = (named(), named.tag)
''',
    "star_calls": '''
def combine(a, b=3):
    return a * 10 + b
args = (2, 4)
kwargs = {'b': 6}
result = (combine(*args), combine(*(5,), **kwargs))
''',
    "instrumented": '''
def add(a, b=2):
    return a * 10 + b
def process(values):
    result = []
    for value in values:
        if value:
            result.append(add(value, b=4))
        else:
            result.append(add(9))
    return result
result = process([0, 1, 2])
''',
    "lazy_annotations": '''
def annotated(a: int = 3) -> int:
    return a + 1
result = (annotated(), annotated.__annotations__)
''',
    "truth_side_effects": '''
class Flag:
    def __init__(self, value):
        self.value = value
        self.count = 0
    def __bool__(self):
        self.count += 1
        return self.value
def convert(value):
    return not not value
bool = 99
empty = Flag(False)
full = Flag(True)
result = (convert(empty), convert(full), empty.count, full.count)
''',
    "short_circuit": '''
def both(a, b):
    return a and b
def either(a, b):
    return a or b
def mixed(a, b, c):
    return (a and b) or c
result = (both([], [1]), both([1], [2]), either([], [3]), either([4], [5]),
          mixed([], [1], [2]), mixed([1], [], [3]), mixed([1], [2], [3]))
''',
}


def kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if proc.poll() is None:
        proc.kill()


def run(command: list[str], timeout: float = 10) -> tuple[int, bytes, bytes, float]:
    """Bounded readers; watchdog remains active if a child holds a pipe open."""
    started = time.monotonic()
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=os.name != "nt")
    streams: list[bytearray] = [bytearray(), bytearray()]
    exceeded = threading.Event()

    def read(pipe, dest):
        while chunk := pipe.read(65536):
            if len(dest) + len(chunk) > 2 * 1024 * 1024:
                exceeded.set()
                kill_tree(proc)
                break
            dest.extend(chunk)
        pipe.close()

    threads = [threading.Thread(target=read, args=(pipe, dest), daemon=True)
               for pipe, dest in zip((proc.stdout, proc.stderr), streams)]
    for thread in threads:
        thread.start()
    while proc.poll() is None or any(t.is_alive() for t in threads):
        if exceeded.is_set() or time.monotonic() - started > timeout:
            kill_tree(proc)
            for thread in threads:
                thread.join(3)
            proc.wait(timeout=3)
            raise RuntimeError("output budget exceeded" if exceeded.is_set() else "timeout; process tree killed")
        time.sleep(0.01)
    return proc.wait(), bytes(streams[0]), bytes(streams[1]), time.monotonic() - started


def interpreter(version: str, explicit: str | None) -> list[str] | None:
    candidates = [[explicit]] if explicit else []
    if os.name == "nt":
        candidates.append(["py", "-" + version])
        uv = Path.home() / "AppData/Roaming/uv/python"
        candidates.extend([str(p)] for p in sorted(uv.glob("cpython-" + version + ".*-windows-*/python.exe")))
    candidates.append(["python" + version])
    for candidate in candidates:
        try:
            rc, out, _, _ = run(candidate + ["-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
            if rc == 0 and out.strip().decode() == version:
                return candidate
        except (OSError, RuntimeError):
            continue
    return None


def check_fixture(exe: Path, python: list[str], version: str, name: str, work: Path):
    source = FIXTURES[name]
    src = work / (version + "-" + name + ".py")
    pyc = src.with_suffix(".pyc")
    src.write_text(source, encoding="utf-8")
    compile_code = "import py_compile,sys; py_compile.compile(sys.argv[1], cfile=sys.argv[2], doraise=True)"
    rc, _, err, _ = run(python + ["-c", compile_code, str(src), str(pyc)])
    if rc:
        raise RuntimeError("fixture compilation: " + err.decode(errors="replace")[:200])
    if name == "instrumented":
        # Controlled synthetic monitoring variants. CPython stores original
        # instructions in co_code, so ordinary py_compile cannot emit these.
        # Mutate ONLY the marshal byte strings, never execute the mutated pyc.
        instrument = '''
import dis, marshal, opcode, sys, types
path = sys.argv[1]
data = bytearray(open(path, 'rb').read())
root = marshal.loads(data[16:])
selected = {'RESUME', 'CALL', 'CALL_KW', 'FOR_ITER', 'END_FOR', 'POP_ITER',
            'RETURN_VALUE', 'JUMP_BACKWARD', 'NOT_TAKEN',
            'POP_JUMP_IF_TRUE', 'POP_JUMP_IF_FALSE'}
changed = 0
def visit(code):
    global changed
    start = data.find(code.co_code)
    assert start >= 16 and data.find(code.co_code, start + 1) == -1
    for inst in dis.get_instructions(code):
        replacement = 'INSTRUMENTED_' + inst.opname
        if inst.opname in selected and replacement in opcode.opmap:
            data[start + inst.offset] = opcode.opmap[replacement]
            changed += 1
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            visit(const)
visit(root)
assert changed > 5
open(path, 'wb').write(data)
print(changed)
'''
        rc, _, err, _ = run(python + ["-c", instrument, str(pyc)])
        if rc:
            raise RuntimeError("instrumented fixture generation: " + err.decode(errors="replace")[:250])
    rc, output, err, elapsed = run([str(exe), str(pyc)])
    text = output.decode("utf-8", errors="replace")
    (work / (version + "-" + name + "-decompiled.py")).write_text(text, encoding="utf-8")
    if rc or b"Unsupported" in err or "Decompyle incomplete" in text or not text.strip():
        raise RuntimeError("decompile rc=%d: %s" % (rc, err.decode(errors="replace")[:180]))
    tree = ast.parse(text)
    if not tree.body:
        raise RuntimeError("empty AST")
    # Only controlled fixtures are executed, in separate timed processes.
    probe = "import sys; ns={}; exec(compile(open(sys.argv[1]).read(), sys.argv[1], 'exec'), ns); print(repr(ns['result']))"
    recovered = work / (version + "-" + name + "-decompiled.py")
    before = run(python + ["-c", probe, str(src)])
    after = run(python + ["-c", probe, str(recovered)])
    if before[0] or after[0] or before[1] != after[1]:
        raise RuntimeError("behaviour mismatch: original=%r recovered=%r error=%r" %
                           (before[1][:250], after[1][:250], after[2][:250]))
    return {"version": version, "fixture": name, "bytes": len(output), "seconds": round(elapsed, 3),
            "result": after[1].decode().strip()}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    default = SOURCE / ("build-mt4/Release/pycdc.exe" if os.name == "nt" else "build-mt4/pycdc")
    parser.add_argument("--exe", "--candidatebinary", type=Path, default=default)
    parser.add_argument("--base-exe", "--basebinary", type=Path, help="build of the stated patch baseline")
    parser.add_argument("--python27")
    parser.add_argument("--python313")
    parser.add_argument("--python314")
    parser.add_argument("--issue536", type=Path, help="decompile-only attachment; never execute")
    parser.add_argument("--versions", default="2.7,3.8,3.11,3.13,3.14")
    parser.add_argument("--fixtures", help="comma-separated fixture names (default: version-appropriate set)")
    args = parser.parse_args()
    exe = args.exe.resolve()
    if not exe.is_file():
        parser.error("binary does not exist: " + str(exe))
    if args.base_exe and not args.base_exe.is_file():
        parser.error("baseline binary does not exist: " + str(args.base_exe))
    parent = ROOT / "临时"
    if not parent.is_dir():
        parser.error("temporary parent does not exist: " + str(parent))
    work = Path(tempfile.mkdtemp(prefix="pycdc-check-", dir=parent))
    results, failures, skipped, comparisons = [], [], [], []
    for version in args.versions.split(","):
        python = interpreter(version, getattr(args, "python" + version.replace(".", ""), None))
        if python is None:
            skipped.append(version)
            continue
        names = list(FIXTURES) if version in ("3.13", "3.14") else ["calls", "truth", "fused", "subscript", "old_loop"]
        # Deferred 3.14 annotations fail explicitly; they are a documented gap,
        # not a passing fixture with annotations silently erased.
        if version == "3.14":
            names.remove("lazy_annotations")
        if args.fixtures:
            names = args.fixtures.split(",")
            unknown = set(names) - FIXTURES.keys()
            if unknown:
                parser.error("unknown fixture names: " + repr(unknown))
        for name in names:
            comparison = {"version": version, "fixture": name}
            if args.base_exe:
                try:
                    comparison["base"] = check_fixture(args.base_exe.resolve(), python, version, name, work)
                except (OSError, RuntimeError, SyntaxError) as exc:
                    comparison["base_error"] = str(exc)
                print("BASE", version, name, "PASS" if "base" in comparison else comparison["base_error"])
            try:
                result = check_fixture(exe, python, version, name, work)
                results.append(result)
                comparison["candidate"] = result
                print("PASS", version, name, result["bytes"], "bytes", result["result"])
            except (OSError, RuntimeError, SyntaxError) as exc:
                failures.append({"version": version, "fixture": name, "error": str(exc)})
                comparison["candidate_error"] = str(exc)
                print("FAIL", version, name, str(exc))
            comparisons.append(comparison)
    if args.issue536:
        for label, binary in [("candidate", exe)] + ([("base", args.base_exe.resolve())] if args.base_exe else []):
            try:
                rc, out, err, elapsed = run([str(binary), str(args.issue536.resolve())])
                if rc or len(out) < 100 or b"def _parse(" not in out:
                    raise RuntimeError("gettext attachment decompile failed: " + err.decode(errors="replace")[:200])
                recovered = work / ("issue536-" + label + ".py")
                recovered.write_bytes(out)
                python27 = interpreter("2.7", args.python27)
                syntax = None
                if python27:
                    parsed = run(python27 + ["-c", "import ast,sys; ast.parse(open(sys.argv[1]).read())", str(recovered)])
                    syntax = {"valid": parsed[0] == 0, "diagnostics": parsed[2].decode(errors="replace")}
                record = {"fixture": "issue536-decompile-only", "binary": label,
                          "bytes": len(out), "seconds": round(elapsed, 3),
                          "input_sha256": hashlib.sha256(args.issue536.read_bytes()).hexdigest(),
                          "syntax": syntax, "diagnostics": err.decode(errors="replace")}
                results.append(record)
                print("BOUNDED issue536", label, len(out), "bytes", round(elapsed, 3), "s", "syntax", syntax)
            except (OSError, RuntimeError) as exc:
                failures.append({"fixture": "issue536-decompile-only", "binary": label, "error": str(exc)})
                print("FAIL issue536", label, exc)
    report = {"exe": str(exe), "exe_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
               "results": results, "failures": failures, "skipped_versions": skipped,
               "baseline_exe": str(args.base_exe.resolve()) if args.base_exe else None,
               "baseline_sha256": hashlib.sha256(args.base_exe.read_bytes()).hexdigest() if args.base_exe else None,
               "comparisons": comparisons,
              "limitations": "3.14 lazy annotations / complex control flow / remaining unsupported opcodes not certified"}
    report_path = work / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("REPORT", report_path)
    controlled = sum("version" in result for result in results)
    print("TOTAL", controlled, "PASS", len(failures), "FAIL", "BOUNDED_ATTACHMENTS", len(results) - controlled,
          "SKIPPED", skipped)
    return 1 if failures or skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
