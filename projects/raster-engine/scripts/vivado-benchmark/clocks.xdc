# The cascaded MMCME2_ADV instances derive both display clocks.
create_clock -name board -period 10.000 [get_ports clk_100p0]
