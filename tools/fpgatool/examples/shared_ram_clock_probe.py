# pyright: reportInvalidTypeForm=none
"""Software-only toolchain probe: one font-sized RAM, two owner-selected clocks.

CPU writes on the board clock. Both ports read on the generated GPU clock
only after the CPU disables writes and the GPU synchronizes the owner flag.
No flash, physical load, or persistent programming is part of this probe.
"""
from pypeline import *
import fpgatool_board.basys3.part35t
import fpgatool_board.basys3.leds as leds
from hardware.xilinx7_clock import MmcmStage, make_mmcm_clock

_clock = make_mmcm_clock(100.0, MmcmStage(27, 4, 5), MmcmStage(11, 2, 5))
gpu_clock: Wire[uint1_t] = make_clock(148.5)
owner: AsyncWire[uint1_t]
gpu_enable: AsyncWire[uint1_t]
gpu_address: AsyncWire[uint10_t]
read_a: AsyncWire[uint32_t]
read_b: AsyncWire[uint32_t]


@struct
class ram_reads_t(NamedTuple):
    a: uint32_t
    b: uint32_t


@hw_func
def clock_owned_ram(gpu_clk: uint1_t, select_gpu: uint1_t, cpu_write: uint1_t,
                    cpu_address: uint10_t, cpu_data: uint32_t,
                    display_enable: uint1_t, display_address: uint10_t) -> ram_reads_t:
    vhdl('''
component BUFGCTRL is
 generic (INIT_OUT : integer := 0; PRESELECT_I0 : string := "TRUE";
          PRESELECT_I1 : string := "FALSE");
 port (I0, I1, S0, S1, CE0, CE1, IGNORE0, IGNORE1 : in std_logic;
       O : out std_logic);
end component;
signal memory_clk : std_logic;
signal address_a : unsigned(9 downto 0);
signal enable_a, write_a : std_logic;
type memory_t is array(0 to 1023) of unsigned(31 downto 0);
signal memory : memory_t := (others => (others => '0'));
signal a, b : unsigned(31 downto 0) := (others => '0');
attribute ram_style : string;
attribute ram_style of memory : signal is "block";
begin
clock_mux : BUFGCTRL
 generic map (INIT_OUT => 0, PRESELECT_I0 => "TRUE", PRESELECT_I1 => "FALSE")
 port map (I0 => clk, I1 => gpu_clk(0), S0 => not select_gpu(0),
           S1 => select_gpu(0), CE0 => '1', CE1 => '1',
           IGNORE0 => '0', IGNORE1 => '0', O => memory_clk);
address_a <= cpu_address when select_gpu(0) = '0' else display_address;
enable_a <= cpu_write(0) when select_gpu(0) = '0' else display_enable(0);
write_a <= cpu_write(0) and not select_gpu(0);
process(memory_clk) begin
 if rising_edge(memory_clk) then
  if enable_a = '1' then
   if write_a = '1' then
    memory(to_integer(address_a)) <= cpu_data;
   end if;
   a <= memory(to_integer(address_a));
  end if;
 end if;
end process;
process(memory_clk) begin
 if rising_edge(memory_clk) then
  if select_gpu(0) = '1' and display_enable(0) = '1' then
   b <= memory(to_integer(display_address xor to_unsigned(1, 10)));
  end if;
 end if;
end process;
return_output.a <= a;
return_output.b <= b;
''')


@MAIN(100.0)
def computer():
    generated = _clock(0)
    gpu_clock = generated.clock
    count: Reg[uint8_t] = 0
    if count < 100:
        count = count + 1
    gpu_selected: uint1_t = count >= 80
    owner = gpu_selected
    result = clock_owned_ram(generated.clock, gpu_selected, count < 64,
        uint10_t(count), uint32_t(count) | (uint32_t(count) << 16),
        gpu_enable, gpu_address)
    read_a = result.a
    read_b = result.b
    leds.LD1 = gpu_selected
    leds.LD2 = 0
    leds.LD3 = 0
    leds.LD4 = 0
    leds.LD5 = 0
    leds.LD6 = 0
    leds.LD7 = 0
    leds.LD8 = 0
    leds.LD9 = 0
    leds.LD10 = 0
    leds.LD11 = 0
    leds.LD12 = 0
    leds.LD13 = 0
    leds.LD14 = 0
    leds.LD15 = 0


@MAIN(148.5)
def display():
    meta: Reg[uint1_t] = 0
    synced: Reg[uint1_t] = 0
    meta_old: uint1_t = meta
    synced_old: uint1_t = synced
    meta = owner
    synced = meta_old
    gpu_enable = synced_old
    address: Reg[uint6_t] = 0
    gpu_address = uint10_t(address)
    if synced_old:
        address = address + 1
    checksum: Reg[uint32_t] = 0
    rotated: uint32_t = (checksum << 1) | (checksum >> 31)
    checksum = rotated ^ (read_a + read_b)
    leds.LD0 = checksum[0]
