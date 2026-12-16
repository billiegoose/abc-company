"""Discover static local Python imports without importing or executing source code.

Explicit import roots; external modules are supplied by the pinned environment.
This is a conservative static closure, not a general Python runtime resolver.
Non-Python assets and dynamically selected modules need explicit declarations.
"""
import argparse
import ast
import json
import re
from pathlib import Path
import tokenize


class ClosureError(ValueError):
    pass


def discover(root, entry, *, external=(), import_roots=(), workspace=None):
    """Return source paths relative to workspace (or root for a local closure).

    Additional import roots are explicit and must stay inside the workspace.
    Ambiguous local modules fail instead of depending on sys.path ordering.
    """
    root = Path(root).resolve(strict=True)
    base = Path(workspace).resolve(strict=True) if workspace is not None else root
    roots = [root]
    for extra in import_roots:
        path = Path(extra).absolute()
        if path.resolve(strict=True) != path or not path.is_relative_to(base):
            raise ClosureError(f'invalid or symlinked import root: {extra}')
        roots.append(path)
    roots = tuple(dict.fromkeys(roots))
    if not root.is_relative_to(base):
        raise ClosureError('import root must be inside the workspace')
    external = frozenset(external)
    seen = set()
    namespaces = set()

    def kind(path):
        if path.is_symlink():
            raise ClosureError(f'symlink in import closure: {path}')
        if path.is_file():
            return 'file'
        if path.is_dir():
            return 'directory'
        if path.exists():
            raise ClosureError(f'unsupported import path: {path}')
        return None

    def checked_file(relative):
        path = Path(relative)
        if path.is_absolute() or not path.parts or any(p in ('.', '..') for p in path.parts):
            raise ClosureError(f'invalid source path: {relative}')
        current = base
        for part in path.parts[:-1]:
            current /= part
            if kind(current) != 'directory':
                raise ClosureError(f'missing source directory: {current}')
        current /= path.parts[-1]
        if kind(current) != 'file' or current.suffix != '.py':
            raise ClosureError(f'not a regular Python source: {current}')
        return current

    def resolve_in(import_root, parts):
        """Return (source files, is_package), or None for absent modules."""
        current = import_root
        files = []
        for index, part in enumerate(parts):
            if not part.isidentifier():
                raise ClosureError(f'invalid module name: {part}')
            directory = current / part
            module = current / (part + '.py')
            directory_kind = kind(directory)
            initializer = directory / '__init__.py'
            if directory_kind == 'directory' and kind(initializer) == 'file':
                files.append(initializer)
                current = directory
            elif kind(module) == 'file':
                if index != len(parts) - 1:
                    return None
                return files + [module], False
            elif directory_kind == 'directory':
                current = directory  # implicit namespace package
                namespaces.add(current.relative_to(base).as_posix())
            else:
                return None
        return files, True

    def resolve(parts):
        found = [value for import_root in roots
                 if (value := resolve_in(import_root, parts)) is not None]
        if len(found) > 1:
            raise ClosureError(f'ambiguous import across roots: {".".join(parts)}')
        return found[0] if found else None

    def package_parts(path):
        owner = max((r for r in roots if path.is_relative_to(r)), key=lambda r: len(r.parts))
        return path.parent.relative_to(owner).parts

    def visit_import(parts, *, names=(), relative=False):
        found = resolve(parts)
        if found is None:
            if not relative and parts and parts[0] in external and resolve(parts[:1]) is None:
                return
            raise ClosureError(f'unresolved import: {".".join(parts)}')
        files, package = found
        for path in files:
            visit(path)
        if package:
            for name in names:
                if name == '*':
                    # Package star-imports may load children via __all__.
                    raise ClosureError(f'unsupported local package star import: {".".join(parts)}')
                child = resolve(parts + (name,))
                if child is not None:
                    for path in child[0]:
                        visit(path)
                elif not files or package_parts(files[-1]) != parts or files[-1].name != '__init__.py':
                    # A namespace package cannot define attributes itself.
                    raise ClosureError(f'unresolved namespace import: {".".join(parts + (name,))}')
                # Regular packages may export ordinary attributes from __init__.

    def visit(path):
        relative = path.relative_to(base).as_posix()
        if relative in seen:
            return
        checked_file(relative)
        seen.add(relative)
        with tokenize.open(path) as source:
            tree = ast.parse(source.read(), filename=relative)
        package = package_parts(path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    visit_import(tuple(alias.name.split('.')))
            elif isinstance(node, ast.ImportFrom):
                parts = tuple(node.module.split('.')) if node.module else ()
                if node.level:
                    if node.level > len(package):
                        raise ClosureError(f'relative import beyond package: {relative}:{node.lineno}')
                    parts = package[:len(package) - node.level + 1] + parts
                visit_import(parts, names=tuple(a.name for a in node.names), relative=bool(node.level))
            elif isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id == '__import__'
                or isinstance(node.func, ast.Attribute) and node.func.attr == 'import_module'
            ):
                raise ClosureError(f'dynamic import requires explicit review: {relative}:{node.lineno}')

    path = checked_file((root.relative_to(base) / entry).as_posix())
    if path.parent != root:
        raise ClosureError('entry must be a script directly under the import root')
    visit(path)
    # The Nix selector preserves directories only when they contain selected
    # regular files. A bare namespace import with no selected descendants
    # cannot be represented by that source format.
    for namespace in sorted(namespaces):
        if not any(name.startswith(namespace + '/') for name in seen):
            raise ClosureError(f'namespace has no selected source files: {namespace}')
    return sorted(seen)


def source_paths(workspace, entry, *, external=(), import_roots=()):
    """Resolve a repository entry and explicit repository-relative import roots."""
    workspace = Path(workspace).resolve(strict=True)
    entry = Path(entry)
    if entry.is_absolute() or '..' in entry.parts or not entry.parts:
        raise ClosureError(f'invalid repository-relative entry: {entry}')
    root = workspace / entry.parent
    if root.resolve() != root:
        raise ClosureError(f'symlink in import root: {root}')
    for path in map(Path, import_roots):
        if path.is_absolute() or '..' in path.parts:
            raise ClosureError(f'invalid repository-relative import root: {path}')
    paths = discover(root, entry.name, external=external, workspace=workspace,
                     import_roots=[workspace / path for path in import_roots])
    if not all(re.fullmatch(r'[A-Za-z0-9_./-]+', name) for name in paths):
        raise ClosureError('Nix inputs require simple repository-relative paths')
    return paths


def render_nix_inputs(workspace, entry, *, external=(), import_roots=()):
    """Render a deterministic Nix list of repository-relative source paths."""
    paths = source_paths(workspace, entry, external=external, import_roots=import_roots)
    return ('# Generated by platform/fpgatool/generate_inputs.py; do not edit.\n[\n'
            + ''.join('  ' + json.dumps(name) + '\n' for name in paths) + ']\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('entry')
    parser.add_argument('--external', action='append', default=[])
    parser.add_argument('--import-root', action='append', default=[],
                        help='additional repository-relative import root (requires --nix-design)')
    parser.add_argument('--nix-design', action='store_true',
                        help='emit a Nix design declaration; root must be repository-relative')
    args = parser.parse_args()
    if args.nix_design:
        prefix = args.root.as_posix()
        entry = (args.root / args.entry).as_posix()
        paths = source_paths(Path.cwd(), entry, external=args.external, import_roots=args.import_root)
        if (args.root.is_absolute() or '..' in args.root.parts
                or not all(re.fullmatch(r'[A-Za-z0-9_./-]+', name)
                           for name in [prefix, entry, *paths])):
            parser.error('--nix-design requires simple repository-relative paths')
        print('# Static Python closure; verified by the target-modules check.')
        print('{\n  entry = ' + json.dumps(entry) + ';\n  inputs = [')
        for name in paths:
            print('    ' + json.dumps(name))
        print('  ];\n}')
    else:
        if args.import_root:
            parser.error('--import-root requires --nix-design')
        files = discover(args.root, args.entry, external=args.external)
        print(json.dumps(files, indent=2))


if __name__ == '__main__':
    main()
