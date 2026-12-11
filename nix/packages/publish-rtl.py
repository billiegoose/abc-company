"""Publish the versioned, relocatable final RTL contract, not compiler scratch."""
import ast
import hashlib
import json
import math
import os
import re
from pathlib import Path
import shutil
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): digest(p)
            for p in sorted(root.rglob('*')) if p.is_file()}


def directory_identity(root):
    files = inventory(root)
    return {'algorithm': 'sha256-canonical-json-file-sha256-map-v1',
            'sha256': hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
            'files': files}


def write(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + '\n')


def clocks(path):
    result = {}
    for node in ast.parse(path.read_text()).body:
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            raise ValueError('unexpected clock statement')
        call = node.value
        if (not isinstance(call.func, ast.Attribute) or call.func.attr != 'addClock'
                or not isinstance(call.func.value, ast.Name) or call.func.value.id != 'ctx'
                or len(call.args) != 2 or call.keywords):
            raise ValueError('unexpected clock call')
        name, mhz = map(ast.literal_eval, call.args)
        if (not isinstance(name, str) or not name or name in result
                or type(mhz) not in (int, float) or not math.isfinite(mhz) or mhz <= 0):
            raise ValueError('invalid clock definition')
        result[name] = mhz
    return result


def publish(native, out, receipt, source, constraints, compiler, adapter, log):
    manifest = json.loads(receipt.read_text())
    names = (native/'vhdl_files.txt').read_text().splitlines()
    if not names or len(names) != len(set(names)) or 'top/top.vhd' not in names:
        raise ValueError('invalid ordered RTL inventory')
    script = (native/'top/top_yosys.ys').read_text().splitlines()
    expected = ['ghdl', '--std=08', '-frelaxed', *('../'+n for n in names), '-e', 'top']
    if not script or script[0].split() != expected:
        raise ValueError('RTL inventory does not match final mapping handoff')
    for name in names:
        p = Path(name)
        if (p.is_absolute() or '..' in p.parts or p.suffix != '.vhd'
                or (native/p).resolve() != native/p or not (native/p).is_file()):
            raise ValueError(f'invalid RTL source: {name}')
    if script[1:] != ['synth_xilinx -flatten -abc9 -arch xc7 -top top', 'write_json top.json']:
        raise ValueError('unexpected mapping commands')
    clock_info = clocks(native/'clocks.py')
    options = manifest['options']
    sweep = native/'reports/top/sweep_history.json'
    synthesis = options['synthesis']
    fixed = options['fixedElaboration']
    if (synthesis not in ('auto-pipelined', 'explicit-registers')
            or type(fixed) is not bool or (fixed and synthesis != 'explicit-registers')):
        raise ValueError('unsupported synthesis/fixed elaboration combination')
    if fixed:
        if sweep.exists() or options['characterizationBackend'] is not None or options['characterizationSeed'] is not None:
            raise ValueError('unexpected fixed-only characterization')
    elif (options['characterizationBackend'] != 'openxc7' or options['characterizationSeed'] != 1
          or not sweep.is_file() or json.loads(sweep.read_text()).get('build_complete') is not True):
        raise ValueError('missing or invalid completed characterization history')
    out.mkdir()
    for name in names:
        target = out/'rtl'/name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(native/name, target)
    write(out/'rtl-files.json', ['rtl/'+n for n in names])
    write(out/'top.json', {'entity': 'top', 'language': 'vhdl', 'standard': '08', 'source': 'rtl/top/top.vhd'})
    write(out/'clocks.json', {'unit': 'MHz', 'clocks': clock_info})
    shutil.copyfile(native/'clocks.py', out/'clocks.py')
    shutil.copyfile(constraints, out/'pins.xdc')
    # Mapping handoff retains the reviewed native script, with RTL-relative paths.
    shutil.copyfile(native/'top/top_yosys.ys', out/'rtl/top/top_yosys.ys')
    reports = out/'reports'
    reports.mkdir()
    if (native/'reports').is_dir():
        shutil.copytree(native/'reports', reports, dirs_exist_ok=True)
    shutil.copyfile(log, reports/'elaboration.log')
    # Diagnostics may contain native scratch locations; they are evidence, not
    # executable handoffs. Normalize only the private adapter alias.
    for report in reports.rglob('*'):
        if report.is_file() and report.suffix in ('.log', '.json', '.ys'):
            data = re.sub(rb'/tmp/openxc7-path-[A-Za-z0-9_]+/work', b'<stage-scratch>', report.read_bytes())
            scratch = os.environ.get('TMPDIR')
            if scratch and scratch not in ('/', '/tmp'):
                data = data.replace(os.fsencode(scratch), b'<builder-scratch>')
            report.write_bytes(data)
    manifest['inputs'] = {'source': directory_identity(source),
                          'constraints': {'sha256': digest(constraints)},
                          'adapter': directory_identity(adapter),
                          'publisher': {'sha256': digest(Path(__file__))}}
    manifest['tools']['compilerIdentity'] = json.loads(compiler.read_text())
    write(out/'input-receipt.json', manifest)
    manifest['artifacts'] = [{'path': p.relative_to(out).as_posix(),
                              'format': p.suffix.lstrip('.'), 'bytes': p.stat().st_size,
                              'sha256': digest(p)}
                             for p in sorted(out.rglob('*')) if p.is_file()]
    manifest['status'] = 'succeeded'
    write(out/'stage-manifest.json', manifest)


if __name__ == '__main__':
    publish(*(Path(p).resolve() for p in sys.argv[1:]))
