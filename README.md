# 脉宽（pulsewide）

模块级可综合 Verilog · PWM 周期/占空/死区观测栈。

- 观测页 http://127.0.0.1:8300
- 控制面 http://127.0.0.1:13300
- `docker compose up -d --build`
- 页面只展示可读摘要与表格，不出现原始结构包。
- 底栏「故障灯窗」(`/fault`) 支持「挂住不灭 / 只露当拍」双口径切换与对拍；
  四段时序、无故障对照、邻路隔离、终局并读一致性与无锁存综合证据见 `FAULT_WINDOW.md`，
  一键复现：`scripts/run_fault.sh both`。
