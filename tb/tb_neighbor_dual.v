`timescale 1ns/1ps
// 双路旁听自检台：
//  1) 甲/乙旁路指示 a_seen/b_seen 分别是 pwm_p/pwm_n 的逐拍私有寄存采样，
//     全程满足一拍延迟对齐，且两路互不互换、不被故障路径串改；
//  2) 在 PWM 跑动中插入故障触发与清除（顶层默认 FAULT_HOLD=1 挂住口径），
//     核对 sticky 的挂住/清除窗口，同时 a/b 对齐检查一拍不断；
//  3) 无故障干净段 sticky 必须始终熄灭。
module tb_neighbor_dual;
    reg clk = 0;
    reg rst_n = 0;
    reg enable = 1'b1;
    reg load_pulse = 1'b1;
    reg fault_pulse = 1'b0;
    reg clear_fault = 1'b0;
    always #5 clk = ~clk;

    wire pwm_p, pwm_n, wrap_out, sticky, a_seen, b_seen, batch_reject;
    wire [7:0] count_out, rise_count;
    wire [3:0] accepted_id;

    pwm_top dut (
        .clk(clk), .rst_n(rst_n), .enable(enable),
        .load_pulse(load_pulse), .period_cfg(8'd12), .duty_cfg(8'd4), .dead_cfg(4'd1),
        .fault_pulse(fault_pulse), .clear_fault(clear_fault),
        .pwm_p(pwm_p), .pwm_n(pwm_n), .count_out(count_out), .wrap_out(wrap_out),
        .rise_count(rise_count), .sticky(sticky), .a_seen(a_seen), .b_seen(b_seen),
        .accepted_id(accepted_id), .batch_reject(batch_reject)
    );

    integer errors;
    integer align_checks;
    integer i;
    reg prev_pp;
    reg prev_pn;
    reg fheld;
    reg exp_sticky;

    // 每个时钟沿后采样：a_seen/b_seen 应等于上一拍的 pwm_p/pwm_n
    task automatic sample_align;
        begin
            @(posedge clk);
            #2;
            align_checks = align_checks + 1;
            if (a_seen !== prev_pp) begin
                errors = errors + 1;
                $display("NEIGHBOR_ALIGN_FAIL a_seen=%0b prev_pwm_p=%0b at check=%0d",
                         a_seen, prev_pp, align_checks);
            end
            if (b_seen !== prev_pn) begin
                errors = errors + 1;
                $display("NEIGHBOR_ALIGN_FAIL b_seen=%0b prev_pwm_n=%0b at check=%0d",
                         b_seen, prev_pn, align_checks);
            end
            // 两路私有采样不得互换
            if (a_seen === prev_pn && b_seen === prev_pp && (prev_pp !== prev_pn)) begin
                errors = errors + 1;
                $display("NEIGHBOR_CROSS_FAIL a/b swapped at check=%0d", align_checks);
            end
            prev_pp = pwm_p;
            prev_pn = pwm_n;
        end
    endtask

    initial begin
        errors = 0;
        align_checks = 0;
        fheld = 0;
        rst_n = 1'b0;
        #20 rst_n = 1'b1;

        //  settling：等 PWM 与旁路寄存器跑过复位态
        repeat (8) @(posedge clk);
        #2;
        prev_pp = pwm_p;
        prev_pn = pwm_n;

        // 第一段：30 拍全程无故障，sticky 必须保持熄灭，a/b 对齐
        for (i = 0; i < 30; i = i + 1) begin
            fault_pulse = 1'b0;
            clear_fault = 1'b0;
            sample_align;
            if (sticky !== 1'b0) begin
                errors = errors + 1;
                $display("NEIGHBOR_CLEAN_FAULT_LEAK sticky=%0b at clean check=%0d", sticky, i);
            end
        end

        // 第二段：连续两拍故障（keep 口径置位），随后两拍干净但灯须挂住
        // 驱动在 negedge 更新，保证沿前稳定
        @(negedge clk); fault_pulse = 1'b1; clear_fault = 1'b0;
        sample_align;
        fheld = 1;
        exp_sticky = fheld;
        if (sticky !== exp_sticky) begin errors = errors + 1; $display("NEIGHBOR_FAULT_SET_FAIL cyc1 sticky=%0b exp=%0b", sticky, exp_sticky); end

        @(negedge clk); fault_pulse = 1'b1; clear_fault = 1'b0;
        sample_align;
        if (sticky !== 1'b1) begin errors = errors + 1; $display("NEIGHBOR_FAULT_SET_FAIL cyc2 sticky=%0b", sticky); end

        @(negedge clk); fault_pulse = 1'b0; clear_fault = 1'b0; // 恢复干净，挂住不灭
        sample_align;
        if (sticky !== 1'b1) begin errors = errors + 1; $display("NEIGHBOR_KEEP_DROP_FAIL clean1 sticky=%0b", sticky); end

        @(negedge clk); fault_pulse = 1'b0; clear_fault = 1'b0;
        sample_align;
        if (sticky !== 1'b1) begin errors = errors + 1; $display("NEIGHBOR_KEEP_DROP_FAIL clean2 sticky=%0b", sticky); end

        // 第三段：明确清除，随后维持干净
        @(negedge clk); fault_pulse = 1'b0; clear_fault = 1'b1;
        sample_align;
        if (sticky !== 1'b0) begin errors = errors + 1; $display("NEIGHBOR_CLEAR_FAIL sticky=%0b", sticky); end

        @(negedge clk); clear_fault = 1'b0;
        for (i = 0; i < 12; i = i + 1) begin
            fault_pulse = 1'b0; clear_fault = 1'b0;
            sample_align;
            if (sticky !== 1'b0) begin errors = errors + 1; $display("NEIGHBOR_CLEAR_HOLD_FAIL check=%0d sticky=%0b", i, sticky); end
        end

        if (errors == 0) begin
            $display("NEIGHBOR_DUAL_ISOLATED align_checks=%0d a_seen=%0b b_seen=%0b sticky=%0b",
                     align_checks, a_seen, b_seen, sticky);
            $display("TB_PASS neighbor dual isolated align=%0d a=%0b b=%0b",
                     align_checks, a_seen, b_seen);
            $finish;
        end
        $display("TB_FAIL neighbor dual errors=%0d align_checks=%0d", errors, align_checks);
        $finish;
    end
endmodule
