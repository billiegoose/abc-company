"""Pixel verification of demand-driven HDL captures from serialized RD03."""
from fpga.demand import Program, TextRenderer, execute
from fpga.demand_compile import decode_scene, reference_scene
from compiler.verify_capture import read_capture
from fpga.font_v2 import load_font


def compare(binary, screenshot, font=None):
    image = decode_scene(binary)
    program = Program(reference_scene(image))
    renderer = TextRenderer(program.buffers, load_font() if font is None else font)
    actual = read_capture(screenshot)
    colors = [bytes((((c >> 8) & 15)*17, ((c >> 4) & 15)*17, (c & 15)*17)) for c in image.palette]
    for y in range(1080):
        program.advance(y)
        expected = b''.join(colors[i] for i in execute(program.instructions(), renderer))
        row = actual[y*5760:(y+1)*5760]
        if row != expected:
            x = next(x for x in range(1920) if row[x*3:x*3+3] != expected[x*3:x*3+3])
            raise ValueError(f'Demand HDL differs at ({x}, {y}): '
                             f'{tuple(row[x*3:x*3+3])} vs {tuple(expected[x*3:x*3+3])}')
        renderer.evaluations.clear()
    return 'All 2,073,600 demand-driven HDL pixels match the independent reference'
