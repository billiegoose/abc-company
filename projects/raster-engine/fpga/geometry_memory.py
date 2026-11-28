# pyright: reportInvalidTypeForm=none
"""Synchronous RAM with payload confined to XC7 ordinary BRAM data lanes.

Insert a zero after every eight logical bits in the inferred storage array.
The request/response types, read-first behavior and one-clock latency remain
identical to make_ram. Padding is purely wiring, not a pipeline stage.
Physical mapping must still be audited: inference is not a pin-level proof.
"""
from pypeline import *
from ram import (make_ram, RamConfig, ram_vhdl_text, ram_model_class,
                 ram_exec_globals, _exec_generated_func, _finalize_hw_name,
                 RAM_GENERATED_FOLDER)

_DATA_RAM_CACHE = {}


def padded_word(value, width):
    return sum(((int(value) >> lo) & ((1 << min(8, width-lo))-1))
               << (9*(lo//8)) for lo in range(0,width,8))


def padded_body(cfg, block):
    width = cfg.width
    lanes = (width+7)//8
    physical = 9*lanes
    body = ram_vhdl_text(cfg, handshake=False)

    def replace_once(old,new):
        nonlocal body
        if body.count(old) != 1:
            raise ValueError('RAM template changed: '+old)
        body = body.replace(old,new,1)

    replace_once(f'type ram_mem_t is array(0 to RAM_SIZE-1) of std_logic_vector({width-1} downto 0);',
                 f'type ram_mem_t is array(0 to RAM_SIZE-1) of std_logic_vector({physical-1} downto 0);')
    entries = [f'{address} => "{padded_word(value,width):0{physical}b}"'
               for address,value in sorted(cfg.init_bits.items())]
    if len(entries) < cfg.size:
        entries.append("others => (others => '0')")
    marker = 'signal ram_mem : ram_mem_t := '
    start = body.index(marker)
    end = body.index(';',start)+1
    body = body[:start]+marker+'('+',\n    '.join(entries)+');'+body[end:]
    declarations = []
    wiring = []
    if block:
        declarations.extend(['attribute ram_style : string;',
                             'attribute ram_style of ram_mem : signal is "block";'])
    for i,kind in enumerate(cfg.ports):
        sig = f'ram_p{i}'
        if kind != 'r':
            parts = []
            for lane in reversed(range(lanes)):
                count = min(8,width-8*lane)
                lo = cfg.addr_width+8*lane
                parts.append('"'+'0'*(9-count)+'"')
                parts.append(f'{sig}_b0({lo+count-1} downto {lo})')
            replace_once(f'ram_mem({sig}_a) <= {sig}_b0({cfg.addr_width+width-1} downto {cfg.addr_width});',
                         f'ram_mem({sig}_a) <= '+' & '.join(parts)+';')
        if kind != 'w':
            raw = sig+'_physical_rd'
            declarations.append(f"signal {raw} : std_logic_vector({physical-1} downto 0) := (others => '0');")
            replace_once(f'{sig}_rd1 <= ram_mem({sig}_a);',f'{raw} <= ram_mem({sig}_a);')
            parts = [f'{raw}({9*lane+min(8,width-8*lane)-1} downto {9*lane})'
                     for lane in reversed(range(lanes))]
            wiring.append(f'{sig}_rd1 <= '+' & '.join(parts)+';')
    replace_once('\nbegin\n','\n'+'\n'.join(declarations)+'\nbegin\n'+'\n'.join(wiring)+'\n')
    return body


def make_data_ram(elem_t, size, ports=('rw',), read_latency=1, init=None, *, block=True):
    """Drop-in subset of make_ram: one clock, whole-word writes, <=2 ports."""
    ports = tuple(ports)
    if ports not in (('r',),('rw',),('w','r'),('rw','r'),('r','r')) or read_latency != 1:
        raise ValueError('unsupported data-only RAM port or latency configuration')
    cfg = RamConfig('geometry_data_ram',elem_t,size,ports,1,0,0,init,False)
    if cfg.compound:
        raise ValueError('data-only RAM requires scalar payload')
    key = (cfg.key,block)
    if key in _DATA_RAM_CACHE:
        return _DATA_RAM_CACHE[key]
    reference,out_t = make_ram(elem_t,size,ports=ports,read_latency=1,init=init)
    body = padded_body(cfg,block)
    name = _finalize_hw_name(f'data_ram_{cfg.name_fragment}_h{cfg.digest}_b{int(block)}')
    params = ', '.join(f'p{i}: P{i}_IN_T' for i in range(len(ports)))
    source = (f'@pipeline_latency(1)\n'
              f'def {name}({params}) -> RAM_OUT_T:\n'
              '    vhdl(VHDL_TEXT)\n')
    ns = dict(pipeline_latency=pipeline_latency,vhdl=vhdl,RAM_OUT_T=out_t,VHDL_TEXT=body)
    for i,t in enumerate(reference.in_ts):
        ns[f'P{i}_IN_T'] = t
    ram_exec_globals(ns,elem_t,out_t,*reference.in_ts)
    data_ram = _exec_generated_func(name,source,ns,folder=RAM_GENERATED_FOLDER)
    sim_model(data_ram)(ram_model_class(cfg,False,reference.out_ts,out_t))
    for attr in ('elem_t','size','addr_t','ports','read_latency','in_regs','out_regs',
                 'latency','byte_write_enables','we_t','in_ts','out_ts','out_t'):
        setattr(data_ram,attr,getattr(reference,attr))
    for i in range(len(ports)):
        for suffix in ('in_t','out_t'):
            attr = f'p{i}_{suffix}'
            setattr(data_ram,attr,getattr(reference,attr))
    _DATA_RAM_CACHE[key] = (data_ram,out_t)
    return data_ram,out_t
