`timescale 1ns/1ps
// 故障提示可见窗自检台：四段时序 + 无故障对照 + 邻路双钩隔离。
//
// 口径由编译宏 TB_FAULT_HOLD 选择（脚本 run_fault.sh 传入）：
//   -DTB_FAULT_HOLD=1  挂住不灭（keep，默认）
//   -DTB_FAULT_HOLD=0  只露当拍（pulse）
// 同一组向量在两种编译下各跑一遍；Python 侧 harness/fault_window.py 用独立
// 黄金模型解析 FAULT_TRACE 再对账，并判定两种口径在共享样本上截然相反。
`ifndef TB_FAULT_HOLD
`define TB_FAULT_HOLD 1
`endif

module tb_fault_window;
    localparam integer HOLD = `TB_FAULT_HOLD;

    reg clk = 0;
    reg rst_n = 0;
    reg fault_pulse = 0;
    reg clear_fault = 0;
    wire sticky;

    // 邻路两条私有故障钩（与顶层故障钩同构但激励完全独立）
    reg fa = 0, ca = 0, fb = 0, cb = 0;
    wire sa, sb;

    integer errors = 0;
    integer i;

    always #5 clk = ~clk;

    pwm_top #(.FAULT_HOLD(HOLD)) dut (
        .clk(clk), .rst_n(rst_n), .enable(1'b1),
        .load_pulse(1'b1), .period_cfg(8'd16), .duty_cfg(8'd6), .dead_cfg(4'd1),
        .fault_pulse(fault_pulse), .clear_fault(clear_fault),
        .pwm_p(), .pwm_n(), .count_out(), .wrap_out(),
        .rise_count(), .sticky(sticky), .a_seen(), .b_seen(),
        .accepted_id(), .batch_reject()
    );

    fault_sticky #(.FAULT_HOLD(HOLD)) hook_a (
        .clk(clk), .rst_n(rst_n), .fault_pulse(fa), .clear(ca), .sticky(sa)
    );
    fault_sticky #(.FAULT_HOLD(HOLD)) hook_b (
        .clk(clk), .rst_n(rst_n), .fault_pulse(fb), .clear(cb), .sticky(sb)
    );

    // 主时序向量表：每个打包项 {fp, clr}，与 harness/fault_window.py SEQUENCES 同序。
    // seq0 干净对照(8) seq1 两连触发(6) seq2 单次后长干净(8)
    // seq3 清除后保持干净(6) seq4 清除后即再触发(6) seq5 清除故障同拍(3)
    reg [1:0] vec [0:15];

    // 邻路隔离取样向量：每项 {af, ac, bf, bc}，与 NEIGHBOR_STEPS 同序（9 拍）。
    reg [3:0] nvec [0:8];

    // 驱动一拍并在时钟沿后采样，逐拍打印可见窗轨迹
    task automatic step;
        input integer sid;
        input integer cyc;
        input fp;
        input clr;
        input integer exp;
        begin
            @(negedge clk);
            fault_pulse = fp;
            clear_fault = clr;
            @(posedge clk);
            #2;
            $display("FAULT_TRACE mode=%0d seq=%0d cyc=%0d fp=%0b clr=%0b sticky=%0b expect=%0b",
                     HOLD, sid, cyc, fp, clr, sticky, exp);
            if (sticky !== exp[0]) begin
                errors = errors + 1;
                $display("FAULT_MISMATCH mode=%0d seq=%0d cyc=%0d got=%0b expect=%0d",
                         HOLD, sid, cyc, sticky, exp);
            end
        end
    endtask

    // 按当前口径的同一状态机计算期望窗口（Verilog 侧独立 oracle）
    task automatic run_seq;
        input integer sid;
        input integer len;
        integer k;
        integer held;
        integer exp;
        reg fp;
        reg clr;
        begin
            held = 0;
            for (k = 0; k < len; k = k + 1) begin
                fp = vec[k][1];
                clr = vec[k][0];
                if (clr)
                    held = 0;
                else if (HOLD == 1 && fp)
                    held = 1;
                if (HOLD == 1)
                    exp = held;
                else
                    exp = clr ? 1'b0 : fp;
                step(sid, k, fp, clr, exp);
            end
            $display("FAULT_SEQ_DONE mode=%0d seq=%0d len=%0d", HOLD, sid, len);
        end
    endtask

    // 每段时序都是独立样本：段间施加冷复位，把故障钩与邻路钩清回熄灭态，
    // 避免上一段的挂住状态串到下一段的期望窗口。
    task automatic apply_reset;
        begin
            rst_n = 1'b0;
            fault_pulse = 1'b0;
            clear_fault = 1'b0;
            fa = 1'b0; ca = 1'b0; fb = 1'b0; cb = 1'b0;
            repeat (2) @(posedge clk);
            #1;
            rst_n = 1'b1;
            @(posedge clk);
            @(negedge clk);
        end
    endtask

    task automatic nstep;
        input integer stepid;
        input af;
        input ac;
        input bf;
        input bc;
        input integer eas;
        input integer ebs;
        begin
            @(negedge clk);
            fa = af; ca = ac; fb = bf; cb = bc;
            @(posedge clk);
            #2;
            $display("FAULT_NEIGHBOR mode=%0d a_fp=%0b a_clr=%0b sa=%0b ea=%0d b_fp=%0b b_clr=%0b sb=%0b eb=%0d",
                     HOLD, af, ac, sa, eas, bf, bc, sb, ebs);
            if (sa !== eas[0]) begin
                errors = errors + 1;
                $display("FAULT_NEIGHBOR_MISMATCH_A mode=%0d step=%0d got=%0b expect=%0d",
                         HOLD, stepid, sa, eas);
            end
            if (sb !== ebs[0]) begin
                errors = errors + 1;
                $display("FAULT_NEIGHBOR_MISMATCH_B mode=%0d step=%0d got=%0b expect=%0d",
                         HOLD, stepid, sb, ebs);
            end
        end
    endtask

    initial begin
        $dumpfile("data/runs/fault_window.vcd");
        $dumpvars(0, tb_fault_window);

        // 每段时序都是独立样本：先冷复位再装载该段向量，段间互不携带挂住状态。
        // ---- seq0 全程无故障对照（8 拍）----
        apply_reset;
        vec[0]=2'b00; vec[1]=2'b00; vec[2]=2'b00; vec[3]=2'b00;
        vec[4]=2'b00; vec[5]=2'b00; vec[6]=2'b00; vec[7]=2'b00;
        run_seq(0, 8);

        // ---- seq1 连续两拍触发故障（6 拍）----
        apply_reset;
        vec[0]=2'b00; vec[1]=2'b10; vec[2]=2'b10;
        vec[3]=2'b00; vec[4]=2'b00; vec[5]=2'b00;
        run_seq(1, 6);

        // ---- seq2 单次故障后长时间干净（8 拍，题面共享样本）----
        apply_reset;
        vec[0]=2'b00; vec[1]=2'b10;
        vec[2]=2'b00; vec[3]=2'b00; vec[4]=2'b00;
        vec[5]=2'b00; vec[6]=2'b00; vec[7]=2'b00;
        run_seq(2, 8);

        // ---- seq3 清除后维持干净（6 拍）----
        apply_reset;
        vec[0]=2'b10; vec[1]=2'b10; vec[2]=2'b01;
        vec[3]=2'b00; vec[4]=2'b00; vec[5]=2'b00;
        run_seq(3, 6);

        // ---- seq4 清除后马上再度触发（6 拍）----
        apply_reset;
        vec[0]=2'b10; vec[1]=2'b01; vec[2]=2'b10;
        vec[3]=2'b00; vec[4]=2'b00; vec[5]=2'b00;
        run_seq(4, 6);

        // ---- seq5 清除与故障同拍（3 拍，清除优先）----
        apply_reset;
        vec[0]=2'b10; vec[1]=2'b11; vec[2]=2'b00;
        run_seq(5, 3);

        // ---- 邻路双钩隔离（9 拍）----
        apply_reset;
        nvec[0] = 4'b1000; // A 故障
        nvec[1] = 4'b0000;
        nvec[2] = 4'b0000;
        nvec[3] = 4'b0000;
        nvec[4] = 4'b0000;
        nvec[5] = 4'b0110; // A 清除 / B 故障
        nvec[6] = 4'b0000;
        nvec[7] = 4'b1001; // A 故障 / B 清除
        nvec[8] = 4'b0000;
        begin : neighbor_run
            integer k;
            integer ah;
            integer bh;
            integer ea;
            integer eb;
            reg af, ac, bf, bc;
            ah = 0; bh = 0;
            for (k = 0; k < 9; k = k + 1) begin
                af = nvec[k][3]; ac = nvec[k][2];
                bf = nvec[k][1]; bc = nvec[k][0];
                if (ac) ah = 0;
                else if (HOLD == 1 && af) ah = 1;
                ea = (HOLD == 1) ? ah : (ac ? 1'b0 : af);
                if (bc) bh = 0;
                else if (HOLD == 1 && bf) bh = 1;
                eb = (HOLD == 1) ? bh : (bc ? 1'b0 : bf);
                nstep(k, af, ac, bf, bc, ea, eb);
            end
        end

        if (errors == 0) begin
            $display("FAULT_MODE_PASS mode=%0d hold_code=%0d sequences=6 neighbor_steps=9",
                     HOLD, HOLD);
            $display("TB_PASS fault_window mode=%0d hold_code=%0d", HOLD, HOLD);
        end else begin
            $display("FAULT_MODE_FAIL mode=%0d errors=%0d", HOLD, errors);
            $display("TB_FAIL fault_window mode=%0d errors=%0d", HOLD, errors);
        end
        $finish;
    end
endmodule
