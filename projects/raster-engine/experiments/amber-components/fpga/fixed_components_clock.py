"""Make the 148.5 MHz pixel clock and 74.25 MHz renderer clock from W5."""
from hardware.xilinx7_clock import _COMPONENTS
from pypeline import *


@struct
class components_clock_t(NamedTuple):
    pixel: uint1_t
    renderer: uint1_t
    locked: uint1_t


_declarations = _COMPONENTS.replace(
    'CLKOUT0_PHASE : string := "0.0";',
    'CLKOUT0_PHASE : string := "0.0";\n    CLKOUT1_DIVIDE : integer := 1;')
_declarations = _declarations.replace('CLKFBOUT, CLKOUT0, LOCKED', 'CLKFBOUT, CLKOUT0, CLKOUT1, LOCKED')

_clock_body = _declarations + """
signal first_raw, first_clock, first_feedback, first_return, first_locked : std_logic;
signal pixel_raw, pixel_clock, renderer_raw, renderer_clock : std_logic;
signal second_feedback, second_return, second_locked : std_logic;
begin
first_mmcm : MMCME2_ADV
  generic map (CLKIN1_PERIOD => "10.0", CLKFBOUT_MULT_F => "27.0",
               DIVCLK_DIVIDE => 4, CLKOUT0_DIVIDE_F => "5.0")
  port map (CLKIN1 => clk, CLKIN2 => '0', CLKINSEL => '1', CLKFBIN => first_return,
            RST => '0', PWRDWN => '0', DADDR => (others => '0'), DI => (others => '0'),
            DCLK => '0', DEN => '0', DWE => '0', PSCLK => '0', PSEN => '0', PSINCDEC => '0',
            CLKFBOUT => first_feedback, CLKOUT0 => first_raw, CLKOUT1 => open, LOCKED => first_locked);
first_feedback_buffer : BUFG port map (I => first_feedback, O => first_return);
first_clock_buffer : BUFG port map (I => first_raw, O => first_clock);

second_mmcm : MMCME2_ADV
  generic map (CLKIN1_PERIOD => "7.40740740741", CLKFBOUT_MULT_F => "11.0",
               DIVCLK_DIVIDE => 2, CLKOUT0_DIVIDE_F => "5.0", CLKOUT1_DIVIDE => 10)
  port map (CLKIN1 => first_clock, CLKIN2 => '0', CLKINSEL => '1', CLKFBIN => second_return,
            RST => not first_locked, PWRDWN => '0', DADDR => (others => '0'), DI => (others => '0'),
            DCLK => '0', DEN => '0', DWE => '0', PSCLK => '0', PSEN => '0', PSINCDEC => '0',
            CLKFBOUT => second_feedback, CLKOUT0 => pixel_raw, CLKOUT1 => renderer_raw, LOCKED => second_locked);
second_feedback_buffer : BUFG port map (I => second_feedback, O => second_return);
pixel_buffer : BUFG port map (I => pixel_raw, O => pixel_clock);
renderer_buffer : BUFG port map (I => renderer_raw, O => renderer_clock);
return_output.pixel(0) <= pixel_clock;
return_output.renderer(0) <= renderer_clock;
return_output.locked(0) <= second_locked;
"""


@hw_func
def components_clock() -> components_clock_t:
    vhdl(_clock_body)
