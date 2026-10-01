"""智能适配调度：识别 → 解包 → pyc 清单 → 逐文件反编译 → 汇总双 zip。

进度权重：识别 5 / 解包 30 / 清单 35 / 反编译 90 / 打包 100。
每个 pyc 按自身魔数选链（auto_chain），手动模式全程用用户指定的那一个工具。
"""
import os
import zipfile

from . import analyzer, config
from .decompilers import auto_chain, get_decompiler
from .proc import JobCanceled
from .unpackers import get_unpacker

# 解包产物里已知的容器目录（PyInstaller 目录结构），还原源码路径时剥掉。
# 实际命名随版本有差异（PYZ-00.pyz_extracted / PYZ.pyz_extracted / base_library.zip_extracted），
# 统一按后缀特征识别。
_STATIC_CONTAINERS = {"_internal"}


def _is_container(part: str) -> bool:
    return part in _STATIC_CONTAINERS or part.endswith(".pyz_extracted") \
        or part.endswith(".zip_extracted")
_MAIN_HINTS = ("__main__", "main", "app", "run", "start", "gui", "cli")


def run_job(job, opts: dict):
    try:
        _run(job, opts or {})
        if job.state == "running":
            job.finish("done")
    except JobCanceled:
        job.finish("canceled")
    except Exception as exc:
        job.finish("error", f"{type(exc).__name__}: {exc}")
        raise


def _check_cancel(job):
    if job.cancel_requested:
        raise JobCanceled()


def _run(job, opts: dict):
    job.emit("stage", stage="identify")
    # ── 1. 识别（0-5%）──
    info = analyzer.identify(job.upload_path)
    job.progress(5, "identify", info.get("evidence") or info.get("hint") or info["packager"])
    job.result["identification"] = info
    packager = info["packager"]

    if packager == "unknown":
        job.finish("error", "unknown_format")
        return
    if packager == "nuitka" or info.get("restorable") is False:
        job.result["not_restorable"] = True
        job.progress(100, "done", "nuitka_not_restorable")
        return

    # ── 2. 解包（5-30%）──
    job.emit("stage", stage="unpack")
    wanted = opts.get("unpacker") if opts.get("mode") == "manual" else None
    unpacker_cls = get_unpacker(wanted or packager)
    if unpacker_cls is None:
        job.finish("error", f"unpacker_missing:{wanted or packager}")
        return
    unpacker = unpacker_cls()
    if not unpacker.available():
        job.finish("error", f"tool_not_installed:{unpacker.id}")
        return
    job.progress(8, "unpack", unpacker.label)
    unpacked = unpacker.unpack(job, job.upload_path, job.workdir)
    _check_cancel(job)
    extract_dir = unpacked["extract_dir"]
    pyc_files = unpacked["pyc_files"]
    job.result["notes"] = unpacked.get("notes", [])
    if not extract_dir:
        job.finish("error", "extract_dir_missing")
        return
    job.progress(30, "unpack", f"{len(pyc_files)} pyc")

    # ── 3. 清单与主 pyc 判定（30-35%）──
    job.emit("stage", stage="collect")
    main_pyc = _pick_main_pyc(job, extract_dir, pyc_files)
    stdlib = analyzer.stdlib_top_names()
    targets = []
    skipped = 0
    for p in pyc_files:
        rel = os.path.relpath(p, extract_dir)
        if p != main_pyc and _is_stdlib_noise(rel, stdlib):
            skipped += 1
            continue
        targets.append(p)
    if main_pyc and main_pyc not in targets:
        targets.insert(0, main_pyc)
    version_count = {}
    for p in targets:
        v = analyzer.pyc_version_from_file(p)
        if v:
            version_count[v] = version_count.get(v, 0) + 1
    majority_ver = max(version_count, key=version_count.get) if version_count else info.get("python_version")
    job.result["python_version"] = majority_ver or info.get("python_version")
    job.result["files_total"] = len(targets)
    job.result["files_skipped_stdlib"] = skipped
    job.progress(35, "collect", f"main={os.path.basename(main_pyc) if main_pyc else '?'}")
    _check_cancel(job)

    if not targets:
        if main_pyc is None and not pyc_files:
            job.finish("error", "no_bytecode_found")
            return
        job.progress(100, "done", "no_user_code")  # 全是标准库噪音
        return

    # ── 4. 反编译（35-90%）──
    job.emit("stage", stage="decompile")
    source_root = os.path.join(job.workdir, config.SOURCE_SUBDIR)
    os.makedirs(source_root, exist_ok=True)

    manual_dec = opts.get("decompiler") if opts.get("mode") == "manual" else None
    chain_ids = [manual_dec] if manual_dec else auto_chain(job.result["python_version"])
    job.result["chain"] = chain_ids
    job.log("chain: " + " → ".join(chain_ids))

    # 并行还原：文件彼此独立，子进程才是瓶颈，线程池够用
    from concurrent.futures import ThreadPoolExecutor
    workers = max(2, min(8, os.cpu_count() or 4))

    def decompile_one(pyc: str) -> dict:
        rel = os.path.relpath(pyc, extract_dir)
        out_rel = _source_rel(rel)
        out_path = os.path.join(source_root, out_rel)
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        ver = analyzer.pyc_version_from_file(pyc)
        used, note = None, None
        for dec_id in chain_ids:
            dec = get_decompiler(dec_id)
            if dec is None or not dec().available():
                continue
            try:
                res = dec().run(job, pyc, out_path)
            except JobCanceled:
                raise
            except Exception as exc:
                res = {"ok": False, "note": f"{type(exc).__name__}"}
            if res.get("ok"):
                used, note = dec_id, res.get("note")
                break
        if used is None:
            used, note = None, "all_tools_failed"
            if not os.path.exists(out_path):
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(f"# 还原失败：{rel}\n# 无可用工具能处理该文件\n")
        return {"rel": rel.replace("\\", "/"), "out_rel": out_rel.replace("\\", "/"),
                "tool": used, "note": note, "pyver": ver}

    tree, tools_used, failed = [], {}, 0
    span = 55.0 / len(targets)
    done_count = 0
    import threading as _th
    counter_lock = _th.Lock()

    def _on_done(fut):
        nonlocal done_count
        r = fut.result()
        tree.append(r)
        tools_used[r["tool"] or "failed"] = tools_used.get(r["tool"] or "failed", 0) + 1
        with counter_lock:
            done_count += 1
            n = done_count
        job.progress(35 + span * n, "decompile",
                     f"{n}/{len(targets)} {os.path.basename(r['rel'])}")
        job.emit("file", rel=r["rel"], tool=r["tool"], ok=r["tool"] is not None)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(decompile_one, p) for p in targets]
        for fut in futures:
            fut.add_done_callback(_on_done)
        # 等全部结束（异常在取结果时抛出）
        for fut in futures:
            fut.result()
    _check_cancel(job)
    tree.sort(key=lambda x: x["out_rel"])
    failed = sum(1 for x in tree if x["tool"] is None)

    job.result.update(files_done=len(targets) - failed, files_failed=failed,
                      tools_used=tools_used, tree=tree)

    # ── 5. 主 pyc 预览 + 双 zip（90-100%）──
    job.emit("stage", stage="package")
    stem = os.path.splitext(os.path.split(job.upload_path)[1])[0]
    zips_dir = os.path.join(job.workdir, config.ZIPS_SUBDIR)
    os.makedirs(zips_dir, exist_ok=True)

    main_info = None
    if main_pyc:
        out_rel = _source_rel(os.path.relpath(main_pyc, extract_dir))
        main_src = os.path.join(source_root, out_rel)
        entry = next((t for t in tree if t["out_rel"] == out_rel.replace("\\", "/")), None)
        main_info = {"pyc": os.path.basename(main_pyc),
                     "source_rel": out_rel.replace("\\", "/"),
                     "source_path": main_src,
                     "tool": entry["tool"] if entry else None,
                     "pyver": entry["pyver"] if entry else None}
        job.result["main"] = main_info

    unpacked_zip = _zip_dir(zips_dir, extract_dir, f"{stem}-unpacked.zip")
    source_zip = _zip_dir(zips_dir, source_root, f"{stem}-source.zip")
    job.result["downloads"] = {
        "unpacked": {"path": unpacked_zip, "name": os.path.basename(unpacked_zip)},
        "source": {"path": source_zip, "name": os.path.basename(source_zip)},
    }
    job.progress(100, "package", "done")


# PyInstaller 引导/运行时钩子模块，绝非用户主脚本
_BOOT_PREFIXES = ("pyimod", "pyi_", "pyiboot")


def _is_boot_module(name: str) -> bool:
    low = name.lower()
    return any(low.startswith(p) for p in _BOOT_PREFIXES)


def _pick_main_pyc(job, extract_dir: str, pyc_files: list[str]) -> str | None:
    """主 pyc 判定：解包根目录下的可读魔数文件，排除引导模块后
    按 同名 > 名字前缀互含 > 常见入口名 > 体积最大 排序。"""
    stem = os.path.splitext(os.path.split(job.upload_path)[1])[0].lower()
    top = []
    for name in os.listdir(extract_dir):
        p = os.path.join(extract_dir, name)
        if os.path.isfile(p) and (not os.path.splitext(name)[1]
                                  or name.lower().endswith((".pyc", ".pyo"))):
            if analyzer.pyc_version_from_file(p):
                top.append(p)
    if not top:
        return None

    def score(p):
        n = os.path.splitext(os.path.basename(p))[0].lower()
        boot = 1 if _is_boot_module(n) else 0
        if n == stem:
            rank = 0
        elif stem.startswith(n) or n.startswith(stem):
            rank = 1
        elif n in _MAIN_HINTS:
            rank = 2
        else:
            rank = 3
        return (boot, rank, -os.path.getsize(p))

    best = sorted(top, key=score)[0]
    if _is_boot_module(os.path.splitext(os.path.basename(best))[0]):
        # 全是引导模块（罕见）：退回体积最大的无扩展名文件
        bare = [p for p in top if not os.path.splitext(p)[1]]
        return (max(bare, key=os.path.getsize) if bare
                else max(top, key=os.path.getsize))
    return best


def _is_stdlib_noise(rel: str, stdlib: set[str]) -> bool:
    parts = rel.replace("\\", "/").split("/")
    for part in parts[:-1]:
        if _is_container(part):
            continue
        return part in stdlib
    return os.path.splitext(parts[-1])[0] in stdlib


def _source_rel(rel: str) -> str:
    """解包产物相对路径 → 还原源码相对路径（剥容器目录、pyc→py、裸名补 .py）。"""
    parts = [p for p in rel.replace("\\", "/").split("/") if not _is_container(p)]
    out = "/".join(parts) if parts else "unknown.py"
    if out.lower().endswith((".pyc", ".pyo")):
        out = out[:-4] + ".py"
    elif not os.path.splitext(out)[1]:
        out += ".py"
    return out


def _zip_dir(zips_dir: str, src_dir: str, zip_name: str) -> str:
    out = os.path.join(zips_dir, zip_name)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _dirs, files in os.walk(src_dir):
            for fn in files:
                p = os.path.join(base, fn)
                zf.write(p, os.path.relpath(p, src_dir))
    return out
