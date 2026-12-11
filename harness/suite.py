from __future__ import annotations

import subprocess
from pathlib import Path

from harness import duty_table, dual_slot, fault_window, synth_parse, wave_parse

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "data" / "runs"


def _run(script: str, args: list[str] | None = None) -> tuple[bool, str]:
    path = ROOT / "scripts" / script
    RUNS.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["sh", str(path), *(args or [])],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=240,
    )
    text = ((proc.stdout or "") + chr(10) + (proc.stderr or "")).strip()
    return proc.returncode == 0, text


_NOISE = (
    "TB_PASS",
    "TB_FAIL",
    "SIM_PASS",
    "SIM_FAIL",
    "SYNTH_PASS",
    "CONJ_PASS",
    "HOOKS_PASS",
    "FAULT_WINDOW_PASS",
    "FAULT_SCRIPT_PASS",
    "FAULT_MODE_PASS",
    "FAULT_SEQ_DONE",
    "FAULT_TRACE",
    "FAULT_NEIGHBOR",
    "FAULT_SYNTH_PASS",
    "Yosys",
    "End of script",
    "Time spent",
    "Logfile hash",
    "CPU:",
    "MEM:",
    "$ne",
    "$not",
    "$reduce",
    "$sub",
    "opt_merge",
    "opt_expr",
    "Number of ",
    "Executing ",
    "Printing ",
    "Removed ",
    "Wire ",
    "Module ",
    "Dumping ",
    "Generating ",
)


def _clean_lines(log: str, fallback: list[str]) -> list[str]:
    """只留可读短句；丢掉仿真/综合工具原文与结构包痕迹。"""
    out: list[str] = []
    for ln in (log or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s[0] in "{[":
            continue
        if s.startswith("     $") or s.startswith("$"):
            continue
        if any(tok in s for tok in _NOISE):
            continue
        if "=" in s and any(k in s for k in ("period", "duty", "expect_")):
            # 设定行留给表格，不进正文行
            continue
        out.append(s)
    return out[-6:] if out else list(fallback)


def catalog_view() -> dict:
    names = (ROOT / "data" / "fixtures" / "scenario_names.txt").read_text(
        encoding="utf-8"
    ).splitlines()
    return {
        "title": "脉册开场",
        "summary": f"已装夹具 {len(names)} 套，覆盖占空、死区、中途改册、双路与合装",
        "lines": [
            "本册主骨是周期占空与死区，不是片选移位，也不是起止位成帧。",
            "夹具只作现象样本；通关要仿真、综合晒单与页面对拍同时站住。",
        ],
        "table": {
            "headers": ["序号", "夹具"],
            "rows": [[str(i), n] for i, n in enumerate(names, 1)],
        },
        "ok": True,
    }


def period_view() -> dict:
    return {
        "title": "周期刻度",
        "summary": "一圈从零数到期末再回绕",
        "lines": [
            "周期长度决定高低轮换的一圈有多长。",
            "改周期听边由策略空桩决定，题面不点名路径。",
        ],
        "table": {
            "headers": ["刻度", "对外观感"],
            "rows": [["回绕", "期末回到起点"], ["使能", "关掉则停在原地"]],
        },
        "ok": True,
    }


def run_duty() -> dict:
    ok, log = _run("run_duty.sh")
    return {
        "title": "占空对照",
        "summary": "占空夹具已跑通" if ok else "占空对照未过",
        "lines": _clean_lines(
            log,
            ["高电平拍数已与设定对上"] if ok else ["占空高拍数未对上设定"],
        ),
        "table": {"headers": ["设定", "说明"], "rows": duty_table.duty_rows()},
        "ok": ok,
    }


def edges_view() -> dict:
    return {
        "title": "高低边沿",
        "summary": "高脚与低脚对外可核，死区时可同低",
        "lines": [
            "上升沿会记一记戳。",
            "死区空隙里高低可以同时安静。",
        ],
        "table": {
            "headers": ["边沿", "观感"],
            "rows": [["升高", "高脚亮起"], ["降低", "高脚落下"], ["空隙", "高低都安静"]],
        },
        "ok": True,
    }


def run_dead() -> dict:
    ok, log = _run("run_dead.sh")
    return {
        "title": "死区空隙",
        "summary": "死区夹具已跑通" if ok else "死区空隙未过",
        "lines": _clean_lines(
            log,
            ["高低同低的空隙拍数已核"] if ok else ["死区空隙拍数未核过"],
        ),
        "table": {"headers": ["设定", "说明"], "rows": duty_table.dead_rows()},
        "ok": ok,
    }


def run_mid() -> dict:
    ok, log = _run("run_mid.sh")
    return {
        "title": "中途改册",
        "summary": "中途改册激励已跑通" if ok else "中途改册未过",
        "lines": _clean_lines(
            log,
            ["中途改动已按激励走完一圈"] if ok else ["中途改册激励未过"],
        ),
        "ok": ok,
    }


def neighbor_view() -> dict:
    ok_n, log = _run("run_neighbor.sh")
    probe = dual_slot.probe_parallel()
    ok = ok_n and probe["ok"]
    frep = fault_window.load_report() or {}
    neigh_iso = bool((frep.get("contrast") or {}).get("neighbor_isolated"))
    lines = [
        f"甲路私有读：{' '.join(probe['a'])}",
        f"乙路私有读：{' '.join(probe['b'])}",
        f"双线程同步取样：{probe.get('barrier', '未齐拍')}，两路标记{'彼此隔离' if probe['ok'] else '发生串改'}",
        *_clean_lines(
            log,
            ["双路激励已分开核对"] if ok_n else ["双路激励未过"],
        ),
    ]
    if frep:
        lines.append(
            "故障台邻路双钩隔离：九拍独立取样"
            + ("全部对齐，邻路故障状态未被串改" if neigh_iso else "存在串改或窗口脱节")
        )
    return {
        "title": "双路旁听",
        "summary": probe["note"] if ok else "双路旁听未过",
        "lines": lines,
        "table": {
            "headers": ["项", "结果"],
            "rows": [
                ["激励", "通过" if ok_n else "失败"],
                ["私有读", "分开" if probe["ok"] else "串了"],
                ["双线程齐拍取样", "齐拍隔离" if probe.get("sync") and probe["ok"] else "未齐拍"],
                ["故障邻路不串改", "隔离" if neigh_iso else "未核"],
            ],
        },
        "ok": ok and (neigh_iso if frep else True),
        "detail": {"probe": probe, "fault_contrast": frep.get("contrast")},
    }


def batch_view() -> dict:
    ok, log = _run("run_batch.sh")
    return {
        "title": "合装名册",
        "summary": "合装基线已跑" if ok else "合装名册未过",
        "lines": _clean_lines(
            log,
            ["合装名册基线已齐"] if ok else ["合装名册基线未过"],
        ),
        "ok": ok,
    }


def wave_view() -> dict:
    ok, log = _run("run_sim.sh")
    # 故障相关波形巡检：按当前口径复现四段时序 + 对照，并做窗口对账
    fok, flog = _run("run_fault.sh")
    frep = fault_window.load_report() or {}
    f_ok = bool(fok and frep.get("ok"))
    lines = [
        *_clean_lines(
            log,
            ["基线高低轮换已能对上夹具"] if ok else ["基线波形巡检未过"],
        ),
    ]
    if frep:
        lines.extend(fault_window.short_lines(frep)[:3])
    else:
        lines.extend(_clean_lines(flog, ["故障时序波形尚未复现"]))
    summary = "基线波形与故障灯窗均已绿" if ok and f_ok else "波形巡检未过（基线或故障窗口）"
    return {
        "title": "波形巡检",
        "summary": summary,
        "lines": lines,
        "table": {
            "headers": ["序号", "夹具", "状态"],
            "rows": wave_parse.scenario_rows(),
        },
        "ok": ok and f_ok,
        "detail": {"fault": frep},
    }


def run_synth() -> dict:
    ok, log = _run("run_synth.sh")
    st = synth_parse.synth_status()
    clean = ok and not st["latch_hit"]
    return {
        "title": "综合晒单",
        "summary": "综合无锁存痕迹" if clean else "综合晒单未过或仍见锁存痕迹",
        "lines": st["lines"]
        or _clean_lines(
            log,
            ["综合晒单已干净"] if clean else ["综合晒单仍见异常"],
        ),
        "ok": clean,
    }


def run_suite() -> dict:
    ok_c, _log_c = _run("run_conj.sh")
    ok_h, _log_h = _run("run_hooks.sh")
    frep = fault_window.load_report() or {}
    f_ok = bool(frep.get("ok"))
    ok = ok_c and ok_h and f_ok
    f_mode = frep.get("current_mode", fault_window.resolve_mode())
    f_label = fault_window.MODE_LABEL.get(f_mode, f_mode)
    rows = [
        ["波形与综合合取", "通过" if ok_c else "失败"],
        ["中途与旁路钩子", "通过" if ok_h else "失败"],
        ["故障窗口与终局并读一致", "一致" if f_ok else "脱节/未核"],
        ["故障保持口径", f_label],
        ["波形条幅", wave_parse.sim_banner()],
    ]
    lines = [
        "波形与综合合取已齐" if ok_c else "波形与综合合取未齐",
        "中途、旁路与故障钩子已核" if ok_h else "中途与旁路钩子未核",
        f"故障提示可见窗按「{f_label}」逐拍对账：{'与终局并读判定一致' if f_ok else '与终局并读判定脱节'}",
        wave_parse.sim_banner(),
    ]
    if frep:
        lines.extend(fault_window.short_lines(frep)[:2])
    return {
        "title": "终局并读",
        "summary": "仿真、综合、故障窗口与钩子合取已过" if ok else "终局并读未齐",
        "lines": lines,
        "table": {"headers": ["项", "结果"], "rows": rows},
        "ok": ok,
        "detail": {"fault": frep},
    }


def fault_status_view() -> dict:
    """故障灯窗页首读：返回已落盘报告与当前口径（不触发仿真）。"""
    mode = fault_window.resolve_mode()
    rep = fault_window.load_report()
    if rep:
        ok = bool(rep.get("ok"))
        summary = f"当前口径「{fault_window.MODE_LABEL[mode]}」，五段时序与对照已有核验"
        lines = fault_window.short_lines(rep)
        return {
            "title": "故障灯窗",
            "summary": summary,
            "lines": lines,
            "table": {
                "headers": ["时序", "口径窗口（末拍观察）", "判定"],
                "rows": _fault_summary_rows(rep),
            },
            "ok": ok,
            "detail": {"current_mode": mode, "mode_label": fault_window.MODE_LABEL[mode], "report": rep},
        }
    return {
        "title": "故障灯窗",
        "summary": f"当前口径「{fault_window.MODE_LABEL[mode]}」，尚未复现四段时序",
        "lines": [
            "点「复现当前口径」跑四段时序+无故障对照与邻路隔离。",
            "点「双口径对拍」可在同一暗示样本上核验挂住与只露截然相反。",
        ],
        "detail": {"current_mode": mode, "mode_label": fault_window.MODE_LABEL[mode], "report": None},
    }


def _fault_summary_rows(rep: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    for m, d in rep.get("modes", {}).items():
        for case in d.get("cases", []):
            window = "→".join(str(x) for x in case.get("observed", []))
            rows.append([
                f"{fault_window.MODE_LABEL.get(m, m)}·{case['title']}",
                window,
                "逐拍一致" if case.get("match") else "脱节",
            ])
    c = rep.get("contrast") or {}
    if c.get("available"):
        for g in c.get("flip_groups", []):
            rows.append([
                f"对调·{g['title']}",
                f"挂住={g['keep_conclusion']} / 只露={g['pulse_conclusion']}",
                "结论对调" if g.get("conclusions_flip") else "未对调",
            ])
    return rows


def run_fault_view(mode: str | None = None) -> dict:
    """跑故障灯窗验收。mode: keep|pulse 切换并持久化；both 双口径对拍（不改当前选择）。"""
    target = (mode or "").strip().lower() or fault_window.resolve_mode()
    if target in (fault_window.KEEP, fault_window.PULSE):
        fault_window.persist_mode(target)
        ok, log = _run("run_fault.sh", [target])
    elif target == "both":
        ok, log = _run("run_fault.sh", ["both"])
    else:
        return {
            "title": "故障灯窗",
            "summary": f"未知口径：{mode!r}",
            "lines": ["可用口径：keep（挂住不灭）、pulse（只露当拍）、both（双口径对拍）"],
            "ok": False,
        }
    rep = fault_window.load_report() or {}
    view = fault_status_view()
    view["ok"] = bool(ok and rep.get("ok"))
    if target == "both":
        view["summary"] = "双口径对拍已复现：同一样本两种表现截然相反，两组结论已对调" if view["ok"] else "双口径对拍未过"
    else:
        view["summary"] = (
            f"已按「{fault_window.MODE_LABEL.get(target, target)}」复现四段时序并完成终局对账"
            if view["ok"]
            else f"「{target}」故障窗口验收未过"
        )
    view["lines"] = fault_window.short_lines(rep) or _clean_lines(log, ["故障时序已跑完"])
    view["detail"] = {
        "current_mode": fault_window.resolve_mode(),
        "mode_label": fault_window.MODE_LABEL.get(fault_window.resolve_mode(), ""),
        "requested": target,
        "script_ok": ok,
        "report": rep,
    }
    return view


def guide_view() -> dict:
    return {
        "title": "入门导读",
        "summary": "先看脉册夹具，再跑波形与综合，最后看终局并读",
        "lines": [
            "本观测面只给可读摘要和表格，不展示原始结构包。",
            "主骨是脉宽发生：周期、占空、死区；不要做成片选移位或起止位成帧。",
            "题面只写现象与合取终点，不点名空桩目录。",
        ],
        "ok": True,
    }
