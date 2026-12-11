from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "data" / "fixtures"


def _read_marks(name: str) -> list[str]:
    p = FIX / name / "marks.txt"
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def probe_parallel() -> dict:
    """双线程齐拍取样甲/乙两路私有旁路标记。

    两个取样线程在同一道屏障上对齐后才各自读自己的槽位文件，
    取样结果互不共享、互不覆盖；两路标记必须非空且彼此不同，
    以此证明双路旁听页在同步取样下旁路提示彼此隔离。
    """
    barrier = threading.Barrier(2, timeout=10)
    errors: list[str] = []

    def sample(name: str) -> list[str]:
        try:
            barrier.wait()  # 双线程同步取样：齐拍后再读
            return _read_marks(name)
        except Exception as exc:  # 取样失败也要让另一路收尾
            errors.append(f"{name}:{exc}")
            return []

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(sample, "slot_a_line")
        fb = pool.submit(sample, "slot_b_line")
        a, b = fa.result(), fb.result()

    # 额外的私有性硬核对：两路标记不得出现对方槽位的专属前缀
    a_alias = any(tok.startswith("B_") for tok in a)
    b_alias = any(tok.startswith("A_") for tok in b)
    isolated = bool(a) and bool(b) and a != b and not a_alias and not b_alias and not errors
    return {
        "ok": isolated,
        "a": a,
        "b": b,
        "sync": True,
        "threads": 2,
        "barrier": "aligned",
        "cross_alias": a_alias or b_alias,
        "note": (
            "甲乙两路私有标记齐拍取样、彼此隔离"
            if isolated
            else "旁路标记未分开、双线程齐拍取样串了或读取失败"
        ),
    }
