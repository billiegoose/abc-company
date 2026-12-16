"""Isolated adapter for the reviewed native OpenXC7 shell stages.

The positional shell ABI remains the mutable Podman attempt interface. This
adapter runs those same commands in a private workspace and publishes only a
fresh, successful stage directory. It never executes a prior top.sh.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def path(value):
    return Path(value).resolve()


def spelling(value):
    return Path(os.path.abspath(value))


def overlaps(a, b):
    return a == b or a in b.parents or b in a.parents


def copy_file(src, dest):
    if src.is_symlink() or not src.is_file():
        raise ValueError(f'expected regular stage input: {src}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def copy_tree(src, dest):
    if src.is_symlink() or not src.is_dir():
        raise ValueError(f'expected stage input directory: {src}')
    dest.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_dir() and not item.is_symlink():
            copy_tree(item, dest/item.name)
        else:
            copy_file(item, dest/item.name)


def relocate_rtl(root, compiler_root):
    """Convert only the pinned final GHDL import and ordered RTL inventory.

    PipelineC emits a whitespace-separated absolute file list. Its private
    execution alias has no whitespace; reject foreign files rather than
    silently retaining references to scratch or another build.
    """
    top = root/'top'
    script = top/'top_yosys.ys'
    lines = script.read_text().splitlines(keepends=True)
    tokens = lines[0].split()
    if tokens[:3] != ['ghdl', '--std=08', '-frelaxed'] or tokens[-2:] != ['-e', 'top']:
        raise ValueError('unexpected PipelineC final GHDL handoff')
    names = []
    for token in tokens[3:-2]:
        name = Path(token).relative_to(compiler_root)
        if '..' in name.parts or name.suffix != '.vhd' or not (root/name).is_file():
            raise ValueError(f'invalid RTL handoff: {token}')
        names.append(name.as_posix())
    if not names or len(names) != len(set(names)):
        raise ValueError('empty or duplicate RTL handoff')
    inventory = root/'vhdl_files.txt'
    if inventory.read_text().split() != tokens[3:-2]:
        raise ValueError('final RTL inventory differs from Yosys handoff')
    inventory.write_text('\n'.join(names)+'\n')
    lines[0] = ' '.join(tokens[:3] + ['../'+name for name in names] + tokens[-2:])+'\n'
    script.write_text(''.join(lines))
    # The native shell also includes obsolete scratch paths and a route command.
    # It is not part of the isolated stage interface.
    (top/'top.sh').unlink()


def parse():
    stage = sys.argv[1]
    p = argparse.ArgumentParser(prog=f'{stage}.sh --isolated')
    p.add_argument('--scratch', type=path, required=True)
    p.add_argument('--alias-root', type=path, default=Path('/tmp'), help='writable whitespace-free root for native-tool path alias')
    p.add_argument('--output', type=spelling, required=True)
    p.add_argument('--nix-output', action='store_true', help='publish to the builder-owned $out; Nix commits it on success')
    p.add_argument('--tool-path', required=True, help='explicit colon-separated executable search path')
    p.add_argument('--python-path', default='', help='explicit Python dependency search path')
    if stage == 'elaborate':
        p.add_argument('--source-root', type=path, required=True)
        p.add_argument('--source', type=path, required=True)
        p.add_argument('--compiler', type=path, required=True)
        p.add_argument('--python', type=spelling, required=True, help='Python executable preserving PYTHONPATH')
        p.add_argument('--prepatched', action='store_true')
        p.add_argument('--comb', action='store_true')
        p.add_argument('--fixed-only', action='store_true')
    else:
        p.add_argument('--input', type=path, required=True)
    if stage in ('elaborate', 'route', 'pack'):
        p.add_argument('--constraints', type=path, required=True)
        p.add_argument('--part', required=True)
        p.add_argument('--xray-db', type=path, required=True)
    if stage in ('elaborate', 'route'):
        # Preserve the device-bearing basename (including the A35T alias).
        p.add_argument('--chipdb', type=spelling, required=True)
    if stage in ('elaborate', 'map'):
        p.add_argument('--ghdl-plugin', type=path, required=True)
    if stage == 'map':
        p.add_argument('--ghdl-prefix', type=path, required=True)
        p.add_argument('--transforms', help='existing ordered transform configuration JSON')
    if stage == 'route':
        p.add_argument('--seed', type=int, required=True)
        p.add_argument('--pin-audit', action='store_true')
        p.add_argument('--timing-ripup', action='store_true')
        p.add_argument('--timing-weight', type=int)
    return stage, p.parse_args(sys.argv[2:])


def run(stage, args):
    # In a checkout protect the whole fpgatool tree. The independently
    # packaged adapter has no such parent: /nix also contains builder scratch.
    adapter_root = HERE.parent.parent if HERE.parent.name == 'toolchain' else HERE
    inputs = [adapter_root, *(getattr(args, key) for key in
              ('input', 'source_root', 'source', 'compiler', 'constraints', 'xray_db', 'ghdl_plugin', 'ghdl_prefix', 'python', 'chipdb')
              if hasattr(args, key))]
    for search_path in (args.tool_path, *([args.python_path] if args.python_path else [])):
        for entry in search_path.split(':'):
            if not Path(entry).is_absolute():
                raise ValueError('tool and Python search paths must be absolute and nonempty')
            inputs.append(path(entry))
    if any(overlaps(target.resolve(), source.resolve()) for target in (args.scratch, args.output) for source in inputs):
        raise ValueError('scratch/output overlaps an immutable input')
    if overlaps(args.scratch, args.output.resolve()) or args.output.exists() or args.output.is_symlink():
        raise ValueError('scratch and fresh output must be disjoint')
    if stage == 'elaborate':
        if args.source_root not in args.source.parents:
            raise ValueError('design must be inside the declared source root')
    if any(c.isspace() for c in str(args.alias_root)) or any(
            source.resolve() == args.alias_root.resolve() or source.resolve() in args.alias_root.resolve().parents for source in inputs):
        raise ValueError('alias root must be whitespace-free and outside immutable inputs')
    args.scratch.mkdir(parents=True, exist_ok=True)
    with (tempfile.TemporaryDirectory(prefix='openxc7-', dir=args.scratch) as tmp,
          tempfile.TemporaryDirectory(prefix='openxc7-path-', dir=args.alias_root) as alias):
        # PipelineC's RTL list and Yosys/ABC's internal command paths are
        # whitespace-sensitive. Only this alias lives outside scratch.
        work = Path(alias)/'work'
        work.symlink_to(tmp, target_is_directory=True)
        build = work/'build'
        build.mkdir()
        for name in ('home', 'tmp'):
            (work/name).mkdir()
        env = dict(PATH=args.tool_path, PYTHONPATH=args.python_path,
                   HOME=str(work/'home'), TMPDIR=str(work/'tmp'), LC_ALL='C',
                   PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1', PYTHONHASHSEED='0', FPGA_STAGE_ISOLATED='1')
        if hasattr(args, 'xray_db'):
            env['PRJXRAY_DB_DIR'] = str(args.xray_db)
        if hasattr(args, 'chipdb'):
            env['FPGA_TOOL_CHIPDB_DIR'] = str(args.chipdb.parent)
        if hasattr(args, 'ghdl_plugin'):
            env['PYPELINEC_YOSYS_GHDL_PLUGIN'] = str(args.ghdl_plugin)
        if stage == 'elaborate':
            env['FPGA_TOOL_PIPELINEC_PYTHON'] = str(args.python)
            env['FPGA_STAGE_PREPATCHED'] = str(int(args.prepatched))
            env['PYTHONPATH'] = ':'.join(filter(None, (args.python_path, str(args.source_root), str(args.source_root/'examples'), str(args.source_root/'platform/fpgatool/examples'), str(args.source_root/'hardware/python'), str(args.source_root/'hardware/boards/basys3/python'), str(args.source_root/'projects/anana-i'))))
            flags = (['--comb'] if args.comb else []) + (['--fixed-only'] if args.fixed_only else [])
            command = [args.compiler, args.source, build, args.constraints, args.part, args.chipdb.name, *flags]
            invoke(stage, command, env, work)
            relocate_rtl(build/'pipelinec', build/'pipelinec')
            payload = work/'elaborated'
            rtl = build/'pipelinec'
            for name in (rtl/'vhdl_files.txt').read_text().splitlines():
                copy_file(rtl/name, payload/name)
            for name in ('vhdl_files.txt', 'top/top_yosys.ys', 'clocks.py'):
                copy_file(rtl/name, payload/name)
            for log in rtl.rglob('*.log'):
                copy_file(log, payload/'reports'/log.relative_to(rtl))
            # Candidate scripts are evidence, never executable stage inputs.
            for script in (rtl/'top').glob('top_*_yosys.ys'):
                copy_file(script, payload/'reports'/script.relative_to(rtl))
            for name in ('sweep_history.json', 'placement_trace.json'):
                for report in rtl.rglob(name):
                    copy_file(report, payload/'reports'/report.relative_to(rtl))
        else:
            prior = args.input/'pipelinec'
            local = build/'pipelinec'
            top = local/'top'
            if stage == 'map':
                for name in (prior/'vhdl_files.txt').read_text().splitlines():
                    relative = Path(name)
                    if relative.is_absolute() or '..' in relative.parts or relative.suffix != '.vhd':
                        raise ValueError(f'invalid relative RTL inventory: {name}')
                    copy_file(prior/relative, local/relative)
                for name in ('clocks.py', 'top/top_yosys.ys'):
                    copy_file(prior/name, local/name)
                env['GHDL_PREFIX'] = str(args.ghdl_prefix)
                invoke(stage, [build, *([args.transforms] if args.transforms is not None else [])], env, work)
                # Publish mapping products, not a second copy of the RTL.
                payload = work/'mapped'
                copy_file(local/'clocks.py', payload/'clocks.py')
                for item in top.iterdir():
                    if item.suffix in ('.json', '.il', '.log', '.ys') and item.name != 'top_yosys.ys':
                        copy_file(item, payload/'top'/item.name)
            else:
                copy_file(prior/'top/top.json', top/'top.json')
                if stage == 'route':
                    copy_file(prior/'clocks.py', local/'clocks.py')
                    command = [build, args.constraints, args.chipdb.name, str(args.seed)]
                    if args.pin_audit:
                        command.append(args.part)
                    if args.timing_ripup:
                        env['FPGA_ROUTE_TIMING_RIPUP'] = '1'
                    if args.timing_weight is not None:
                        if not 1 <= args.timing_weight <= 2147483647:
                            raise ValueError('invalid route timing weight')
                        env['FPGA_ROUTE_TIMING_WEIGHT'] = str(args.timing_weight)
                    invoke(stage, command, env, work, log=build/'route.log')
                else:
                    copy_file(prior/'top/top.fasm', top/'top.fasm')
                    invoke(stage, [build, args.constraints, args.part], env, work)
                payload = local
        if args.nix_output:
            # Nix grants write access to $out, not arbitrary siblings in the
            # store. The daemon publishes the result only on builder success.
            args.output.mkdir()
            try:
                copy_tree(payload, args.output/'pipelinec')
                if (build/'route.log').is_file():
                    copy_file(build/'route.log', args.output/'route.log')
            except BaseException:
                shutil.rmtree(args.output)
                raise
            return
        # Copy only complete stage products to a private sibling. Rename is
        # atomic, including when the work directory is on another filesystem.
        with tempfile.TemporaryDirectory(prefix='.openxc7-publish-', dir=args.output.parent) as temp:
            publication = Path(temp)/'result'
            copy_tree(payload, publication/'pipelinec')
            if (build/'route.log').is_file():
                copy_file(build/'route.log', publication/'route.log')
            if args.output.exists() or args.output.is_symlink():
                raise ValueError('output already exists')
            publication.rename(args.output)


def invoke(stage, command, env, cwd, log=None):
    argv = ['bash', str(HERE/(stage+'.sh')), *map(str, command)]
    if log is None:
        subprocess.run(argv, cwd=cwd, env=env, check=True)
    else:
        with log.open('wb') as stream:
            result = subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
        sys.stdout.buffer.write(log.read_bytes())
        sys.stdout.flush()
        result.check_returncode()


if __name__ == '__main__':
    run(*parse())
