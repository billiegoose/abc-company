"""Exercise the actual stage adapters with deterministic native-tool fixtures."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

STAGES = Path(__file__).resolve().parents[3]/'toolchains/fpgatool/toolchain/openxc7'
PART = 'xc7a35tcpg236-1'
NONE = 'LIOB33_X0Y47.IOB_Y1.PULLTYPE.NONE'
PULLUP = 'LIOB33_X0Y47.IOB_Y1.PULLTYPE.PULLUP'


class IsolatedStages(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='fpga stages ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cwd = self.root/'unrelated cwd'
        self.cwd.mkdir()
        self.tools = self.root/'tools with spaces'
        self.tools.mkdir()
        self.source = self.root/'source tree'
        self.source.mkdir()
        self.design = self.source/'design entry.py'
        self.design.write_text('pass\n')
        self.xdc = self.source/'board pins.xdc'
        self.xdc.write_text('set_property PULLUP true [get_ports QspiDQ1]\n')
        self.db = self.root/'xray db'
        for part in (PART, 'xc7a50tcpg236-1'):
            directory = self.db/'artix7'/part
            directory.mkdir(parents=True)
            (directory/'part.yaml').write_text(f'{part}\nheader\nframes\n')
            (directory/'package_pins.csv').write_text('pin\n')
        self.chipdb = self.root/'chip db'/ 'xc7a35tcpg236.bin'
        self.chipdb.parent.mkdir()
        self.chipdb.write_bytes(b'chipdb')
        self.plugin = self.root/'ghdl plugin.so'
        self.plugin.touch()
        self.ghdl = self.root/'lib/ghdl'
        self.ghdl.mkdir(parents=True)
        self.compiler = self.root/'compiler tree'
        src = self.compiler/'src'
        src.mkdir(parents=True)
        for name in ('pypeline.py', 'PY_TO_LOGIC.py', 'pypeline_sim.py', 'AUTO_PIPELINE.py'):
            (src/name).write_text('# prepatched fixture\n')
        # Retain the pinned XC7 shell template verbatim at the patch boundary;
        # the fixture executes it using a portable equivalent redirection.
        (src/'OPEN_TOOLS.py').write_text('''import os, shlex, shutil, subprocess
from pathlib import Path
YOSYS_EXE = "yosys"
YOSYS_BIN_PATH = os.path.dirname(shutil.which(YOSYS_EXE))
GHDL_PREFIX = os.path.abspath(os.path.dirname(shutil.which("ghdl")) + "/../lib/ghdl")
class C_TO_LOGIC:
    @staticmethod
    def GET_SHELL_CMD_OUTPUT(command, cwd):
        subprocess.run(command, shell=True, cwd=cwd, check=True)

def characterize(output_directory):
    xc7_final_top = False
    output_directory.mkdir()
    (output_directory/'top.vhd').write_text('entity top is end;')
    (output_directory/'top_yosys.ys').write_text('ghdl --std=08 -frelaxed top.vhd -e top\\n')
    m_ghdl = '-m ' + shlex.quote(os.environ['PYPELINEC_YOSYS_GHDL_PLUGIN'])
    yosys_script_arg = '-s ' + shlex.quote(str(output_directory/'top_yosys.ys'))
    log_file_name = 'characterization.log'
    sh_file = 'characterization.sh'
    if True:
        if True:
            if True:
                f = (output_directory/sh_file).open('w')
                f.write(
                    """
#!/usr/bin/env bash
set -e
export GHDL_PREFIX="""
                    + GHDL_PREFIX
                    + f"""
# Elab+Syn (json is output)
{YOSYS_BIN_PATH}/yosys {m_ghdl} {yosys_script_arg} >> {shlex.quote(log_file_name)} 2>&1
"""
                )
                f.close()
        syn_imp_bash_cmd = "bash " + sh_file
        C_TO_LOGIC.GET_SHELL_CMD_OUTPUT(syn_imp_bash_cmd, cwd=output_directory)
    assert (output_directory/'top.json').is_file()
''')
        (src/'pipelinec').write_text('''import os, sys
from pathlib import Path
# if _syn_final_hooks_ran or not src_file.endswith(".py"):
a = sys.argv
out = Path(a[a.index('--out_dir')+1])
assert not any(c.isspace() for c in str(out))
assert Path(a[1]).is_file() and Path(a[a.index('--pins')+1]).is_file()
assert os.environ['OPENXC7_CHIPDB'].endswith('xc7a35tcpg236.bin')
assert 'POISON' not in os.environ
assert os.environ['PYTHONDONTWRITEBYTECODE'] == '1'
assert Path(os.environ['PYPELINEC_CACHE_DIR']).parent == out.parent
if '--no_synth' not in a:
    import OPEN_TOOLS
    OPEN_TOOLS.characterize(out/'characterization')
(out/'top').mkdir()
(out/'top/top.vhd').write_text('entity top is end;')
(out/'vhdl_files.txt').write_text(str(out/'top/top.vhd')+' ')
(out/'top/top_yosys.ys').write_text(f'ghdl --std=08 -frelaxed {out}/top/top.vhd -e top\\nsynth_xilinx -top top\\nwrite_json top.json\\n')
(out/'top/top.sh').write_text('exit 99\\n')
(out/'clocks.py').write_text('ctx.addClock("clk", 100.0)\\n')
''')
        self.tool('ghdl', 'pass\n')
        self.tool('yosys', '''import json, os, sys
from pathlib import Path
assert 'POISON' not in os.environ
assert Path(os.environ['GHDL_PREFIX']).is_dir()
if Path.cwd().name == 'characterization':
    import shutil
    assert Path(os.environ['GHDL_PREFIX']) == Path(shutil.which('ghdl')).parent.parent/'lib/ghdl'
    print('characterization executed with exact GHDL_PREFIX and plugin path')
assert not any(c.isspace() for c in os.environ['TMPDIR'])
assert Path(os.environ['TMPDIR']).is_dir()
assert Path(sys.argv[sys.argv.index('-m')+1]).is_file()
script = Path(sys.argv[sys.argv.index('-s')+1]).read_text()
assert Path(script.splitlines()[0].split()[3]).read_text() == 'entity top is end;'
Path('top.vhd').write_text('local change')
Path('top.json').write_text(json.dumps({'modules': {'top': {'ports': {'QspiDQ1': {}}, 'cells': {}}}}))
''')
        self.tool('nextpnr-xilinx', f'''import sys
from pathlib import Path
a = sys.argv
assert a[a.index('--seed')+1] == '4'
assert '--detailed-timing-report' in a and '--timing-allow-fail' in a
assert Path(a[a.index('--chipdb')+1]).name == 'xc7a35tcpg236.bin'
assert 'QspiDQ1' in Path(a[a.index('--xdc')+1]).read_text()
assert 'addClock' in Path(a[a.index('--pre-pack')+1]).read_text()
Path(a[a.index('--report')+1]).write_text('{{"fmax": {{}}}}')
Path(a[a.index('--write')+1]).write_text('{{}}')
Path(a[a.index('--fasm')+1]).write_text('{NONE}\\n')
print('final timing fixture')
''')
        self.tool('fasm2frames', f'''import sys
from pathlib import Path
assert sys.argv[sys.argv.index('--part')+1] == '{PART}'
assert Path(sys.argv[-1]).read_text().strip() == '{PULLUP}'
print('frames')
''')
        self.tool('xc7frames2bit', f'''import sys
from pathlib import Path
assert sys.argv[sys.argv.index('--part_name')+1] == '{PART}'
Path(sys.argv[sys.argv.index('--output_file')+1]).write_bytes(b'bitstream')
''')
        bash = shutil.which('bash')
        self.assertIsNotNone(bash, 'the regression environment must provide Bash')
        # Nix provides ordinary Unix utilities in separate store paths.
        utilities = ('dirname', 'basename', 'mkdir', 'mktemp', 'rm', 'cp',
                     'mv', 'chmod', 'cat', 'readlink', 'realpath', 'env',
                     'sed', 'grep', 'awk', 'find', 'sort', 'head', 'tail',
                     'tr', 'cut', 'wc', 'sha256sum', 'diff', 'cmp', 'touch')
        directories = [str(Path(path).parent) for name in utilities
                       if (path := shutil.which(name))]
        self.search = os.pathsep.join(dict.fromkeys((str(self.tools),
            str(Path(sys.executable).parent), str(Path(bash).parent),
            *directories, '/usr/bin', '/bin')))
        self.scratch = self.root/'scratch space'
        self.board = ['--constraints', str(self.xdc), '--part', PART, '--xray-db', str(self.db)]
        self.chip = ['--chipdb', str(self.chipdb)]
        self.env = dict(os.environ, POISON='inherited', FPGA_TOOL_CHIPDB_DIR='/invalid', PRJXRAY_DB_DIR='/invalid', PYTHONPATH='/invalid')
        for directory in (self.source, self.db, self.compiler):
            self.freeze(directory)

    def freeze(self, directory):
        for item in directory.rglob('*'):
            if item.is_file():
                item.chmod(0o444)
        # Fingerprints also catch writes when tests run as root.
        return self.snapshot(directory)

    def snapshot(self, directory):
        return {str(p.relative_to(directory)): (p.read_bytes(), p.stat().st_mode) for p in directory.rglob('*') if p.is_file()}

    def tool(self, name, code):
        target = self.tools/name
        target.write_text('#!/usr/bin/env python3\n'+code)
        target.chmod(0o755)

    def stage(self, name, output, *args, ok=True):
        result = subprocess.run(['bash', str(STAGES/(name+'.sh')), '--isolated', '--scratch', str(self.scratch), '--output', str(output), '--tool-path', self.search, *args], cwd=self.cwd, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout+result.stderr)
        self.assertEqual(output.exists(), ok)
        return result

    def elaborate(self, output, **kw):
        self.stage('elaborate', output, '--source-root', str(self.source), '--source', str(self.design), '--compiler', str(self.compiler), '--python', sys.executable, '--prepatched', '--ghdl-plugin', str(self.plugin), *self.board, *self.chip, **kw)

    def map(self, output, prior, **kw):
        self.stage('map', output, '--input', str(prior), '--ghdl-prefix', str(self.ghdl), '--ghdl-plugin', str(self.plugin), **kw)

    def route(self, output, prior, **kw):
        self.stage('route', output, '--input', str(prior), '--seed', '4', '--pin-audit', *self.board, *self.chip, **kw)

    def pack(self, output, prior, **kw):
        self.stage('pack', output, '--input', str(prior), *self.board, **kw)

    def test_complete_chain_and_failure_after_partial_pack(self):
        before = {p: self.snapshot(p) for p in (self.source, self.compiler, self.db)}
        elab, mapped, routed, packed = [self.root/name for name in ('elab output', 'map output', 'route output', 'pack output')]
        self.elaborate(elab)
        self.assertEqual((elab/'pipelinec/vhdl_files.txt').read_text(), 'top/top.vhd\n')
        self.assertFalse((elab/'pipelinec/top/top.sh').exists())
        before[elab] = self.freeze(elab)
        self.map(mapped, elab)
        before[mapped] = self.freeze(mapped)
        self.route(routed, mapped)
        before[routed] = self.freeze(routed)
        self.assertIn('final timing fixture', (routed/'route.log').read_text())
        self.assertTrue((routed/'pipelinec/top/package_pins.csv').is_file())
        self.pack(packed, routed)
        self.assertEqual((packed/'pipelinec/top/top.fasm').read_text(), PULLUP+'\n')
        self.assertEqual((packed/'pipelinec/top/top.bit').read_bytes(), b'bitstream')
        self.tool('xc7frames2bit', "from pathlib import Path\nPath('top.bit').write_bytes(b'partial')\nraise SystemExit(7)\n")
        self.pack(self.root/'failed pack', routed, ok=False)
        for p, expected in before.items():
            self.assertEqual(self.snapshot(p), expected, str(p))
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.assertEqual(list(self.root.glob('.openxc7-publish-*')), [])

    def test_failure_at_each_boundary(self):
        elab, mapped = self.root/'elab', self.root/'mapped'
        self.elaborate(elab)
        self.map(mapped, elab)
        before = self.freeze(mapped)
        self.tool('nextpnr-xilinx', "from pathlib import Path\nPath('top.fasm').write_text('partial')\nraise SystemExit(7)\n")
        self.route(self.root/'failed route', mapped, ok=False)
        self.assertEqual(self.snapshot(mapped), before)
        before = self.freeze(elab)
        self.tool('yosys', "from pathlib import Path\nPath('top.json').write_text('{}')\nraise SystemExit(8)\n")
        self.map(self.root/'failed map', elab, ok=False)
        self.assertEqual(self.snapshot(elab), before)
        driver = self.compiler/'src/pipelinec'
        driver.chmod(0o644)
        with driver.open('a') as f:
            f.write('raise SystemExit(9)\n')
        driver.chmod(0o444)
        before = self.snapshot(self.compiler)
        self.elaborate(self.root/'failed elab', ok=False)
        self.assertEqual(self.snapshot(self.compiler), before)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_nix_output_and_transform_handoff(self):
        elab, mapped = self.root/'elab', self.root/'mapped'
        self.elaborate(elab)
        self.stage('map', mapped, '--input', str(elab), '--ghdl-prefix', str(self.ghdl), '--ghdl-plugin', str(self.plugin), '--nix-output', '--transforms', json.dumps({'transforms': []}))
        self.assertTrue((mapped/'pipelinec/top/top.json').is_file())
        self.assertFalse((mapped/'pipelinec/top/top.vhd').exists())

    def test_characterization_with_spaced_tool_installation(self):
        output = self.root/'characterization output'
        before = self.snapshot(self.compiler)
        self.elaborate(output)
        log = output/'pipelinec/reports/characterization/characterization.log'
        self.assertIn('characterization executed with exact GHDL_PREFIX and plugin path', log.read_text())
        self.assertEqual(self.snapshot(self.compiler), before)

    def test_independently_packaged_elaboration_adapter(self):
        # Nix puts this adapter in a single store object, not a checkout's
        # toolchain directory. Its grandparent is not an immutable input.
        packaged = self.root/'store'/'pinned-adapter'
        packaged.mkdir(parents=True)
        for name in ('stage.py', 'elaborate.sh'):
            shutil.copyfile(STAGES/name, packaged/name)
        output = self.root/'packaged result'
        result = subprocess.run([sys.executable, str(packaged/'stage.py'), 'elaborate', '--scratch', str(self.scratch), '--output', str(output), '--tool-path', self.search, '--source-root', str(self.source), '--source', str(self.design), '--compiler', str(self.compiler), '--python', sys.executable, '--prepatched', '--ghdl-plugin', str(self.plugin), *self.board, *self.chip], cwd=self.cwd, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertTrue((output/'pipelinec/top/top.vhd').is_file())
        self.assertFalse((packaged/'pipelinec').exists())

    def test_reject_overlap_and_existing_output(self):
        elab = self.root/'elab'
        self.elaborate(elab)
        before = self.snapshot(elab)
        self.map(elab/'new', elab, ok=False)
        existing = self.root/'existing'
        existing.mkdir()
        result = subprocess.run(['bash', str(STAGES/'map.sh'), '--isolated', '--scratch', str(self.scratch), '--output', str(existing), '--tool-path', self.search, '--input', str(elab), '--ghdl-prefix', str(self.ghdl), '--ghdl-plugin', str(self.plugin)], cwd=self.cwd, env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(existing.iterdir()), [])
        self.assertEqual(self.snapshot(elab), before)

    def test_legacy_positional_commands(self):
        elab = self.root/'legacy build'
        self.elaborate(elab)
        top = elab/'pipelinec/top'
        (top/'top.sh').write_text(f'export GHDL_PREFIX="{self.ghdl}"\n')
        env = dict(os.environ, PATH=self.search, PYPELINEC_YOSYS_GHDL_PLUGIN=str(self.plugin), FPGA_STAGE_SOURCE_ROOT=str(self.source), FPGA_TOOL_CHIPDB_DIR=str(self.chipdb.parent), PRJXRAY_DB_DIR=str(self.db))
        for name, args in (('map', []), ('route', [self.xdc.name, self.chipdb.name, '4', PART]), ('pack', [self.xdc.name, PART])):
            result = subprocess.run(['bash', str(STAGES/(name+'.sh')), str(elab), *args], cwd=self.cwd, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        self.assertEqual((top/'top.bit').read_bytes(), b'bitstream')


if __name__ == '__main__':
    unittest.main()
