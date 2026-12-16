"""Exercise generated RAM RTL with independent computer/display clocks."""
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN
ROOT = Path(__file__).resolve().parents[1]

# Digital model of our BUFGCTRL configuration. Physical implementation is
# separately audited for the real dedicated primitive and a single RAM copy.
CLOCK_MODEL = '''
library ieee;
use ieee.std_logic_1164.all;
entity BUFGCTRL is
 generic (INIT_OUT : integer := 0; PRESELECT_I0 : string := "TRUE";
          PRESELECT_I1 : string := "FALSE");
 port (I0, I1, S0, S1, CE0, CE1, IGNORE0, IGNORE1 : in std_logic; O : out std_logic);
end entity;
architecture test_model of BUFGCTRL is
 signal gate0 : std_logic := '1'; signal gate1 : std_logic := '0';
begin
 assert INIT_OUT=0 and PRESELECT_I0="TRUE" and PRESELECT_I1="FALSE"
  report "unsupported clock model configuration" severity failure;
 assert CE0='1' and CE1='1' and IGNORE0='0' and IGNORE1='0'
  report "test model requires glitch-free S-pin configuration" severity failure;
 process(I0) begin
  if falling_edge(I0) then gate0 <= S0 and not gate1; end if;
 end process;
 process(I1) begin
  if falling_edge(I1) then gate1 <= S1 and not gate0; end if;
 end process;
 O <= (I0 and gate0) or (I1 and gate1);
end architecture;
'''
BENCH = '''
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
entity tb is generic(PHASE_PS : integer := 0); end entity;
architecture test of tb is
 signal cpu : std_logic := '0';
 signal gpu : unsigned(0 downto 0) := "0";
 signal good, bad : unsigned(0 downto 0);
 signal trace : unsigned(63 downto 0);
begin
 cpu <= not cpu after 5 ns;
 process begin
  wait for PHASE_PS * 1 ps;
  loop gpu(0) <= not gpu(0); wait for 3367 ps; end loop;
 end process;
 dut : entity work.top port map(clk_100p0 => cpu, clk_148p5 => gpu(0),
                               passed => good, failed => bad, diagnostic => trace);
 process begin
  wait for 20 us;
  assert good="1" report "four RAM ownership cycles did not finish" severity failure;
  assert bad="0" report "shared RAM mismatch: actual=" & to_hstring(trace(63 downto 32)) & " expected=" & to_hstring(trace(31 downto 0)) severity failure;
  std.env.stop; wait;
 end process;
end architecture;
'''


class RamOwnershipHDLTests(unittest.TestCase):
    def test_four_roundtrips_preserve_both_ports_with_skewed_clocks(self):
        with tempfile.TemporaryDirectory(prefix='owned-ram-hdl-') as directory:
            folder = Path(directory)
            SYN.SYN_OUTPUT_DIRECTORY = str(folder/'vhdl')
            SYN.TOP_LEVEL_MODULE = 'top'
            SYN.SYN_TOOL = SYN.GET_TOOL_MODULE('pyrtl')
            state = PY_TO_LOGIC.PARSE_FILE(str(ROOT/'tests/fixtures/owned_ram_roundtrip.py'))
            C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
            SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state), state)
            files = shlex.split((folder/'vhdl/vhdl_files.txt').read_text())
            model = folder/'clock_model.vhd'; model.write_text(CLOCK_MODEL)
            bench = folder/'tb.vhd'; bench.write_text(BENCH)
            def run(args):
                result = subprocess.run(args, cwd=folder, text=True,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
                self.assertEqual(result.returncode, 0, result.stdout[-12000:])
            run(['ghdl', '-i', '--std=08', '-frelaxed', str(model), *files, str(bench)])
            run(['ghdl', '-m', '--std=08', '-frelaxed', 'tb'])
            for phase in (4999,):
                with self.subTest(phase_ps=phase):
                    run(['ghdl', '-r', '--std=08', '-frelaxed', 'tb', f'-gPHASE_PS={phase}', '--assert-level=error'])
