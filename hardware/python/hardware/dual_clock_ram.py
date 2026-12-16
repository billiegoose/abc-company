# pyright: reportInvalidTypeForm=none
"""One simple dual-port RAM with separately clocked write and read ports."""
from pypeline import pipeline_latency, uint1_t, vhdl
from ram import RamConfig, make_ram, ram_vhdl_text


def make_dual_clock_ram(elem_t, size, init=None, *, block=False):
    """Return (ram, out_t), with the payload types of make_ram(('w', 'r')).

    Call ram(read_clock, p0, p1) unconditionally in the write domain. The writer
    uses the caller clock and enable. The reader samples address and valid
    on read_clock and returns a synchronous response in that domain.
    Read data is unspecified when its response valid bit is low.

    The clients must coordinate ownership so an enabled write cannot race
    a read of the same address. This primitive has no CDC handshake, and
    single-clock native simulation does not model it.
    """
    ports = ('w', 'r')
    reference, out_t = make_ram(elem_t, size, ports=ports, read_latency=1, init=init)
    config = RamConfig('make_dual_clock_ram', elem_t, size, ports, 1, 0, 0, init, False)
    body = ram_vhdl_text(config, handshake=False)
    clock_open = 'process(clk) begin\n  if rising_edge(clk) then\n'
    clock_close = '  end if;\nend process;\n'
    read_open = "    if ram_p1_en = '1' then\n"
    prefix, opening, process = body.partition(clock_open)
    write, reading, read = process.partition(read_open)
    if not opening or not reading or not read.endswith('    end if;\n' + clock_close):
        raise ValueError('RAM template changed: could not separate write and read ports')
    read = read.removesuffix('    end if;\n' + clock_close)
    if block:
        prefix = prefix.replace('\nbegin\n', '\nattribute ram_style : string;\n'
                                'attribute ram_style of ram_mem : signal is "block";\nbegin\n', 1)
    # Only valid belongs to the reader. Do not gate its edge or response
    # metadata using the caller's enable from the write domain.
    prefix = prefix.replace('signal ram_p1_en : std_logic;\n', '')
    prefix = prefix.replace('ram_p1_en <= CLOCK_ENABLE(0);\n', '')
    read_data = 'ram_p1_rd1 <= ram_mem(ram_p1_a);'
    if read.count(read_data) != 1:
        raise ValueError('RAM template changed: could not locate synchronous read')
    read = read.replace(read_data, "if p1.valid(0) = '1' then\n        "
                        + read_data + '\n      end if;')
    read = ''.join(line[2:] for line in read.splitlines(keepends=True))
    body = (prefix + clock_open + write + clock_close
            + 'process(read_clock(0)) begin\n  if rising_edge(read_clock(0)) then\n'
            + read + clock_close)
    p0_in_t, p1_in_t = reference.p0_in_t, reference.p1_in_t

    @pipeline_latency(1)
    def dual_clock_ram(read_clock: uint1_t, p0: p0_in_t, p1: p1_in_t) -> out_t:
        vhdl(body)

    dual_clock_ram.ports = ports
    dual_clock_ram.elem_t = elem_t
    dual_clock_ram.size = size
    dual_clock_ram.addr_t = reference.addr_t
    dual_clock_ram.p0_in_t = p0_in_t
    dual_clock_ram.p1_in_t = p1_in_t
    dual_clock_ram.p0_out_t = reference.p0_out_t
    dual_clock_ram.p1_out_t = reference.p1_out_t
    dual_clock_ram.out_t = out_t
    dual_clock_ram.latency = dual_clock_ram.read_latency = 1
    return dual_clock_ram, out_t
