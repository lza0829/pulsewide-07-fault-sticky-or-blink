#!/bin/sh
set -e
ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
"$ROOT/scripts/run_mid.sh"
"$ROOT/scripts/run_neighbor.sh"
# 故障粘灯钩：按当前持久化口径复现四段时序+对照+邻路隔离并与黄金模型对账
"$ROOT/scripts/run_fault.sh"
echo "HOOKS_PASS"
