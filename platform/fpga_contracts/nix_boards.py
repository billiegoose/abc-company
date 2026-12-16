"""Read the authoritative board modules using the locally pinned Nix library."""
import json
from pathlib import Path
import subprocess


class BoardError(ValueError):
    pass


def evaluate(workspace, expression):
    """Evaluate data only; no flake fetch, source-store copy or derivation build."""
    workspace = Path(workspace).resolve()
    try:
        lock = json.loads((workspace / 'flake.lock').read_text())
        nar = lock['nodes']['nixpkgs']['locked']['narHash']
        pinned = Path(subprocess.check_output(
            ['nix-store', '--print-fixed-path', '--recursive', 'sha256', nar, 'source'],
            text=True, timeout=15).strip())
        if not (pinned / 'lib/default.nix').is_file():
            raise BoardError('pinned nixpkgs library unavailable locally; provision separately')
        expr = ('let lib = import (builtins.toPath ' + json.dumps(str(pinned / 'lib')) + '); '
                'root = builtins.toPath ' + json.dumps(str(workspace)) + '; '
                'api = import (root + "/nix/lib/boards.nix") { inherit lib; }; '
                'boards = builtins.mapAttrs (_: api.hostBoard) (import (root + "/nix/boards.nix") { inherit lib; }); '
                'in ' + expression)
        return json.loads(subprocess.check_output(
            ['nix', '--extra-experimental-features', 'nix-command flakes', '--offline',
             '--option', 'eval-cache', 'false', 'eval', '--read-only', '--impure',
             '--json', '--expr', expr], text=True, timeout=60))
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        raise BoardError(f'cannot evaluate pinned Nix board configuration: {exc}') from exc


def discover(workspace):
    return evaluate(workspace, 'boards')


def board_config(workspace, name):
    boards = discover(workspace)
    if name not in boards:
        raise BoardError(f'unknown board {name!r}; available boards: {", ".join(sorted(boards))}')
    return {**boards[name], '_name': name}
