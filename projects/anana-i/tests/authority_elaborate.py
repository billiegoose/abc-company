"""As-written canonical elaboration using the pinned simulation compiler."""
from pathlib import Path
import shlex
import sys
import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN


def elaborate(folder):
    SYN.SYN_OUTPUT_DIRECTORY = str(folder / 'vhdl')
    SYN.TOP_LEVEL_MODULE = 'top'
    SYN.SYN_TOOL = SYN.GET_TOOL_MODULE('pyrtl')
    source = Path(__file__).parent / 'fixtures/authority_boundary.py'
    state = PY_TO_LOGIC.PARSE_FILE(str(source))
    C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
    SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state), state)
    return shlex.split((folder / 'vhdl/vhdl_files.txt').read_text())


if __name__ == '__main__':
    elaborate(Path(sys.argv[1]))
