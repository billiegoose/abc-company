"""JSON stdin/stdout bridge for the pure-Python rectangle engine.

Input: {"scene": {"palette": [...], "shapes": [...], "paletteEvents": [...]}}
Output: the same execution-result schema as the JavaScript backend, including
indexed pixel rows, X instruction snapshots, Y bytecode and mutation traces.

No third-party Python packages required.
"""

import json
import sys
from compiler.engine import canvas_size, rasterize
from fpga.font_v2 import scene_font_name


def run(payload: dict) -> dict:
    width, height = canvas_size(payload['scene'])
    backend = payload.get('backend', 'python')
    scene_font_name(payload['scene'])
    if backend == 'demand':
        from fpga.demand_preview import rasterize as render_demand
        result = render_demand(dict(payload['scene'], width=width, height=height))
    else:
        result = rasterize(payload['scene'])
    for scanline in result['scanlines']:
        scanline['row'] = list(scanline['row'])
    return dict(**result, width=width, height=height, backend=backend)


def main() -> None:
    try:
        result = run(json.load(sys.stdin))
        json.dump(result, sys.stdout, separators=(',', ':'))
    except Exception as exc:
        print(f'Python raster backend: {exc}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
