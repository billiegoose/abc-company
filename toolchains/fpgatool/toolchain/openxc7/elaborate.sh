#!/usr/bin/env bash
set -euo pipefail
stage_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
if [ "${1:-}" = --isolated ]; then
  shift
  exec python3 -I "$stage_dir/stage.py" elaborate "$@"
fi

if [ "$#" -lt 6 ] || [ "$#" -gt 8 ]; then
  echo "usage: elaborate.sh PIPELINEC_DIR SOURCE OUT_DIR CONSTRAINTS PART CHIPDB_NAME [--comb] [--vivado|--fixed-only]" >&2
  exit 2
fi

pipelinec_dir="$1"
source_file="$2"
out_dir="$3"
constraints_rel="$4"
part="$5"
chipdb_name="$6"
shift 6
comb=false
vivado=false
fixed=false
for option; do
  case "$option" in
    --comb) comb=true ;;
    --vivado) vivado=true ;;
    --fixed-only) fixed=true ;;
    *) echo "unknown elaborate.sh option: $option" >&2; exit 2 ;;
  esac
done
if $fixed && { ! $comb || $vivado; }; then
  echo "--fixed-only requires --comb OpenXC7" >&2; exit 2
fi

: "${FPGA_TOOL_PIPELINEC_PYTHON:?missing pinned PipelineC Python from Nix shell}"
constraints="${FPGA_STAGE_SOURCE_ROOT:-/workspace}/$constraints_rel"
[[ "$constraints_rel" != /* ]] || constraints="$constraints_rel"

[ -f "$source_file" ] || { echo "design not found: $source_file" >&2; exit 1; }
[ -f "$constraints" ] || { echo "constraints not found: $constraints" >&2; exit 1; }
if ! $vivado; then
  : "${FPGA_TOOL_CHIPDB_DIR:?missing generated chipdb from Nix shell}"
  : "${PRJXRAY_DB_DIR:?missing Project X-Ray DB from OpenXC7 Nix shell}"
  export OPENXC7_CHIPDB="$FPGA_TOOL_CHIPDB_DIR/$chipdb_name"
  [ -f "$OPENXC7_CHIPDB" ] || { echo "chipdb not found: $OPENXC7_CHIPDB" >&2; exit 1; }
fi

test ! -e "$out_dir/pipelinec"
mkdir "$out_dir/pipelinec"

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
  chmod u+w "$compat_dir/src/$module"
done
# Expose PipelineC's existing asynchronous-wire support to Pypeline and
# accept clock primitives with no register-to-register characterization path.
# Apply to disposable module copies; never modify the pinned checkout.
if [ "${FPGA_STAGE_PREPATCHED:-0}" != 1 ]; then
patch --batch --forward -p1 -d "$compat_dir" < "$stage_dir/../patches/"pypeline-native-clock-wires.patch
# Keep synthetic BoolOp truthiness comparisons distinct from real comparisons
# that occupy the same source span.
patch --batch --forward -p1 -d "$compat_dir" < "$stage_dir/../patches/"pypeline-boolop-instance-names.patch
# Keep throughput-sweep snapshots from duplicating the compiled logic graph.
patch --batch --forward -p1 -d "$compat_dir" < "$stage_dir/../patches/"pipelinec-timing-snapshot-memory.patch
fi
export PYTHONPATH="$compat_dir/src:$pipelinec_dir/src:$pipelinec_dir/include/pypeline${PYTHONPATH:+:$PYTHONPATH}"

# PipelineC currently treats @final(syn) as one-shot even though a --comb
# synthesis build rewrites the final top after its throughput sweep.  Board
# boundary hooks (PS/2, QSPI) must therefore run again on the regenerated
# top.vhd immediately before final implementation.  Keep the pinned compiler
# checkout read-only: patch only a per-build driver copy.
pipelinec_driver="$out_dir/pipelinec-driver.py"
cp "$pipelinec_dir/src/pipelinec" "$pipelinec_driver"
chmod u+w "$pipelinec_driver"
export PYTHONDONTWRITEBYTECODE=1
"$FPGA_TOOL_PIPELINEC_PYTHON" - "$pipelinec_driver" "$vivado" <<'PYDRIVER'
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()
old = 'if _syn_final_hooks_ran or not src_file.endswith(".py"):'
new = 'if not src_file.endswith(".py"):'
if text.count(old) != 1:
    raise SystemExit(f"expected one PipelineC final-hook guard, found {text.count(old)}")
text = text.replace(old, new, 1)
if sys.argv[2] == 'true':
    marker = '# A requested XC7 bitstream needs Project X-Ray conversion tools'
    if text.count(marker) != 1:
        raise SystemExit('Pinned compiler feature validation boundary changed')
    text = text.replace(marker, '''AUTO_PIPELINE.RAM_VALIDATE_BACKEND(parser_state)
if any(logic.mcp_tuples for logic in parser_state.FuncLogicLookupTable.values()):
    sys.exit("Vivado indicator profile does not admit MULTI_CYCLE or AUTO_MULTI_CYCLE. "
             "A board profile with reviewed setup and hold exceptions is required.")

''' + marker, 1)
path.write_text(text)
PYDRIVER

pipelinec_args=("$source_file" --part "$part" --out_dir "$out_dir/pipelinec")
if [ "${FPGA_STAGE_ISOLATED:-0}" = 1 ]; then
  pipelinec_args+=(--jobs 1)
fi
if $comb; then
  pipelinec_args+=(--comb)
fi

if $vivado; then
  export PATH="$stage_dir/../vivado/bin:$PATH"
  cp "$pipelinec_dir/src/VIVADO.py" "$compat_dir/src/"
  chmod u+w "$compat_dir/src/VIVADO.py"
  if [ "${FPGA_STAGE_PREPATCHED:-0}" != 1 ]; then
    patch --batch --forward -p1 -d "$compat_dir" < "$stage_dir/../patches/"pipelinec-vivado-local-threads.patch
  fi
  if $comb; then
    pipelinec_args+=(--no_synth)
  fi
  # The vendor tool handles characterization and the sweep. The board adapter
  # owns pin-constrained implementation and publication of the final design.
  "$FPGA_TOOL_PIPELINEC_PYTHON" "$pipelinec_driver" "${pipelinec_args[@]}" --syn_tool vivado --jobs 1
  test -s "$out_dir/pipelinec/read_vhdl.tcl"
  test -s "$out_dir/pipelinec/vhdl_files.txt"
  exit
fi
pipelinec_args+=(--syn_tool open_tools --pins "$constraints")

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
s = s.replace(old, new, 1)
# The pinned XC7 characterization template already quotes the plugin, script,
# nextpnr executable and database paths. Quote the two remaining tool paths
# at shell generation time (not their Python values, which are also used for
# filesystem probes). Match the XC7 branch precisely and fail closed on drift.
old = 'set -e\nexport GHDL_PREFIX="""\n                    + GHDL_PREFIX\n                    + f"""\n# Elab+Syn (json is output)\n{YOSYS_BIN_PATH}/yosys'
new = 'set -e\nexport GHDL_PREFIX="""\n                    + shlex.quote(GHDL_PREFIX)\n                    + f"""\n# Elab+Syn (json is output)\n{shlex.quote(os.path.join(YOSYS_BIN_PATH, YOSYS_EXE))}'
if s.count(old) != 1:
    raise SystemExit('Pinned XC7 characterization shell template changed')
p.write_text(s.replace(old, new, 1))
PY_SPLIT
# Fixed-only designs retain the original zero-added-clock (or explicitly fixed
# latency) handoff without the preliminary characterization sweep. The same
# final-top interception below applies to both elaboration modes.
if $fixed; then
  pipelinec_args+=(--no_synth)
  cat >> "$pipelinec_driver" <<'PY_FIXED'

if not (args.comb and args.no_synth and SYN.PIN_CONSTRAINTS_FILE):
    raise SystemExit('Fixed elaboration contract changed')
if comb_timing_params is None:
    comb_timing_params = AUTO_PIPELINE.MultiMainTimingParams()
    comb_timing_params.TimingParamsLookupTable = AUTO_PIPELINE.GET_ZERO_ADDED_CLKS_TIMING_PARAMS_LOOKUP(parser_state)
SYN.GENERATE_FINAL_BITSTREAM(parser_state, comb_timing_params)
PY_FIXED
fi
export PIPELINEC_OPEN_TOOLS_SEED=1
"$FPGA_TOOL_PIPELINEC_PYTHON" "$pipelinec_driver" "${pipelinec_args[@]}"
test -s "$out_dir/pipelinec/top/top_yosys.ys"
test -s "$out_dir/pipelinec/top/top.sh"
test -f "$out_dir/pipelinec/clocks.py"
