"""Workspace test routing, independent of FPGA build dispatch."""

def dispatch(args, *, root, run, require_tool, error):
    """Run the selected workspace project's complete regression suites."""
    project = getattr(args, 'project', None) or 'fpgatool'
    if project == 'asgard':
        root = root.parent.parent / 'projects/asgard'
        run([require_tool('uv'), 'run', '--frozen', '--project', str(root),
             'python', '-m', 'pytest', '-n', '4', '--dist', 'loadfile'], cwd=root)
        return
    if project == 'raster-engine':
        root = root.parent.parent / 'projects/raster-engine'
        run([require_tool('python3'), str(root / 'scripts/test.py')], cwd=root)
        return
    if project in ('font', 'anana-regular'):
        root = root.parent.parent / 'projects/font'
        python = root / '.venv/bin/python'
        if not python.is_file():
            raise error('run the workspace ./setup font first')
        run([str(python), '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=root)
        return
    run([str(root / "test.sh")], cwd=root)
    node = require_tool("node")
    run([node, "--test", str(root.parent.parent / "platform/filesystem_visualizer" / "filesystem.test.mjs")], cwd=root)
