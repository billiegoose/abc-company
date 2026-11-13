# pyright: reportInvalidTypeForm=none
"""Exclusive RAM ownership and glitch-free computer/display clock selection.

Payload stays in the shared RAM. Only release/grant control crosses domains.
Release acknowledgements echo a toggling request *after* access pipeline drain;
a stale idle level is not a valid acknowledgement of a new handoff.
"""
import math
from pypeline import *


@hw_func
def synchronize_bit(value: uint1_t) -> uint1_t:
    vhdl('''
signal meta, synced : std_logic := '0';
attribute ASYNC_REG : string;
attribute ASYNC_REG of meta, synced : signal is "TRUE";
begin
process(clk) begin
 if rising_edge(clk) then
  meta <= value(0);
  synced <= meta;
 end if;
end process;
return_output(0) <= synced;
''')


@sim_model(synchronize_bit)
@hw_func
def synchronize_bit_sim(value: uint1_t) -> uint1_t:
    meta: Reg[uint1_t] = 0
    synced: Reg[uint1_t] = 0
    old: uint1_t = synced
    synced = meta
    meta = value
    return old


@hw_func
def select_memory_clock(display_clock: uint1_t, select_display: uint1_t) -> uint1_t:
    """Call in the computer domain; both input clocks must keep running.

    All shared RAM access enables must be low during selection/settling. UG472
    specifies at most three periods of the slower input for this configuration.
    """
    vhdl('''
component BUFGCTRL is
 generic (INIT_OUT : integer := 0; PRESELECT_I0 : string := "TRUE";
          PRESELECT_I1 : string := "FALSE");
 port (I0, I1, S0, S1, CE0, CE1, IGNORE0, IGNORE1 : in std_logic;
       O : out std_logic);
end component;
signal selected_clock : std_logic;
begin
clock_mux : BUFGCTRL
 generic map (INIT_OUT => 0, PRESELECT_I0 => "TRUE", PRESELECT_I1 => "FALSE")
 port map (I0 => clk, I1 => display_clock(0), S0 => not select_display(0),
           S1 => select_display(0), CE0 => '1', CE1 => '1',
           IGNORE0 => '0', IGNORE1 => '0', O => selected_clock);
return_output(0) <= selected_clock;
''')


@struct
class ram_owner_t(NamedTuple):
    computer_grant: uint1_t
    display_grant: uint1_t
    computer_release: uint1_t
    display_release: uint1_t
    select_display: uint1_t
    busy: uint1_t
    fault: uint1_t


def make_ram_ownership(computer_mhz=100.0, display_mhz=148.5):
    """Controller runs on the computer clock, starts with computer ownership.

    Both owners stop issuing accesses when their release token changes, drain
    outstanding operations, then echo that token as acknowledgement. Display
    grants/releases must be synchronized in the display domain by the caller.
    A lost display clock during handoff/display ownership causes a sticky fault
    with both grants withdrawn; clock selection is held, not forcibly switched.
    No independent reset or stopped-clock recovery is implied.
    """
    if not all(math.isfinite(x) and x > 0 for x in (computer_mhz, display_mhz)):
        raise ValueError('ownership clock rates must be finite and positive')
    settle_cycles = math.ceil(3 * computer_mhz / min(computer_mhz, display_mhz)) + 1
    count_t = make_uint_t(max(1, settle_cycles.bit_length()))

    @hw_func
    def ownership(want_display: uint1_t, computer_ack: uint1_t,
                  display_ack: uint1_t, display_clock_ready: uint1_t) -> ram_owner_t:
        state: Reg[uint4_t] = 0
        computer_release: Reg[uint1_t] = 0
        display_release: Reg[uint1_t] = 0
        selection: Reg[uint1_t] = 0
        waiting: Reg[count_t] = 0
        cycle: uint4_t = state
        old_computer_release: uint1_t = computer_release
        old_display_release: uint1_t = display_release
        old_selection: uint1_t = selection
        synchronized_ack: uint1_t = synchronize_bit(display_ack)
        synchronized_ready: uint1_t = synchronize_bit(display_clock_ready)
        if cycle == 0:
            if want_display & synchronized_ready:
                computer_release = ~old_computer_release
                state = 1
        elif cycle == 1:
            if computer_ack == old_computer_release:
                state = 2
        elif cycle == 2:
            selection = 1
            waiting = count_t(settle_cycles)
            state = 3
        elif cycle == 3:
            if waiting == 0:
                state = 4
            else:
                waiting = waiting - 1
        elif cycle == 4:
            if not want_display:
                display_release = ~old_display_release
                state = 5
        elif cycle == 5:
            if synchronized_ack == old_display_release:
                state = 6
        elif cycle == 6:
            selection = 0
            waiting = count_t(settle_cycles)
            state = 7
        elif cycle == 7:
            if waiting == 0:
                state = 0
            else:
                waiting = waiting - 1
        if (cycle != 0) & (~synchronized_ready):
            state = 8
        return ram_owner_t(computer_grant=((cycle == 0) | (cycle == 1)) & (cycle != 8),
            display_grant=(cycle == 4) | (cycle == 5),
            computer_release=old_computer_release, display_release=old_display_release,
            select_display=old_selection, busy=(cycle != 0) & (cycle != 4), fault=cycle == 8)

    ownership.settle_cycles = settle_cycles
    return ownership


def make_clock_owned_ram(elem_t, size, ports=('rw', 'r'), init=None, block=False):
    """Two physical ports, one copy, one external ownership-group clock.

    Invoke unconditionally in the computer domain. The group's clock comes
    from select_memory_clock(); display_clock is its other, continuously running
    input. Requests are captured on each owner's falling edge before the shared
    RAM's rising edge. Thus setup/hold is checked over half cycles; the storage
    still has one active-owner-clock read latency. Both grants must be low while
    changing clock/address ownership. Inactive owners must ignore responses.

    Native single-clock RAM simulation cannot model this primitive; use HDL for
    integration. The storage/payload layout comes from the existing RAM factory.
    """
    from ram import make_ram, RamConfig, ram_vhdl_text
    if len(ports) != 2:
        raise ValueError('clock-owned RAM requires exactly two physical ports')
    reference, out_t = make_ram(elem_t, size, ports=ports, read_latency=1, init=init)
    cfg = RamConfig('clock_owned_ram', elem_t, size, ports, 1, 0, 0, init, False)
    body = ram_vhdl_text(cfg, handshake=False)
    declarations = []
    captures = []
    for port in range(2):
        signal = f'ram_p{port}_b0'
        marker = signal + ' <= '
        lines = [line for line in body.splitlines() if line.lstrip().startswith(marker)]
        if len(lines) != 1:
            raise ValueError('RAM template changed: cannot locate request boundary')
        original = lines[0]
        rhs = original.strip()[len(marker):].rstrip(';')
        computer = rhs.replace(f'p{port}.', f'c{port}.')
        computer = computer.replace(f'std_logic_vector(c{port}.valid)',
            f'std_logic_vector(c{port}.valid and computer_grant)')
        display = rhs.replace(f'p{port}.', f'g{port}.')
        display = display.replace(f'std_logic_vector(g{port}.valid)',
            f'std_logic_vector(g{port}.valid and display_grant)')
        declarations += [
            f"signal ram_c{port}, ram_g{port} : std_logic_vector({signal}'range) := (others => '0');"]
        captures += [f'''process(clk) begin
 if falling_edge(clk) then ram_c{port} <= {computer}; end if;
end process;
process(display_clock(0)) begin
 if falling_edge(display_clock(0)) then ram_g{port} <= {display}; end if;
end process;''']
        body = body.replace(original,
            f"{signal} <= ram_c{port} when select_display(0) = '0' else ram_g{port};")
        if ports[port] in ('r', 'rw'):
            read = f'ram_p{port}_rd1 <= ram_mem(ram_p{port}_a);'
            if body.count(read) != 1:
                raise ValueError('RAM template changed: cannot locate synchronous read')
            # Plain make_ram advances its metadata even on invalid cycles.
            # Keep that behavior, but disable actual RAM reads during handoff.
            body = body.replace(read,
                f"if {signal}({signal}'left) = '1' then {read} end if;")
    if block:
        declarations += ['attribute ram_style : string;',
                         'attribute ram_style of ram_mem : signal is "block";']
    body = body.replace('\nbegin\n', '\n'+'\n'.join(declarations)+'\nbegin\n'+'\n'.join(captures)+'\n', 1)
    clocked_process = 'process(clk) begin\n  if rising_edge(clk) then'
    if body.count(clocked_process) != 1:
        raise ValueError('RAM template changed: cannot locate storage clock process')
    body = body.replace(clocked_process,
        'process(memory_clock(0)) begin\n  if rising_edge(memory_clock(0)) then')
    input0_t, input1_t = reference.p0_in_t, reference.p1_in_t

    @pipeline_latency(1)
    def owned_ram(memory_clock: uint1_t, display_clock: uint1_t,
                  select_display: uint1_t, computer_grant: uint1_t,
                  display_grant: uint1_t, c0: input0_t, c1: input1_t,
                  g0: input0_t, g1: input1_t) -> out_t:
        vhdl(body)

    owned_ram.p0_in_t = input0_t
    owned_ram.p1_in_t = input1_t
    owned_ram.out_t = out_t
    owned_ram.read_latency = 1
    return owned_ram
