"""Audit the emitted CDC implementation, not a replacement simulation model."""
import re
from pathlib import Path


def audit(files):
    entries = [(p, p.read_text()) for p in files]
    found = [(p, s) for p, s in entries if 'bscan : BSCANE2 generic map' in s]
    assert len(found) == 1, 'one USER2 primitive required'
    path, rtl = found[0]
    assert rtl.count('component BSCANE2 is') == 1 and 'JTAG_CHAIN => 2' in rtl
    assert sum(s.count(' : BSCANE2 generic map') for _, s in entries) == 1
    processes = re.findall(r'process\(([^)]*)\)(.*?)end process;', rtl, re.S|re.I)
    assert [s.strip() for s,_ in processes] == ['drck, reset','update, reset','clk','clk, reset'], processes
    dr, upd, ram, sys = [s for _,s in processes]
    assert 'attribute ASYNC_REG of req_meta, req_sync, ack_meta, ack_sync : signal is "TRUE"' in rtl
    for code, first, second, launch in [(dr,'ack_meta','ack_sync','ack'),(sys,'req_meta','req_sync','req')]:
        assert f'{first} <= {launch};' in code and f'{second} <= {first};' in code
        assert len(re.findall(r'\b'+first+r'\b',code)) == 3  # reset, assignment, second flop only
    assert 'if ack_sync = req then' in dr and 'scan <= outgoing; credit <= \'1\';' in dr
    assert 'credit = \'1\' and scan_count = BITS' in upd and 'ack_sync = req' in upd
    assert 'incoming <= scan; req <= not req;' in upd
    assert 'elsif req_sync /= ack then' in sys
    assert sys.count('outgoing <= reply; ack <= req_sync;') == 2
    assert 'type result_ram_t is array(0 to 8191)' in rtl
    assert 'result_ram(used) <=' in ram and 'read_data <= result_ram(read_addr)' in ram
    assert 'return_output.attest.source <= to_unsigned(769,64)' in rtl
    assert 'return_output.attest.endpoint <= to_unsigned(1,32)' in rtl
    for name in ('payload_ready','response_ready'):
        assert f"return_output.{name}(0) <= '1' when state = 2 and reset(0) = '0' else '0'" in rtl
    return dict(primitive='BSCANE2 USER2', clocks=['DRCK','UPDATE (TAP phase)','system clk'],
                asynchronous_toggle_chains=['req -> req_meta -> req_sync','ack -> ack_meta -> ack_sync'],
                held_bundles={'UPDATE -> system':1280,'system -> DRCK':1280},
                related_TAP_phase=['scan/count/credit/ack_sync from DRCK to UPDATE','req from UPDATE to DRCK'],
                reset='trusted fenced reset; asynchronous hold, isolated release',
                result_ram=[8192,8], source=path.name)
