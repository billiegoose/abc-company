module layers_tb;
    reg clk = 0;
    wire a_only, a_ab, b_ab, a_abc, b_abc, c_abc;
    a first(clk, a_only);
    ab second(clk, a_ab, b_ab);
    abc third(clk, a_abc, b_abc, c_abc);

    reg [2:0] count = 0;
    reg expected_a = 0, sampled_a = 0, sampled_b = 0;
    reg expected_b = 0, expected_c = 0;
    initial begin
        #1;
        if ({a_only, a_ab, b_ab, a_abc, b_abc, c_abc} !== 6'b0)
            $fatal(1, "prefix outputs must initialize to zero");
        repeat (24) begin
            #5 clk = 1;
            expected_c = ~sampled_b;
            sampled_b = expected_b;
            expected_b = ~sampled_a;
            sampled_a = expected_a;
            expected_a = count[2];
            count = count + 1'b1;
            #1;
            if ({a_only, a_ab, b_ab, a_abc, b_abc, c_abc} !==
                {expected_a, expected_a, expected_b, expected_a, expected_b, expected_c})
                $fatal(1, "interface mismatch at time %0t", $time);
            #4 clk = 0;
        end
        $display("All three prefixes match the registered interface contract.");
        $finish;
    end
endmodule
