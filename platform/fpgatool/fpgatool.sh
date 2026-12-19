#!/usr/bin/env bash
set -euo pipefail

# Follow symlinks so ~/bin/fpgatool works regardless of the working directory.
SOURCE="${BASH_SOURCE[0]}"
while [[ -L "$SOURCE" ]]; do
    DIR="$(CDPATH= cd -- "$(dirname -- "$SOURCE")" && pwd -P)"
    LINK="$(readlink "$SOURCE")"
    if [[ "$LINK" = /* ]]; then
        SOURCE="$LINK"
    else
        SOURCE="$DIR/$LINK"
    fi
done
ROOT="$(CDPATH= cd -- "$(dirname -- "$SOURCE")" && pwd -P)"
# ANANA parser/status validation works even before setup; physical USB uses
# the pinned native dependencies when installed.
if [[ "${1:-}" == anana ]]; then
    PYTHON="$ROOT/.venv/bin/python"
    if [[ ! -x "$PYTHON" ]]; then PYTHON=python3; fi
    exec "$PYTHON" -B "$ROOT/fpgatool.py" "$@"
fi
# Nix build adapters only need the standard library; fresh task worktrees
# need not duplicate the native Python simulation environment.
if [[ "${1:-}" == build || "${1:-}" == build-prod || "${1:-}" == run || "${1:-}" == targets || "${1:-}" == describe || "${1:-}" == analyze || "${1:-}" == storage || "${1:-}" == lease || "${1:-}" == capture || "${1:-}" == load || "${1:-}" == program ]]; then
    exec python3 -B "$ROOT/fpgatool.py" "$@"
fi
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" || ( "${1:-}" == build && ( "${2:-}" == "--help" || "${2:-}" == "-h" ) ) ]]; then
    exec python3 -B "$ROOT/fpgatool.py" "$@"
fi
PYTHON="$ROOT/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
    echo "fpgatool: missing virtual environment: $PYTHON" >&2
    echo "Initialize it with: uv venv --python 3.12 '$ROOT/.venv'" >&2
    exit 1
fi
exec "$PYTHON" -B "$ROOT/fpgatool.py" "$@"
