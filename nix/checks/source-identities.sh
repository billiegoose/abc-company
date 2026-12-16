#!/usr/bin/env bash
# Run on a host with the pinned flake inputs available. No FPGA hardware.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
root=$PWD
scratch=$(mktemp -d)
scratch=$(cd "$scratch" && pwd -P)
trap 'rm -rf "$scratch"' EXIT
# Materialize two independent snapshots of the selected files, not full worktrees.
# The actual Nix paths must be identical across different directory names.
for name in blink raster compilerTests; do
  manifest=$(nix eval --offline --no-write-lock-file --json ".#lib.sources.manifests.$name")
  python3 - "$scratch" "$manifest" <<'PY'
import json, pathlib, shutil, sys
for dest in ('a', 'b', 'excluded', 'included'):
    for rel in json.loads(sys.argv[2]):
        target = pathlib.Path(sys.argv[1]) / dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(rel, target)
PY
  source_id() {
    nix eval --offline --no-write-lock-file --no-eval-cache --raw --impure --expr "toString ((builtins.getFlake \"git+file://$root\").lib.sources.$name (builtins.toPath \"$scratch/$1\"))"
  }
  a=$(source_id a); b=$(source_id b)
  test "$a" = "$b"
  python3 - "$a" "$manifest" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
actual = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
assert actual == sorted(set(json.loads(sys.argv[2]))), (actual, sys.argv[2])
PY
  mkdir -p "$scratch/excluded/platform/fpgatool/build" "$scratch/excluded/platform/fpgatool/.venv" "$scratch/excluded/projects/asgard" "$scratch/excluded/.git" "$scratch/excluded/.pgc"
  for file in platform/fpgatool/build/generated.py platform/fpgatool/.venv/secret.py projects/asgard/unrelated.py .git/config .pgc/state platform/fpgatool/nix_targets.py platform/fpgatool/applepie.py platform/fpgatool/nix_execution.py; do
    printf 'not an input\n' > "$scratch/excluded/$file"
  done
  for file in hardware/python/unrelated.py hardware/boards/basys3/python/unrelated.py platform/fpgatool/examples/unrelated.py; do
    mkdir -p "$scratch/excluded/${file%/*}"
    printf "# unrelated source\n" > "$scratch/excluded/$file"
  done
  test "$a" = "$(source_id excluded)"
  first=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])[0])' "$manifest")
  printf '\n# changed design input\n' >> "$scratch/included/$first"
  test "$a" != "$(source_id included)"
  rm "$scratch/included/$first"
  ln -s "$scratch/a/$first" "$scratch/included/$first"
  if source_id included >/dev/null 2>&1; then
    echo "symlink input unexpectedly accepted: $first" >&2; exit 1
  fi
  # Reject a symlink in an intermediate component, not just at the leaf.
  parent=${first%/*}
  rm -rf "$scratch/included/$parent"
  ln -s "$scratch/a/$parent" "$scratch/included/$parent"
  if source_id included >/dev/null 2>&1; then
    echo "symlink parent unexpectedly accepted: $parent" >&2; exit 1
  fi
  echo "$name: identical snapshots, excluded files stable, included file invalidates, file and directory symlinks rejected"
  rm -rf "$scratch/a" "$scratch/b" "$scratch/excluded" "$scratch/included"
done
