"""反编译器基类：统一「run(pyc) → (成功与否, 源码文本/错误)」契约。"""
from ..proc import run_tool


def parse_version(version: str | None) -> tuple[int, int] | None:
    if not version:
        return None
    parts = version.split(".")
    try:
        return (int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


class BaseDecompiler:
    id = ""
    label_key = ""
    label = ""
    priority = 100        # 越小越靠前（仅展示排序用，链顺序由 auto_chain 定）
    long_running = False  # pylingual 这类首跑加载模型的标 True（前端提示）
    timeout = 120         # 单文件超时（秒），挂死工具的止损线

    def available(self) -> bool:
        raise NotImplementedError

    def run(self, job, pyc_path: str, out_path: str) -> dict:
        """反编译单个 pyc。成功时源码写入 out_path。
        返回 {ok, note}，note 为失败/降级原因 key。"""
        raise NotImplementedError

    # ---- 子类共用 ----
    def _run_capture(self, job, args):
        rc, out, err, timed_out = run_tool(job, args, timeout=self.timeout)
        if timed_out:
            return {"ok": False, "note": "timeout", "rc": rc, "out": "", "err": ""}
        if rc != 0:
            tail = "\n".join(err.strip().splitlines()[-3:]) or out.strip()[-300:]
            return {"ok": False, "note": f"exit_{rc}", "rc": rc, "out": out, "err": tail}
        return {"ok": True, "rc": rc, "out": out, "err": err}
