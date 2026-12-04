library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity parity_check is
    generic (stages : natural; swept : boolean);
end entity;

architecture test of parity_check is
    signal clock : std_logic := '0';
    signal value : unsigned(7 downto 0);
    signal reported : unsigned(2 downto 0);
    signal reference_bit, fixed_bit, area_bit, delay_bit, fsm_bit : std_logic;
    signal display : std_logic_vector(11 downto 0);

    subtype word_t is unsigned(31 downto 0);
    function sample(index : natural) return word_t is
        constant step : word_t := x"9e3779b9";
    begin
        return resize(to_unsigned(index, 32) * step, 32);
    end function;

    function salt(index : natural) return word_t is
        constant step : word_t := x"6a09e667";
    begin
        return x"243f6a88" + resize(to_unsigned(index, 32) * step, 32);
    end function;

    function mix(x, y : word_t) return unsigned is
        variable a, b, c, d, e, f : word_t;
    begin
        a := x + y;
        b := (a xor shift_right(a, 16)) + y;
        c := (b xor shift_left(b, 13)) + a;
        d := (c xor shift_right(c, 9)) + b;
        e := (d xor shift_left(d, 15)) + c;
        f := (e xor shift_right(e, 11)) + d;
        return f(7 downto 0) xor f(15 downto 8) xor f(23 downto 16) xor f(31 downto 24);
    end function;

    function tag(x : unsigned(7 downto 0)) return std_logic is
        variable y : unsigned(7 downto 0) := x + 7;
    begin
        y := (y xor shift_right(y, 3)) + 7;
        return y(4);
    end function;
begin
    clock <= not clock after 5 ns;
    design : entity work.top
        port map (
            clk_100p0 => clock,
            LD0(0) => value(0), LD1(0) => value(1), LD2(0) => value(2), LD3(0) => value(3),
            LD4(0) => value(4), LD5(0) => value(5), LD6(0) => value(6), LD7(0) => value(7),
            LD8(0) => reference_bit, LD9(0) => reported(0), LD10(0) => reported(1), LD11(0) => reported(2),
            LD12(0) => fixed_bit, LD13(0) => area_bit, LD14(0) => delay_bit, LD15(0) => fsm_bit,
            AN0(0) => display(0), AN1(0) => display(1), AN2(0) => display(2), AN3(0) => display(3),
            CA(0) => display(4), CB(0) => display(5), CC(0) => display(6), CD(0) => display(7),
            CE(0) => display(8), CF(0) => display(9), CG(0) => display(10), DP(0) => display(11)
        );

    stimulus : process
        variable x : word_t;
        variable choice : unsigned(7 downto 0);
    begin
        for cycle in 1 to 512 loop
            wait until rising_edge(clock);
            wait for 1 ns;
            assert display = x"fff" report "indicator pin contract" severity failure;
            assert reported = stages report "elaborated .latency differs from measured build" severity failure;
            if swept then
                if cycle > stages then
                    x := sample(cycle - 1 - stages);
                    assert value = mix(x, salt(cycle - 1 - stages)) report "swept data or latency" severity failure;
                    assert reference_bit = x(3) report "re-elaborated reference latency" severity failure;
                end if;
                if cycle > 2 then
                    x := sample(cycle - 3);
                    assert fixed_bit = tag(x(7 downto 0)) report "fixed two-cycle AUTO_PIPELINE" severity failure;
                end if;
                x := sample(cycle - 1);
                if x(1) = '1' then
                    choice := x(7 downto 0) + 7;
                else
                    choice := x(9 downto 2) + 7;
                end if;
                assert area_bit = choice(4) report "AUTO_COMB_AREA_OPT value or latency" severity failure;
                assert delay_bit = choice(4) report "AUTO_COMB_DELAY_OPT value or latency" severity failure;
                if cycle mod 16 = 15 then
                    x := sample(cycle - 15);
                    assert fsm_bit = tag(x(7 downto 0)) report "AUTO_FSM response value or deadline" severity failure;
                end if;
            else
                choice := (to_unsigned((cycle - 1) mod 256, 8) xor x"5a") + 7;
                assert value = choice report "explicit-register data or latency" severity failure;
                assert reference_bit = '0' and fixed_bit = '0' and area_bit = '0' and delay_bit = '0' and fsm_bit = '0'
                    report "unexpected auxiliary outputs" severity failure;
            end if;
        end loop;
        report "PASS: 512 cycles, discovered stages =" & integer'image(stages);
        std.env.finish;
    end process;
end architecture;
