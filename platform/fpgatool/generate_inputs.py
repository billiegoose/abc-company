"""Regenerate a target's checked-in static Python source inputs from design.entry."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

from python_source_closure import ClosureError, render_nix_inputs


WORKSPACE = Path(__file__).resolve().parents[2]


def generate(workspace, target, *, external=(), check=False, import_roots=None):
    workspace = Path(workspace).resolve(strict=True)
    target = workspace / target
    if (target.resolve() != target or not target.is_file()
            or not any(target.is_relative_to(workspace / directory)
                       for directory in ('nix/targets', 'nix/machines'))
            or target.name != 'default.nix'):
        raise ClosureError('target must be a regular default.nix under nix/targets or nix/machines')
    # Nix is lazy: this reads only the authored entry, even if _inputs.nix
    # is missing or stale. No flake evaluation, toolchain fetch or build.
    entry = subprocess.check_output([
        'nix', '--extra-experimental-features', 'nix-command', 'eval',
        '--offline', '--read-only', '--raw', '--file', str(target),
        'design.entry',
    ], cwd=workspace, text=True, timeout=30)
    if import_roots is None:
        import_roots = SHARED_IMPORT_ROOTS if target.relative_to(workspace).as_posix() in dict(GENERATED_TARGETS) else ()
    content = render_nix_inputs(workspace, entry, external=external, import_roots=import_roots).encode()
    output = target.with_name('_inputs.nix')
    if output.is_symlink() or (output.exists() and not output.is_file()):
        raise ClosureError(f'not a regular generated file: {output}')
    if output.exists() and output.read_bytes() == content:
        return output
    if check:
        raise ClosureError(f'stale generated inputs: {output.relative_to(workspace)}; regenerate with generate_inputs.py')
    # Do not truncate the previous list if dependency discovery fails.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as f:
            temp = Path(f.name)
            f.write(content)
        temp.chmod(0o644)
        os.replace(temp, output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return output


# Reviewed generators needed by the live target registry. Regenerate before
# registry evaluation, which may otherwise fail on a missing generated file.
FLASH_EXTERNAL = ('pypeline', 'fractions', 'os', 're', 'pathlib')
VGA_EXTERNAL = ('pypeline', 'fractions', 'vga', 'dataclasses', 'math')
PERIPHERAL_EXTERNAL = ('pypeline', 'fractions', 'vga', 'dataclasses', 'math', 'os', 're', 'pathlib')
SHARED_IMPORT_ROOTS = ('platform/fpgatool/examples', 'hardware/python', 'hardware/boards/basys3/python', 'projects/anana-i')
GENERATED_TARGETS = (
    ('nix/machines/anana-core/default.nix', FLASH_EXTERNAL),
    ('nix/targets/tests/uart-text-capture/default.nix', PERIPHERAL_EXTERNAL + ('ram', 'fifo')),
    *((f'nix/targets/fpgatool/{name}/default.nix', PERIPHERAL_EXTERNAL)
      for name in ('mouse-demo', 'uart-echo')),
    ('nix/targets/examples/blink/default.nix', ('pypeline', 'fractions')),
    *((f'nix/targets/examples/flash-memory/{variant}/default.nix', FLASH_EXTERNAL)
      for variant in ('dspi-read', 'qspi-read', 'qspi-write', 'spi-read', 'spi-write')),
    *((f'nix/targets/examples/vga/{mode}/default.nix', VGA_EXTERNAL)
      for mode in ('480p', '600p', '720p', '1080p')),
)


def prepare_build_inputs(workspace, *, check=False):
    """Refresh generated registry inputs, or verify them without writing."""
    for target, external in GENERATED_TARGETS:
        output = workspace / target
        output = output.with_name('_inputs.nix')
        before = output.read_bytes() if output.is_file() and not output.is_symlink() else None
        generated = generate(workspace, target, external=external, check=check)
        if not check and generated.read_bytes() != before:
            print(f'Regenerated {generated.relative_to(workspace)}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', type=Path, help='repository-relative path to a target default.nix')
    parser.add_argument('--external', action='append', default=[], help='import supplied by the pinned environment; repeat as needed')
    parser.add_argument('--import-root', action='append', default=None,
                        help='additional repository-relative import root; repeat as needed')
    parser.add_argument('--check', action='store_true', help='fail if generated inputs are missing or stale')
    args = parser.parse_args()
    try:
        output = generate(WORKSPACE, args.target, external=args.external, check=args.check,
                          import_roots=args.import_root)
    except (ClosureError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'{exc}\n')
    print(output.relative_to(WORKSPACE))


if __name__ == '__main__':
    main()
