#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 6 ] || [ "$#" -gt 7 ]; then
  echo "usage: build-pipelinec.sh PIPELINEC_DIR SOURCE OUT_DIR CONSTRAINTS PART CHIPDB_NAME [--comb]" >&2
  exit 2
fi

pipelinec_dir="$1"
source_file="$2"
out_dir="$3"
constraints_rel="$4"
part="$5"
chipdb_name="$6"
comb_arg="${7:-}"
if [ -n "$comb_arg" ] && [ "$comb_arg" != "--comb" ]; then
  echo "unknown build-pipelinec.sh option: $comb_arg" >&2
  exit 2
fi

: "${FPGA_TOOL_PIPELINEC_PYTHON:?missing pinned PipelineC Python from Nix shell}"
: "${FPGA_TOOL_CHIPDB_DIR:?missing generated chipdb from Nix shell}"
: "${PRJXRAY_DB_DIR:?missing Project X-Ray DB from OpenXC7 Nix shell}"

chipdb="$FPGA_TOOL_CHIPDB_DIR/$chipdb_name"
constraints="/workspace/$constraints_rel"

[ -f "$source_file" ] || { echo "design not found: $source_file" >&2; exit 1; }
[ -f "$constraints" ] || { echo "constraints not found: $constraints" >&2; exit 1; }
[ -f "$chipdb" ] || { echo "chipdb not found: $chipdb" >&2; exit 1; }

test ! -e "$out_dir/pipelinec"
mkdir "$out_dir/pipelinec"

export OPENXC7_CHIPDB="$chipdb"
# PipelineC caches measured synthesis data under one cache root. Keep that
# cache in the writable per-design build tree because the pinned compiler
# checkout is mounted read-only.
export PYPELINEC_CACHE_DIR="$out_dir/cache"
export FPGATOOL_FINAL_TOP_VHDL="$out_dir/pipelinec/top/top.vhd"

# The source lives outside PipelineC, so make its reusable Pypeline library and
# board modules importable without making host PYTHONPATH part of the contract.
compat_dir="$out_dir/pipelinec-compat"
mkdir -p "$compat_dir/src"
# pypeline_sim prepends its own directory to sys.path, so keep its unmodified
# copy beside the patched modules as well.
for module in pypeline.py PY_TO_LOGIC.py OPEN_TOOLS.py pypeline_sim.py AUTO_PIPELINE.py; do
  cp "$pipelinec_dir/src/$module" "$compat_dir/src/$module"
done
# Expose PipelineC's existing asynchronous-wire support to Pypeline and
# accept clock primitives with no register-to-register characterization path.
# Apply to disposable module copies; never modify the pinned checkout.
patch --batch --forward -p1 -d "$compat_dir" < /workspace/toolchain/patches/pypeline-native-clock-wires.patch
# Keep synthetic BoolOp truthiness comparisons distinct from real comparisons
# that occupy the same source span.
patch --batch --forward -p1 -d "$compat_dir" < /workspace/toolchain/patches/pypeline-boolop-instance-names.patch
# Keep throughput-sweep snapshots from duplicating the compiled logic graph.
patch --batch --forward -p1 -d "$compat_dir" < /workspace/toolchain/patches/pipelinec-timing-snapshot-memory.patch
export PYTHONPATH="$compat_dir/src:$pipelinec_dir/src:$pipelinec_dir/include/pypeline${PYTHONPATH:+:$PYTHONPATH}"

# PipelineC currently treats @final(syn) as one-shot even though a --comb
# synthesis build rewrites the final top after its throughput sweep.  Board
# boundary hooks (PS/2, QSPI) must therefore run again on the regenerated
# top.vhd immediately before final implementation.  Keep the pinned compiler
# checkout read-only: patch only a per-build driver copy.
pipelinec_driver="$out_dir/pipelinec-driver.py"
cp "$pipelinec_dir/src/pipelinec" "$pipelinec_driver"
"$FPGA_TOOL_PIPELINEC_PYTHON" - "$pipelinec_driver" <<'PYDRIVER'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
old = 'if _syn_final_hooks_ran or not src_file.endswith(".py"):'
new = 'if not src_file.endswith(".py"):'
if text.count(old) != 1:
    raise SystemExit(f"expected one PipelineC final-hook guard, found {text.count(old)}")
path.write_text(text.replace(old, new, 1))
PYDRIVER

pipelinec_args=(
  "$source_file"
  --syn_tool open_tools
  --part "$part"
)
if [ "$comb_arg" = "--comb" ]; then
  pipelinec_args+=(--comb)
fi
pipelinec_args+=(
  --pins "$constraints"
  --out_dir "$out_dir/pipelinec"
)

# Intercept only the final pin-constrained implementation, never the sweep's
# characterization routes. The pinned driver emits top.sh/top_yosys.ys first.
"$FPGA_TOOL_PIPELINEC_PYTHON" - "$compat_dir/src/OPEN_TOOLS.py" <<'PY_SPLIT'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
old = '        C_TO_LOGIC.GET_SHELL_CMD_OUTPUT(syn_imp_bash_cmd, cwd=output_directory)'
new = '        if xc7_final_top:\n            print("Final synthesis inputs generated; stopping before implementation.", flush=True)\n            raise SystemExit(0)\n' + old
if s.count(old) != 1:
    raise SystemExit('Pinned final implementation boundary changed')
p.write_text(s.replace(old, new, 1))
PY_SPLIT
export PIPELINEC_OPEN_TOOLS_SEED=1
"$FPGA_TOOL_PIPELINEC_PYTHON" "$pipelinec_driver" "${pipelinec_args[@]}"
test -s "$out_dir/pipelinec/top/top_yosys.ys"
test -s "$out_dir/pipelinec/top/top.sh"
test -f "$out_dir/pipelinec/clocks.py"
