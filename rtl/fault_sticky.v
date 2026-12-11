// 故障粘灯钩：故障提示可见窗口的唯一硬件出处。
//
// FAULT_HOLD 选择故障提示的保持口径（同一组故障激励下两种口径的窗口必须截然相反）：
//   1（默认）挂住不灭：故障条件一旦成立，sticky 置 1 并持续保持，
//                     后续各拍即使恢复干净也不自行熄灭，只有 clear 明确清除或冷复位才灭。
//   0      只露当拍：sticky 逐拍跟随 fault_pulse，故障仅在成立那一拍可见，
//                     紧随其后的干净拍立刻熄灭；clear 同拍时清除优先。
//
// 两种口径都写成带复位的时序寄存器（完整赋值），综合只推出触发器，不产生锁存器。
module fault_sticky #(
    parameter integer FAULT_HOLD = 1
) (
    input  wire clk,
    input  wire rst_n,
    input  wire fault_pulse,
    input  wire clear,
    output reg  sticky
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sticky <= 1'b0;                 // 冷启动 / 复位：故障提示维持熄灭
        end else if (clear) begin
            sticky <= 1'b0;                 // 明确清除指令：两种口径都立即熄灭
        end else if (FAULT_HOLD == 1) begin
            if (fault_pulse)
                sticky <= 1'b1;             // 挂住：无故障且无清除时保持原值
        end else begin
            sticky <= fault_pulse;          // 只露当拍：窗口与故障成立拍同宽
        end
    end
endmodule
