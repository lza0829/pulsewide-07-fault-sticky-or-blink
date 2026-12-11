# 故障灯窗 · 可见保持口径与验收证据

本文件说明「故障条件触发一次后，页面故障提示究竟挂住还是只露当拍」的
双口径实现、四段时序核验、邻路隔离，以及与终局并读的合取关系。

## 1. 两种保持口径（同一组激励，表现截然相反）

口径是故障粘灯钩 `rtl/fault_sticky.v` 的参数 `FAULT_HOLD`，顶层
`rtl/pwm_top.v` 透传；自检台 `tb/tb_fault_window.v` 用编译宏
`TB_FAULT_HOLD` 选择：

| 口径 | 取值 | 行为 | 冷启动/复位 | 明确清除 `clear` |
| --- | --- | --- | --- | --- |
| 挂住不灭 `keep` | `FAULT_HOLD=1`（默认） | 故障一旦成立，`sticky` 置 1 并保持；后续干净拍不自行熄灭 | 熄灭 | 立即熄灭，之后无故障则保持灭 |
| 只露当拍 `pulse` | `FAULT_HOLD=0` | `sticky` 逐拍跟随 `fault_pulse`；故障仅成立当拍可见，下一干净拍立刻灭 | 熄灭 | 同拍清除优先，输出灭 |

两种实现都是带异步复位的时序寄存器（`always @(posedge clk ...)` 完整赋值），
Yosys 综合结果为 `$adff` + `$mux`，不产生 `$_DLATCH` 锁存单元。

口径选择持久化在两处（均在 docker-compose 挂载卷内，冷启动/重建容器后沿用）：

- `data/runs/fault_mode.json`（控制面写入）
- `policies/fault_mode.conf`（`mode=keep|pulse`，人可读配置）

解析顺序：显式参数 > 环境变量 `FAULT_HOLD_MODE` > `data/runs/fault_mode.json`
> `policies/fault_mode.conf` > 默认 `keep`。

页面「故障灯窗」（导航 `/fault`，菜单名白话，不含缩写）提供：
复现当前口径、调换到对面并复现、双口径对拍三个动作；后端为
`GET/POST /api/fault`（POST body `{"mode":"keep|pulse|both"}`）。

## 2. 四段时序 + 无故障对照（逐拍可核验）

向量的唯一事实源是 `harness/fault_window.py` 的 `SEQUENCES`，
Verilog 台内向量表与之同序；Python 黄金模型独立重算期望窗口，
解析日志中的 `FAULT_TRACE` 逐拍对账，双方不一致即验收失败。

| seq | 时序 | 向量 `(fault,clear)` | keep 窗口 | pulse 窗口 |
| --- | --- | --- | --- | --- |
| 0 | 全程无故障对照（8 拍） | 全 `(0,0)` | `00000000` | `00000000` |
| 1 | 连续两拍触发故障 | `00,10,10,00,00,00` | `011111` | `011000` |
| 2 | 单次故障后长时间干净（题面共享样本） | `00,10,`+6×`00` | `01111111` | `01000000` |
| 3 | 执行清除后维持干净 | `10,10,01,00,00,00` | `110000` | `110000` |
| 4 | 清除后马上再度触发 | `10,01,10,00,00,00` | `101111` | `101000` |
| 5 | 清除与故障同拍（边例，清除优先） | `10,11,00` | `100` | `100` |

每段时序之间 TB 施加冷复位，保证各样本独立、不携带上一段的挂住状态。

**对调判据**：在同一份「触发一次后紧跟干净拍」样本（seq2 第 2 拍，
以及 seq1 两连触发后的第一个干净拍）上，keep 观察到亮（`1`）、
pulse 观察到灭（`0`），两者必须相反；切换口径后 seq1/seq2 两组的
挂住/熄灭结论必须对调。报告 `data/runs/fault_window_report.json`
的 `contrast.flip_groups` 给出机器判定。

## 3. 邻路隔离

- 故障台内例化两条与顶层同构但激励完全独立的 `fault_sticky`（甲/乙钩），
  9 拍交叉激励（甲触发时乙干净、甲清除与乙触发同拍、甲再触发与乙清除同拍），
  逐拍打印 `FAULT_NEIGHBOR` 并由 TB 与 Python 双重核对，一路状态绝不随另一路变化。
- `tb/tb_neighbor_dual.v` 升级为真自检：47 次对齐检查确认 `a_seen/b_seen`
  分别是 `pwm_p/pwm_n` 的一拍私有寄存采样、不互换；在 PWM 跑动中插入
  故障置位/挂住/清除序列，对齐检查不断、`sticky` 窗口正确。
- 双路旁听页的 `harness/dual_slot.py` 用 `threading.Barrier(2)`
  让两个取样线程齐拍后分别读 `slot_a_line/marks.txt` 与
  `slot_b_line/marks.txt`，并校验无对方前缀别名；页面与
  `/api/neighbor` 同时给出「齐拍隔离」结论。

## 4. 验收合取（两处硬性结果同时成立）

1. **可见窗口与终局并读一致**：`scripts/run_fault.sh` 产出
   `data/runs/fault_<mode>.log` 与 `fault_window_report.json`；
   `harness/suite.run_suite()`（页面「终局并读」`/api/suite`）
   把故障窗口报告 `ok` 作为合取项，并在表格列出
   「故障窗口与终局并读一致 / 故障保持口径」。
   「占空对照」(`/api/duty`) 与「高低边沿」(`/api/edges`)
   只陈述各自的占空/边沿事实，不包含任何故障保持说法，
   不会另编相左的通过结论。
2. **波形巡检过关 + 综合无锁存痕迹**：
   - `/api/wave` 在原基线波形之外合取运行 `run_fault.sh`；
   - `scripts/run_conj.sh`（基线波形 + 全顶层 Yosys 综合，
     `data/runs/synth.log` 扫描 `$_DLATCH/$dlatch/inferred latch`）保持 `CONJ_PASS`；
   - `run_fault.sh` 还对两种口径的故障钩各做一次 Yosys 综合锁存扫描
     （`data/runs/fault_synth_keep.log`、`fault_synth_pulse.log`），
     均为 `FAULT_SYNTH_PASS no_latch_markers`；
   - 「综合晒单」`/api/synth` 经 `synth_parse` 判定无锁存痕迹。

## 5. 复现命令

```sh
# 两种口径各跑四段时序+对照+邻路隔离，并自动做对调/隔离判定
scripts/run_fault.sh both

# 只按某一口径复现（显式切换验证）
scripts/run_fault.sh keep
scripts/run_fault.sh pulse

# 不带头参数：按持久化口径复现（模拟冷启动后再查）
scripts/run_fault.sh

# 终局并读（波形+综合+中途+旁路+故障钩合取）
scripts/run_conj.sh && scripts/run_hooks.sh

# 纯 Python 回归（黄金模型/对调/持久化/日志对账/双线程探针）
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

预期终态：`FAULT_WINDOW_PASS`、`FAULT_SCRIPT_PASS`、`CONJ_PASS`、
`HOOKS_PASS`、`BATCH_PASS`，12 项 unittest 全绿，
报告中 `contrast.opposite=true`、`contrast.flip_all=true`、
`clean_control_ok=true`、`neighbor_isolated=true`、`ok=true`。

## 6. 运行栈

- 观测页 http://127.0.0.1:8300 （新增「故障灯窗」导航页）
- 控制面 http://127.0.0.1:13300 （`/api/fault`、`/api/suite` 等）
- `docker compose up -d --build` 后，API 镜像内自带 iverilog/yosys，
  `data/runs`、`rtl`、`tb`、`scripts`、`harness`、`policies` 均为挂载卷。
