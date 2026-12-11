#!/bin/sh
# 故障提示可见窗验收脚本。
# 用法：
#   scripts/run_fault.sh keep    # 挂住不灭：四段时序+对照+邻路隔离，逐拍核对
#   scripts/run_fault.sh pulse   # 只露当拍：同一组向量换口径重跑
#   scripts/run_fault.sh both    # 两种口径各跑一遍，并由 Python 黄金模型判定对调
#   scripts/run_fault.sh         # 不带参数：按已持久化的当前口径（冷启动同一口径）
# 退出码非 0 即验收失败：TB 自检失败、Python 窗口对账脱节、或故障钩综合出锁存痕迹。
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/data/runs"
mkdir -p "$OUT"
cd "$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

RTL="rtl/period_counter.v rtl/duty_compare.v rtl/deadtime_insert.v rtl/edge_stamp.v rtl/mid_reload.v rtl/dual_channel.v rtl/fault_sticky.v rtl/batch_pack.v rtl/pwm_shaper.v rtl/pwm_top.v"

ARG="${1:-}"
if [ -z "$ARG" ]; then
    MODE="$(python3 -m harness.fault_window --current-mode)"
else
    MODE="$ARG"
fi

case "$MODE" in
    keep)  RUNS_MODE="keep" ;;
    pulse) RUNS_MODE="pulse" ;;
    both)  RUNS_MODE="both" ;;
    *) echo "run_fault: 未知口径 '$MODE'（可用 keep|pulse|both）"; exit 2 ;;
esac

run_one () {
    m="$1"
    h="$2"
    echo "=== 故障灯窗仿真 mode=$m hold_code=$h ==="
    iverilog -g2012 -I rtl -DTB_FAULT_HOLD="$h" -o "$OUT/fault_$m.vvp" $RTL tb/tb_fault_window.v
    vvp "$OUT/fault_$m.vvp" 2>&1 | tee "$OUT/fault_$m.log"
    grep -q "TB_PASS" "$OUT/fault_$m.log"
    cp -f "$OUT/fault_window.vcd" "$OUT/fault_$m.vcd" 2>/dev/null || true

    echo "=== 故障粘灯钩综合锁存扫描 mode=$m ==="
    yosys -Q -p "
      read_verilog -I rtl rtl/fault_sticky.v
      chparam -set FAULT_HOLD $h fault_sticky
      hierarchy -check -top fault_sticky
      proc; opt; fsm; opt; memory; opt
      check -assert
      stat
    " > "$OUT/fault_synth_$m.log" 2>&1
    if grep -E '\$_DLATCH|\$dlatch|inferred latch|latches were inferred' "$OUT/fault_synth_$m.log" >/dev/null 2>&1; then
        echo "FAULT_SYNTH_FAIL mode=$m latch_markers_present" | tee -a "$OUT/fault_synth_$m.log"
        exit 1
    fi
    echo "FAULT_SYNTH_PASS mode=$m no_latch_markers"
}

if [ "$RUNS_MODE" = "keep" ]; then
    run_one keep 1
elif [ "$RUNS_MODE" = "pulse" ]; then
    run_one pulse 0
else
    run_one keep 1
    run_one pulse 0
fi

# 独立黄金模型解析全部已存在的口径日志，逐拍对账并产出对调/隔离报告。
python3 -m harness.fault_window verify
echo "FAULT_SCRIPT_PASS mode=$MODE"
