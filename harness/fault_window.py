"""故障提示可见窗：四段时序 + 无故障对照的唯一判定口径。

Verilog 自检台 ``tb/tb_fault_window.v`` 按同一组向量逐拍仿真并打印
``FAULT_TRACE``；本模块用独立的周期黄金模型重新计算期望窗口，解析仿真日志
做合取核对，并产出「挂住 / 只露」两种口径的对调证据与冷启动口径持久化。

页面（后端 /api/fault、故障灯窗页）与终局并读都只读这里的报告，
不允许占空页、边沿页另编一套相左说法。
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"
MODE_FILE = RUNS / "fault_mode.json"
POLICY_CONF = ROOT / "policies" / "fault_mode.conf"
REPORT_FILE = RUNS / "fault_window_report.json"

KEEP = "keep"   # 挂住不灭
PULSE = "pulse"  # 只露当拍
MODES = (KEEP, PULSE)
MODE_CODE = {KEEP: 1, PULSE: 0}
CODE_MODE = {1: KEEP, 0: PULSE}
MODE_LABEL = {KEEP: "挂住不灭", PULSE: "只露当拍"}
OPPOSITE = {KEEP: PULSE, PULSE: KEEP}
DEFAULT_MODE = KEEP

# 拍向量：(fault_pulse, clear)。seqid 顺序必须与 tb_fault_window.v 一致。
# 0 全程无故障对照；1 连续两拍触发；2 单次后长时间干净（同一份触发后紧跟干净样本）；
# 3 清除后维持干净；4 清除后马上再度触发；5 清除与故障同拍（清除优先的边例）。
SEQUENCES: list[dict[str, Any]] = [
    {
        "key": "clean",
        "title": "全程无故障对照",
        "vectors": [(0, 0)] * 8,
        "must_off": True,
    },
    {
        "key": "two_fault",
        "title": "连续两拍触发故障",
        "vectors": [(0, 0), (1, 0), (1, 0), (0, 0), (0, 0), (0, 0)],
        # 翻转观察点：两连触发后的第一个干净拍（cyc=3）
        "flip_observe": 3,
    },
    {
        "key": "one_long_clean",
        "title": "单次故障后长时间保持干净",
        "vectors": [(0, 0), (1, 0)] + [(0, 0)] * 6,
        # 翻转观察点：单次触发后紧跟的第一个干净拍（cyc=2），也是题面共享样本
        "flip_observe": 2,
        "shared_sample": True,
    },
    {
        "key": "clear_hold",
        "title": "执行清除后维持干净",
        "vectors": [(1, 0), (1, 0), (0, 1), (0, 0), (0, 0), (0, 0)],
    },
    {
        "key": "clear_retrigger",
        "title": "执行清除后马上再度触发故障",
        "vectors": [(1, 0), (0, 1), (1, 0), (0, 0), (0, 0), (0, 0)],
    },
    {
        "key": "clear_same_cycle",
        "title": "清除与故障同拍（清除优先）",
        "vectors": [(1, 0), (1, 1), (0, 0)],
    },
]
SEQ_BY_ID = {i: s for i, s in enumerate(SEQUENCES)}
SEQ_BY_KEY = {s["key"]: s for s in SEQUENCES}

# 邻路双钩隔离取样：(A_fault,A_clear, B_fault,B_clear)，顺序与 TB 一致。
# 期望窗口由 golden_neighbor 按各自口径独立计算。
NEIGHBOR_STEPS: list[tuple[int, int, int, int]] = [
    (1, 0, 0, 0),  # 甲路触发，乙路全程干净
    (0, 0, 0, 0),
    (0, 0, 0, 0),
    (0, 0, 0, 0),
    (0, 0, 0, 0),
    (0, 1, 1, 0),  # 甲清除 / 乙触发同拍
    (0, 0, 0, 0),  # 双路都干净：各走各的保持口径
    (1, 0, 0, 1),  # 甲再触发 / 乙清除同拍
    (0, 0, 0, 0),  # 双路干净：状态互不串改
]

_TRACE_RE = re.compile(
    r"FAULT_TRACE\s+mode=(?P<mode>[01])\s+seq=(?P<seq>\d+)\s+cyc=(?P<cyc>\d+)\s+"
    r"fp=(?P<fp>[01])\s+clr=(?P<clr>[01])\s+sticky=(?P<sticky>[01])\s+expect=(?P<expect>[01])"
)
_NEIGH_RE = re.compile(
    r"FAULT_NEIGHBOR\s+mode=(?P<mode>[01])\s+"
    r"a_fp=(?P<af>[01])\s+a_clr=(?P<ac>[01])\s+sa=(?P<sa>[01])\s+ea=(?P<ea>[01])\s+"
    r"b_fp=(?P<bf>[01])\s+b_clr=(?P<bc>[01])\s+sb=(?P<sb>[01])\s+eb=(?P<eb>[01])"
)


def golden_window(mode: str, vectors: list[tuple[int, int]]) -> list[int]:
    """按故障钩口径计算逐拍可见窗口（与 rtl/fault_sticky.v 同语义）。"""
    held = 0
    out: list[int] = []
    for fp, clr in vectors:
        if clr:
            held = 0
            cur = 0
        elif mode == KEEP:
            if fp:
                held = 1
            cur = held
        else:  # pulse：只露当拍
            cur = fp
        out.append(cur)
    return out


def golden_neighbor(mode: str) -> tuple[list[int], list[int]]:
    """两条邻路故障钩各自的期望窗口。"""
    a_vec = [(af, ac) for af, ac, _bf, _bc in NEIGHBOR_STEPS]
    b_vec = [(bf, bc) for _af, _ac, bf, bc in NEIGHBOR_STEPS]
    return golden_window(mode, a_vec), golden_window(mode, b_vec)


def resolve_mode(explicit: str | None = None) -> str:
    """口径解析顺序：显式参数 > 环境变量 > 落盘选择 > policies 配置 > 默认 keep。"""
    if explicit in MODES:
        return explicit
    env = os.environ.get("FAULT_HOLD_MODE", "").strip().lower()
    if env in MODES:
        return env
    if MODE_FILE.exists():
        try:
            data = json.loads(MODE_FILE.read_text(encoding="utf-8"))
            if data.get("mode") in MODES:
                return str(data["mode"])
        except (json.JSONDecodeError, OSError):
            pass
    if POLICY_CONF.exists():
        for line in POLICY_CONF.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("mode="):
                val = line.split("=", 1)[1].strip().lower()
                if val in MODES:
                    return val
    return DEFAULT_MODE


def persist_mode(mode: str) -> None:
    """把口径选择落到挂载卷与 policies 配置，冷启动后仍是同一套口径。"""
    if mode not in MODES:
        raise ValueError(f"unknown fault mode: {mode!r}")
    RUNS.mkdir(parents=True, exist_ok=True)
    MODE_FILE.write_text(
        json.dumps(
            {
                "mode": mode,
                "label": MODE_LABEL[mode],
                "keep_means": "故障成立后持续可见，直到明确清除",
                "pulse_means": "仅故障成立当拍可见，下一干净拍即灭",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    POLICY_CONF.parent.mkdir(parents=True, exist_ok=True)
    POLICY_CONF.write_text(
        "# 故障提示可见性口径（冷启动后仍按此口径复现）\n"
        "# keep  = 挂住不灭：故障一旦成立，提示保持到收到明确清除\n"
        "# pulse = 只露当拍：仅故障成立那一拍可见，紧随的干净拍立即熄灭\n"
        f"mode={mode}\n",
        encoding="utf-8",
    )


def _log_path(mode: str) -> Path:
    return RUNS / f"fault_{mode}.log"


def parse_mode_log(mode: str) -> dict[str, Any]:
    """解析一份 fault_<mode>.log，把仿真轨迹与黄金模型逐拍对账。"""
    path = _log_path(mode)
    result: dict[str, Any] = {
        "mode": mode,
        "label": MODE_LABEL[mode],
        "log": str(path.relative_to(ROOT)) if path.exists() else None,
        "ran": path.exists(),
        "tb_pass": False,
        "cases": [],
        "neighbor": [],
        "all_match": False,
    }
    if not path.exists():
        return result
    text = path.read_text(encoding="utf-8", errors="replace")
    result["tb_pass"] = "TB_PASS" in text and "TB_FAIL" not in text
    traces: dict[int, dict[int, tuple[int, int, int, int]]] = {}
    for m in _TRACE_RE.finditer(text):
        if CODE_MODE.get(int(m["mode"])) != mode:
            continue
        seq = int(m["seq"])
        cyc = int(m["cyc"])
        # 每行一个 (sticky, TB 自算 expect, fp, clr)
        traces.setdefault(seq, {})[cyc] = (
            int(m["sticky"]), int(m["expect"]), int(m["fp"]), int(m["clr"])
        )

    all_match = result["tb_pass"]
    for seq_id, spec in enumerate(SEQUENCES):
        obs: list[int] = []
        trace = traces.get(seq_id, {})
        vectors = spec["vectors"]
        expected = golden_window(mode, vectors)
        match = True
        for cyc in range(len(vectors)):
            row = trace.get(cyc)
            if row is None:
                match = False
                obs.append(-1)
                continue
            sticky, tb_expect, _fp, _clr = row
            obs.append(sticky)
            if sticky != expected[cyc] or tb_expect != expected[cyc]:
                match = False
        all_match = all_match and match
        result["cases"].append(
            {
                "key": spec["key"],
                "title": spec["title"],
                "vectors": [list(v) for v in vectors],
                "expected": expected,
                "observed": obs,
                "match": match,
                "flip_observe": spec.get("flip_observe"),
                "shared_sample": bool(spec.get("shared_sample")),
            }
        )

    # 邻路双钩隔离对账
    a_exp, b_exp = golden_neighbor(mode)
    neigh_rows: list[dict[str, Any]] = []
    neigh_ok = True
    for m in _NEIGH_RE.finditer(text):
        if CODE_MODE.get(int(m["mode"])) != mode:
            continue
        step = len(neigh_rows)
        sa, ea = int(m["sa"]), int(m["ea"])
        sb, eb = int(m["sb"]), int(m["eb"])
        row_ok = sa == a_exp[step] and ea == a_exp[step] and sb == b_exp[step] and eb == b_exp[step]
        neigh_ok = neigh_ok and row_ok
        neigh_rows.append(
            {
                "step": step,
                "a": {"fp": int(m["af"]), "clr": int(m["ac"]), "observed": sa, "expected": a_exp[step]},
                "b": {"fp": int(m["bf"]), "clr": int(m["bc"]), "observed": sb, "expected": b_exp[step]},
                "match": row_ok,
            }
        )
    # 只有日志里确实出现邻路轨迹时才要求全对
    if neigh_rows:
        # 按 step 去重（正常每步一行）
        result["neighbor"] = neigh_rows
        all_match = all_match and neigh_ok and len(neigh_rows) == len(NEIGHBOR_STEPS)
    result["all_match"] = bool(all_match)
    return result


def build_report(modes: tuple[str, ...] | list[str] | None = None) -> dict[str, Any]:
    """汇总已有日志，计算双口径对调结论并落盘 JSON 报告。"""
    if modes is None:
        modes = [m for m in MODES if _log_path(m).exists()]
    else:
        modes = [m for m in modes if m in MODES and _log_path(m).exists()]
    mode_data = {m: parse_mode_log(m) for m in modes}

    contrast: dict[str, Any] = {"available": False}
    if KEEP in mode_data and PULSE in mode_data:
        kcases = {c["key"]: c for c in mode_data[KEEP]["cases"]}
        pcases = {c["key"]: c for c in mode_data[PULSE]["cases"]}

        def lit(case: dict[str, Any], cyc: int) -> bool:
            return bool(case["observed"][cyc] == 1 and case["expected"][cyc] == 1)

        flip_groups = []
        flip_all = True
        for key in ("two_fault", "one_long_clean"):
            kc, pc = kcases.get(key), pcases.get(key)
            if not kc or not pc:
                flip_all = False
                continue
            cyc = int(kc["flip_observe"])
            k_lit = lit(kc, cyc)
            p_lit = lit(pc, cyc)
            flips = k_lit != p_lit and kc["match"] and pc["match"]
            flip_all = flip_all and flips
            flip_groups.append(
                {
                    "key": key,
                    "title": SEQ_BY_KEY[key]["title"],
                    "observe_cycle": cyc,
                    "keep_conclusion": "仍挂亮" if k_lit else "已熄灭",
                    "pulse_conclusion": "已熄灭" if not p_lit else "仍挂亮",
                    "keep_lit": k_lit,
                    "pulse_lit": p_lit,
                    "conclusions_flip": flips,
                }
            )

        shared_key = "one_long_clean"
        sc = int(SEQ_BY_KEY[shared_key]["flip_observe"])
        keep_clean = kcases[shared_key]["observed"][sc]
        pulse_clean = pcases[shared_key]["observed"][sc]
        clean_off = {
            m: all(v == 0 for v in mode_data[m]["cases"][0]["observed"])
            for m in MODES
            if m in mode_data
        }
        neighbor_isolated = all(
            mode_data[m]["all_match"] and all(r["match"] for r in mode_data[m]["neighbor"])
            for m in mode_data
        ) and bool(mode_data[KEEP]["neighbor"] and mode_data[PULSE]["neighbor"])
        contrast = {
            "available": True,
            "sample": "触发一次故障后紧跟干净拍（单次故障后长干净样本）",
            "first_clean_cycle": sc,
            "keep_at_clean": keep_clean,
            "pulse_at_clean": pulse_clean,
            "opposite": keep_clean != pulse_clean,
            "flip_groups": flip_groups,
            "flip_all": flip_all,
            "clean_control_off": clean_off,
            "clean_control_ok": all(clean_off.values()) if clean_off else False,
            "neighbor_isolated": neighbor_isolated,
        }

    current = resolve_mode()
    ok = bool(mode_data) and all(d["all_match"] for d in mode_data.values())
    if contrast.get("available"):
        ok = ok and bool(contrast["opposite"] and contrast["flip_all"]
                         and contrast["clean_control_ok"] and contrast["neighbor_isolated"])
    report = {
        "current_mode": current,
        "current_label": MODE_LABEL[current],
        "modes": mode_data,
        "contrast": contrast,
        "ok": ok,
        "required_sequences": [s["key"] for s in SEQUENCES],
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def load_report() -> dict[str, Any] | None:
    if not REPORT_FILE.exists():
        return None
    try:
        return json.loads(REPORT_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def short_lines(report: dict[str, Any]) -> list[str]:
    mode = report.get("current_mode", DEFAULT_MODE)
    lines = [f"当前故障口径：{MODE_LABEL.get(mode, mode)}（{mode}），冷启动沿用同一口径"]
    for m, d in report.get("modes", {}).items():
        n = len(d.get("cases", []))
        state = "五段时序+对照窗口全对上" if d.get("all_match") else "窗口存在脱节"
        lines.append(f"{MODE_LABEL.get(m, m)}：{n} 组时序逐拍核对，{state}")
    c = report.get("contrast") or {}
    if c.get("available"):
        lines.append(
            f"同一样本紧跟干净拍：挂住口径={c['keep_at_clean']}（亮），"
            f"只露口径={c['pulse_at_clean']}（灭），表现相反={c['opposite']}"
        )
        for g in c.get("flip_groups", []):
            lines.append(
                f"对调核验·{g['title']}：挂住→{g['keep_conclusion']}，"
                f"只露→{g['pulse_conclusion']}，结论对调={g['conclusions_flip']}"
            )
        lines.append(f"无故障对照全程熄灭={c.get('clean_control_ok')}；邻路双钩隔离={c.get('neighbor_isolated')}")
    return lines


def _main(argv: list[str]) -> int:
    if argv and argv[0] == "--current-mode":
        print(resolve_mode(argv[1] if len(argv) > 1 else None))
        return 0
    if argv and argv[0] == "persist":
        persist_mode(argv[1])
        print(f"FAULT_MODE_PERSISTED mode={argv[1]}")
        return 0
    if argv and argv[0] == "verify":
        raw = argv[1] if len(argv) > 1 else ",".join(MODES)
        modes = [m.strip() for m in raw.split(",") if m.strip() in MODES]
        report = build_report(modes)
        for ln in short_lines(report):
            print(ln)
        if report["ok"]:
            print("FAULT_WINDOW_PASS")
            return 0
        print("FAULT_WINDOW_FAIL")
        return 1
    print("usage: python -m harness.fault_window [--current-mode] [persist keep|pulse] "
          "[verify keep|pulse|keep,pulse]")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
