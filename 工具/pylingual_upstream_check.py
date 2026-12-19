"""Offline SOURCE-first regressions and optional real-model issue probes.

Run with third_party/pylingual-venv/Scripts/python.exe. No install required.
--baseline loads only decompiler.py from the pinned upstream Git revision.
--exceptions-baseline independently restores the upstream exception templates.
--exceptions runs real-bytecode tests; --patch checks both independent patches.
--models uses existing 3.8/3.11 caches; temporary fixtures go to Recycle Bin.
"""

import argparse
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "third_party" / "src" / "pylingual"
BASELINE = "29aa2d2b53009e989961cafa9f040c0654b34867"

ISSUE109 = '''def main():
    try:
        try:
            try:
                pass
            except Exception as e:
                pass
        except Exception as e:
            pass
    except Exception as e:
        try:
            try:
                pass
            except Exception as e:
                pass
        except Exception as e:
            try:
                pass
            except Exception as e:
                pass
if __name__ == "__main__":
    main()
'''

CONTEXT = '''class Manager:
    def __init__(self, events):
        self.events = events
    def __enter__(self):
        self.events.append("enter")
        return 7
    def __exit__(self, kind, value, traceback):
        self.events.append("exit")
        return False
def run():
    events = []
    try:
        with Manager(events) as value:
            events.append(value)
            raise ValueError("fixture")
    except ValueError:
        events.append("caught")
    return events
'''

DECORATORS = '''def twice(function):
    def wrapped(value):
        return function(value) * 2
    return wrapped
def mark(cls):
    cls.marked = getattr(cls, "marked", 0) + 1
    return cls
@twice
@twice
def calculate(value):
    return value + 1
@mark
@mark
class Item:
    value = 3
def run():
    return calculate(4), Item.marked, Item.value
'''


def prepare(baseline, exceptions_baseline=False):
    os.environ.update(HF_HOME=str(ROOT / "third_party" / "pylingual-models"), HF_HUB_OFFLINE="1", UV_OFFLINE="1", PYTHONIOENCODING="utf-8")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(SOURCE))
    import pylingual.decompiler as engine
    if exceptions_baseline:
        import importlib
        from pylingual.control_flow_reconstruction.cft import template_dict, version_specific_template_dict
        module = importlib.import_module("pylingual.control_flow_reconstruction.templates.Exception")
        for registry in (template_dict, *version_specific_template_dict.values()):
            for run, templates in registry.items():
                registry[run] = [(cls, priority) for cls, priority in templates if cls.__module__ != module.__name__]
        original = subprocess.check_output(["git", "-C", str(SOURCE), "show", f"{BASELINE}:pylingual/control_flow_reconstruction/templates/Exception.py"], text=True, encoding="utf-8")
        exec(compile(original, "<pinned-upstream-exceptions>", "exec"), module.__dict__)
    if baseline:
        original = subprocess.check_output(["git", "-C", str(SOURCE), "show", f"{BASELINE}:pylingual/decompiler.py"], text=True, encoding="utf-8")
        exec(compile(original, "<pinned-upstream-decompiler>", "exec"), engine.__dict__)
    print(f"SOURCE={engine.__file__} baseline={baseline} exceptions_baseline={exceptions_baseline}", flush=True)
    return engine


def regressions(exceptions=False):
    suite = unittest.defaultTestLoader.discover(str(SOURCE / "test"), pattern="test_nested_exceptions.py" if exceptions else "test_segmentation_correction.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return result.wasSuccessful()


def exception_corpus():
    sys.path.insert(0, str(SOURCE / "test"))
    from test_nested_exceptions import NestedExceptionTests
    NestedExceptionTests.setUpClass()
    check = NestedExceptionTests()
    source = (SOURCE / "test" / "Exception.py").read_text(encoding="utf-8")
    passed, failed = [], {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            fixture = ast.get_source_segment(source, node)
            try:
                check.reconstruct(fixture)
            except Exception as error:
                failed[node.name] = f"{type(error).__name__}: {str(error).splitlines()[0]}"
            else:
                passed.append(node.name)
    print("CORPUS=" + json.dumps({"passed": passed, "failed": failed, "total": len(passed) + len(failed)}, ensure_ascii=False), flush=True)


def recycle(path):
    cleanup_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([str(cleanup_python), "-c", "import sys; from send2trash import send2trash; send2trash(sys.argv[1])", str(path)], check=True)


def validate_patch(work):
    """Apply to a disposable index, leaving the checkout and real index intact."""
    work.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="pylingual-patch-", dir=work))
    env = dict(os.environ, GIT_INDEX_FILE=str(temp / "index"))
    patches = (
        (ROOT / "工具" / "补丁" / "pylingual-release.patch", ("pylingual/decompiler.py", "test/test_segmentation_correction.py")),
        (ROOT / "工具" / "补丁" / "pylingual-exceptions.patch", ("pylingual/control_flow_reconstruction/templates/Exception.py", "test/test_nested_exceptions.py")),
    )
    git = ["git", "-C", str(SOURCE)]
    try:
        for patch_path, files in patches:
            subprocess.run([*git, "read-tree", BASELINE], env=env, check=True)
            subprocess.run([*git, "apply", "--cached", "--check", str(patch_path)], env=env, check=True)
            subprocess.run([*git, "apply", "--cached", str(patch_path)], env=env, check=True)
            subprocess.run([*git, "diff", "--cached", "--check", BASELINE], env=env, check=True)
            for relative in files:
                applied = subprocess.check_output([*git, "show", f":{relative}"], env=env, text=True, encoding="utf-8")
                assert applied == (SOURCE / relative).read_text(encoding="utf-8"), relative
            print(f"PATCH PASS: {patch_path.name}, independent forward apply to {BASELINE}; files match the working source", flush=True)
        subprocess.run([*git, "read-tree", BASELINE], env=env, check=True)
        for patch_path, _ in patches:
            subprocess.run([*git, "apply", "--cached", str(patch_path)], env=env, check=True)
        subprocess.run([*git, "diff", "--cached", "--check", BASELINE], env=env, check=True)
        print("PATCH PASS: both patches also apply together", flush=True)
    finally:
        recycle(temp)


def oracle_cfts(pyc_path, source):
    from pylingual.control_flow_reconstruction.source import sanitize_lines
    from pylingual.control_flow_reconstruction.structure import bc_to_cft
    from pylingual.editable_bytecode import PYCFile
    pyc = PYCFile(pyc_path)
    seen = set()
    for bc in pyc.iter_bytecodes():
        lno_insts = bc.get_lno_insts(previously_seen_lines=seen)
        seen.update(lno_insts)
        for line, instructions in lno_insts.items():
            for i, inst in enumerate(instructions):
                inst.starts_line = line if i == 0 else None
    lines = sanitize_lines(source.splitlines())
    return {bc.name: type(bc_to_cft(bc, lines)).__name__ for bc in pyc.iter_bytecodes()}


def structure_probe(work, version):
    from pylingual.control_flow_reconstruction.cfg import CFG
    from pylingual.control_flow_reconstruction.cft import get_template_runs
    from pylingual.control_flow_reconstruction.source import sanitize_lines
    from pylingual.control_flow_reconstruction.structure import iteration
    from pylingual.control_flow_reconstruction.templates.CDG import CDG
    from pylingual.editable_bytecode import PYCFile
    from pylingual.editable_bytecode.control_flow_graph import bytecode_to_control_flow_graph
    from pylingual.utils.generate_bytecode import compile_version
    from pylingual.utils.version import PythonVersion
    work.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="pylingual-structure-", dir=work))
    try:
        path, pyc_path = temp / "nested.py", temp / "nested.pyc"
        path.write_text(ISSUE109, encoding="utf-8")
        compile_version(path, pyc_path, PythonVersion(version))
        pyc = PYCFile(pyc_path)
        seen = set()
        for bytecode in pyc.iter_bytecodes():
            lno_insts = bytecode.get_lno_insts(previously_seen_lines=seen)
            seen.update(lno_insts)
            for line, instructions in lno_insts.items():
                for i, inst in enumerate(instructions):
                    inst.starts_line = line if i == 0 else None
        bc = list(pyc.iter_bytecodes())[1]
        print(bc.disasm_view(False))
        print("EXCEPTION_TABLE", bc.named_exception_table)
        graph = bytecode_to_control_flow_graph(bc)
        print("REACHABLE", [inst.offset for inst in graph])
        cfg = CFG.from_graph(graph, bc, source=sanitize_lines(ISSUE109.splitlines()))
        runs = [[template for template in run if template is not CDG] for run in get_template_runs(bc.version[:2])]
        while len(cfg) > 1 and iteration(cfg, runs):
            pass
        from pylingual.control_flow_reconstruction.templates.Exception import NamedExc3_11, ExceptExc3_11, Try3_11
        for offset, template in ((98, NamedExc3_11), (90, ExceptExc3_11), (52, ExceptExc3_11), (0, Try3_11)):
            if any(node.offset == offset for node in cfg):
                copy = cfg.copy()
                print("MATCH", offset, template.try_match(cfg, cfg.node_by_offset(offset)))
                cfg.clear()
                cfg.update(copy)
        for node in sorted(cfg, key=lambda node: node.offset):
            print("NODE", repr(node))
            print("OUT", [(dest.offset, edge["kind"].value) for _, dest, edge in cfg.out_edges(node, data=True)])
    finally:
        recycle(temp)


def model_probes(engine, work, top_k, version, only, trace=False):
    from pylingual.utils.generate_bytecode import compile_version
    from pylingual.utils.version import PythonVersion
    work.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="pylingual-mt5-", dir=work))
    report = []
    original_cflow = engine.Decompiler.run_cflow_reconstruction
    if trace:
        def traced_cflow(d):
            for bc in d.ordered_bytecodes:
                print("MODEL_LINES", bc.name, [(inst.offset, inst.starts_line, d.source_lines[inst.starts_line - 1]) for inst in bc if inst.starts_line is not None])
            return original_cflow(d)
        engine.Decompiler.run_cflow_reconstruction = traced_cflow
    try:
        sys.path.insert(0, str(SOURCE / "test"))
        from test_nested_exceptions import NESTED_RAISE
        for name, source, expected in (("issue109", ISSUE109, None), ("nested_raise", NESTED_RAISE, ["inner", "middle", "handler", "outer"]), ("context", CONTEXT, ["enter", 7, "exit", "caught"]), ("decorators", DECORATORS, (20, 2, 3))):
            if only and name not in only:
                continue
            path = temp / f"{name}.py"
            pyc = temp / f"{name}.pyc"
            path.write_text(source, encoding="utf-8")
            compile_version(path, pyc, PythonVersion(version))
            entry = {"fixture": name, "version": version, "top_k": top_k}
            try:
                result = engine.decompile(pyc, top_k=top_k, timeout=300)
                if trace:
                    for r in result.equivalence_results:
                        if not isinstance(r, Exception) and not r.success and r.bc_a is not None and r.bc_b is not None:
                            print("EXPECTED_BYTECODE", r.bc_a.disasm_view(False), r.bc_a.named_exception_table)
                            print("RESTORED_BYTECODE", r.bc_b.disasm_view(False), r.bc_b.named_exception_table)
                entry["equivalence_results"] = [
                    {"success": r.success, "message": r.message, "name_a": r.name_a, "name_b": r.name_b} if not isinstance(r, Exception) else {"exception": str(r)}
                    for r in result.equivalence_results
                ]
                entry["passed"] = sum(not isinstance(r, Exception) and r.success for r in result.equivalence_results)
                entry["checked"] = len(result.equivalence_results)
                entry["source"] = result.decompiled_source
                if hasattr(engine.Decompiler, "result_for_bytecode"):
                    probe = engine.Decompiler.__new__(engine.Decompiler)
                    probe.ordered_bytecodes = list(result.original_pyc.iter_bytecodes())
                    entry["identity_mapping_verified"] = all(
                        probe.result_for_bytecode(i, result.equivalence_results) is not None
                        for i in range(len(probe.ordered_bytecodes))
                    )
                if name == "issue109":
                    entry["oracle_cfts"] = oracle_cfts(pyc, source)
                ast.parse(result.decompiled_source)
                entry["syntax"] = True
                if expected is not None:
                    original, restored = {}, {}
                    exec(compile(source, "<self-authored-original>", "exec"), original)
                    exec(compile(result.decompiled_source, "<self-authored-restored>", "exec"), restored)
                    actual = restored["run"]()
                    entry["behavior"] = actual == original["run"]() == expected
                    entry["actual"] = actual
                    if name == "nested_raise":
                        entry["early_return"] = restored["run"](2) == original["run"](2) == ["early"]
                        escaped = []
                        for namespace in (original, restored):
                            try:
                                namespace["run"](1)
                            except TypeError as error:
                                escaped.append(str(error))
                        entry["uncaught_exception"] = escaped == ["escape", "escape"]
                        entry["behavior"] = entry["behavior"] and entry["early_return"] and entry["uncaught_exception"]
            except Exception as error:
                entry["error"] = f"{type(error).__name__}: {error}"
                entry["notes"] = getattr(error, "__notes__", [])
            report.append(entry)
            print(json.dumps(entry, ensure_ascii=False, indent=2), flush=True)
        print("MODEL_SUMMARY=" + json.dumps([{k: v for k, v in e.items() if k not in ("source", "equivalence_results")} for e in report], ensure_ascii=False), flush=True)
        return report
    finally:
        engine.Decompiler.run_cflow_reconstruction = original_cflow
        recycle(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--exceptions-baseline", action="store_true")
    parser.add_argument("--exceptions", action="store_true", help="Run the model-free nested-exception regressions")
    parser.add_argument("--corpus", action="store_true", help="Compare the existing upstream Exception.py function fixtures without models")
    parser.add_argument("--models", action="store_true")
    parser.add_argument("--patch", action="store_true", help="Verify forward apply against the fixed baseline in a disposable Git index")
    parser.add_argument("--structure", action="store_true", help="Inspect the exact-line nested exception CFG before CDG fallback")
    parser.add_argument("--trace", action="store_true", help="Print model source-line assignments before structural reconstruction")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--version", choices=("3.8", "3.11"), default="3.11")
    parser.add_argument("--only", action="append", choices=("issue109", "nested_raise", "context", "decorators"))
    parser.add_argument("--work", type=Path, default=ROOT / "临时")
    args = parser.parse_args()
    engine = prepare(args.baseline, args.exceptions_baseline)
    if args.corpus:
        exception_corpus()
    elif args.structure:
        structure_probe(args.work.resolve(), args.version)
    elif args.patch:
        validate_patch(args.work.resolve())
    elif args.models:
        report = model_probes(engine, args.work.resolve(), args.top_k, args.version, args.only, args.trace)
        sys.exit(0 if report and all(e.get("checked", 0) > 0 and e.get("passed") == e["checked"] and "error" not in e and e.get("behavior", True) for e in report) else 1)
    else:
        sys.exit(0 if regressions(args.exceptions) else 1)


if __name__ == "__main__":
    main()
