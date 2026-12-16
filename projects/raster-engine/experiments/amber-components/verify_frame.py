"""Drive the real dual-clock packet RAM at a two-to-one clock ratio."""
from pathlib import Path
import struct
import sys

build = Path(__file__).resolve().parent
tool = build.parents[2]
workspace = tool.parents[1]
project = workspace/'projects/raster-engine'
sys.path[:0] = [str(tool), str(project)]

from simulation import compiled
from compiler.hdl_capture import capture
from compiler.verify_capture import read_capture

single_clock_driver = compiled.driver_source


def dual_clock_driver(verilog):
    assert 'input clk_74p25;' in verilog and 'input clk_148p5;' in verilog
    port = next(name for name in ('fpga_demand_capture_scan_components_test_pixel_clock',
                                 'fpga_rounded_top_scan_components_test_pixel_clock')
                if f'input {name};' in verilog)
    driver = single_clock_driver(verilog.replace('input clk_74p25;', 'wire clk_74p25;'))
    old = '  dut.clk_148p5=0; dut.eval();\n  dut.clk_148p5=1; dut.eval();'
    assert old in driver
    # The read clock is the actual pixel edge, while the render edge runs
    # halfway between alternating pixel edges. The row protocol must work
    # without relying on the two clock trees' relative phase.
    return driver.replace(old, f'''  dut.clk_148p5=0;
  dut.{port}=0;
  dut.eval();
  dut.clk_74p25=(cycle & 1) == 0;
  dut.eval();
  dut.clk_148p5=1;
  dut.{port}=1;
  dut.eval();''')


compiled.driver_source = dual_clock_driver
screenshot = build/'verified-frame.png'
capture(tool, Path(sys.argv[1]).resolve(), screenshot, timeout=300)
expected = (build/'expected-frame.rgb444').read_bytes()
actual = read_capture(screenshot)
palette = [bytes(((color >> shift) & 15) * 17 for shift in (8,4,0)) for color in range(4096)]
reference = b''.join(palette[color] for (color,) in struct.iter_unpack('<H',expected))
if actual != reference:
    index = next(i for i,(a,b) in enumerate(zip(actual,reference,strict=True)) if a != b)//3
    raise ValueError(f'Pixel {(index%1920,index//1920)} is {tuple(actual[index*3:index*3+3])}, expected {tuple(reference[index*3:index*3+3])}')
print('All 2,073,600 RGB444 pixels match at a 148.5 MHz pixel clock and 74.25 MHz renderer clock')
