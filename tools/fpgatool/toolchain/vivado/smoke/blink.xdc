# Physical pins from boards/basys3/pins.xdc. No board file is required.
set_property PACKAGE_PIN W5 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]
create_clock -name sys_clk -period 10.000 [get_ports clk]
set_property PACKAGE_PIN U16 [get_ports led]
set_property IOSTANDARD LVCMOS33 [get_ports led]
# LED has no synchronous external receiver. Only the internal clocked
# counter is subject to timing acceptance; this exception is intentional.
set_false_path -to [get_ports led]
