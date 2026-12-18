"""Bounded native/HDL parity worker, launched by test_channels in the pinned shell."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from channel_elaborate import elaborate
from channel_vectors import generate, INPUTS, OUTPUTS, leaves

ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bench(folder, cycles):
    top = (folder / 'vhdl/top/top.vhd').read_text()
    ports = re.findall(r'^(\w+) : (in|out) ([^;\n]+)[;\n]', top, re.M)
    assert {n for n, _, _ in ports} == {n for n, _ in INPUTS + OUTPUTS} | {'clk_100p0'}
    signals = '\n'.join(f'signal {name} : {kind};' for name, _, kind in ports if name != 'clk_100p0')
    from PY_TO_LOGIC import _sanitize_vhdl_name
    drive, check, actual_leaves = [], [], []
    widths = [sum(w for name, kind in definitions for _, w in leaves(kind, name))
              for definitions in (INPUTS, OUTPUTS)]
    for is_input, definitions, width in zip((True, False), (INPUTS, OUTPUTS), widths):
        cursor = width
        for name, kind in definitions:
            for leaf, bits in leaves(kind, name):
                leaf = '.'.join(_sanitize_vhdl_name(part) for part in leaf.split('.'))
                var = f'{"stim" if is_input else "expected"}({cursor-1} downto {cursor-bits})'
                cursor -= bits
                if is_input:
                    drive.append(f'{leaf} <= unsigned({var});')
                else:
                    check.append(f'''assert std_logic_vector({leaf}) = {var}
 report "cycle " & integer'image(cycle) & " {leaf}: actual=" & to_hstring(std_logic_vector({leaf})) & " expected=" & to_hstring({var}) severity failure;''')
                    actual_leaves.append(f'std_logic_vector({leaf})')
    mapping = ', '.join(f'{n} => {n}' for n, _, _ in ports)
    return f'''library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use ieee.std_logic_textio.all;
use std.textio.all;
use work.c_structs_pkg.all;
entity tb is end;
architecture test of tb is
signal clk_100p0 : std_logic := '0';
{signals}
begin
dut : entity work.top port map({mapping});
process
file vectors : text open read_mode is "vectors.txt";
file trace : text open write_mode is "hdl.txt";
variable l, actual : line;
variable stim : std_logic_vector({widths[0]-1} downto 0);
variable expected : std_logic_vector({widths[1]-1} downto 0);
begin
for cycle in 0 to {cycles-1} loop
 if cycle mod 1000 = 0 then report "channel progress " & integer'image(cycle); end if;
 assert not endfile(vectors) report "truncated stimulus" severity failure;
 readline(vectors, l); hread(l, stim);
 {' '.join(drive)}
 wait for 4 ns;
 readline(vectors, l); hread(l, expected);
 {' '.join(check)}
 hwrite(actual, {' & '.join(actual_leaves)}); write(actual, string'(" "));
 writeline(trace, actual);
 clk_100p0 <= '1'; wait for 5 ns;
 clk_100p0 <= '0'; wait for 1 ns;
end loop;
assert endfile(vectors) report "unconsumed stimulus" severity failure;
report "PASS: {cycles} cycles; exact native/HDL agreement";
std.env.stop; wait;
end process;
process begin
wait for {cycles * 10 + 100} ns;
assert false report "channel simulation watchdog" severity failure;
end process;
end;
'''


def run(folder, args, seconds=90, output=None):
    try:
        result = subprocess.run(args, cwd=folder, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=seconds)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f'{args[0]} watchdog: {(error.stdout or b"")[-4000:]!r}') from error
    if output:
        (folder / output).write_text(result.stdout)
    if result.returncode:
        raise RuntimeError(f'{args[0]} failed ({result.returncode}):\n{result.stdout[-16000:]}')
    return result.stdout


def main():
    with tempfile.TemporaryDirectory(prefix='anana-channels-') as temporary:
        folder = Path(temporary)
        result = generate(folder)
        files = elaborate(folder)
        (folder / 'tb.vhd').write_text(bench(folder, result['cycles']))
        run(folder, ['ghdl', '-i', '--std=08', '-frelaxed', *files, 'tb.vhd'])
        run(folder, ['ghdl', '-m', '--std=08', '-frelaxed', 'tb'])
        transcript = run(folder, ['ghdl', '-r', '--std=08', '-frelaxed', 'tb', '--assert-level=error', '--ieee-asserts=disable-at-0', '--stop-delta=1000'], seconds=360, output='hdl.log')
        assert f"PASS: {result['cycles']} cycles" in transcript
        assert (folder / 'native.txt').read_bytes() == (folder / 'hdl.txt').read_bytes(), 'trace mismatch'
        # Actual GHDL synthesis of the emitted design, not just syntax analysis.
        run(folder, ['ghdl', '--synth', '--std=08', '-frelaxed', 'top'], output='synth.vhd')
        result.update(native_sha256=sha(folder / 'native.txt'), hdl_sha256=sha(folder / 'hdl.txt'),
                      stimulus_sha256=sha(folder / 'vectors.txt'),
                      synthesized_sha256=sha(folder / 'synth.vhd'),
                      rtl_sha256={str(Path(f).relative_to(folder / 'vhdl')): sha(Path(f)) for f in files},
                      sources={str(f.relative_to(ROOT)): sha(f) for f in [
                          ROOT / 'projects/anana-i/anana_i/channels.py',
                          *sorted(Path(__file__).parent.glob('channel_*.py')),
                          Path(__file__).parent / 'fixtures/channel_boundary.py',
                          ROOT / 'projects/anana-i/abi/v2/abi.json',
                          ROOT / 'toolchains/fpgatool/toolchain/flake.lock',
                          ROOT / 'toolchains/fpgatool/toolchain.lock.toml',
                          *sorted((ROOT / 'toolchains/fpgatool/toolchain/patches').glob('*.patch')),
                          Path(__file__).parent / 'test_channels.py',
                          ROOT / 'test',
                          ROOT / 'flake.lock']},
                      ghdl=run(folder, ['ghdl', '--version']).splitlines()[0],
                      compiler_sha256={name: sha(Path(sys.modules[name].__file__)) for name in
                          ('pypeline', 'PY_TO_LOGIC', 'C_TO_LOGIC', 'AUTO_PIPELINE', 'SYN')})
        destination = Path(__file__).parent / 'channel-validation.json'
        # Normal tests verify behavior without modifying tracked evidence.
        if '--record' in sys.argv:
            destination.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
