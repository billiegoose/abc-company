"""RDC1: Rounded Demand-driven Composition, version 1."""
import struct
from dataclasses import dataclass

from fpga.demand_compile import EDGES_OFFSET, HEIGHT, PALETTE_OFFSET, TEXTS_OFFSET, WIDTH
from fpga.font_v2 import load_scene_font
from fpga.demand_curve_layout import RDC1_CURVES, RDC2_CURVES

MAGIC = int.from_bytes(b'RDC1', 'little')
FILENAME = 'rounded-scene.bin'
CURVES_OFFSET = 0x1500
CURVE_WORDS = RDC1_CURVES.words
RDC2_MAGIC = int.from_bytes(b'RDC2', 'little')
RDC2_CURVE_WORDS = RDC2_CURVES.words
RDC2_CODEPOINTS_OFFSET = CURVES_OFFSET + RDC2_CURVE_WORDS
RDC2_MAX_LENGTH = RDC2_CODEPOINTS_OFFSET + 4*4095
CODEPOINTS_OFFSET = CURVES_OFFSET + CURVE_WORDS
MAX_LENGTH = CODEPOINTS_OFFSET + 4*4095
LEFT_STEP = 3


@dataclass(frozen=True)
class RoundedImage:
    palette: tuple
    entrants: tuple
    texts: tuple
    codepoints: tuple
    deltas: tuple
    font_layout: int
    version: int = 1

    def to_bytes(self):
        if self.version == 1:
            magic, layout = MAGIC, RDC1_CURVES
        elif self.version == 2:
            magic, layout = RDC2_MAGIC, RDC2_CURVES
        else:
            raise ValueError('Unsupported rounded scene version')
        cp_offset = CURVES_OFFSET + layout.words
        if (len(self.deltas) > layout.words or
                any(not 0 <= d <= layout.max_left_step for d in self.deltas) or
                any(self.deltas[:layout.pair_words])):
            raise ValueError('Invalid rounded curve table')
        data = bytearray(cp_offset + 4*len(self.codepoints))
        struct.pack_into('<64H', data, PALETTE_OFFSET, *self.palette)
        struct.pack_into(f'<{len(self.entrants)}Q', data, EDGES_OFFSET, *self.entrants)
        for i, word in enumerate(self.texts):
            start = TEXTS_OFFSET + 9*i
            data[start:start+9] = word.to_bytes(9, 'little')
        data[CURVES_OFFSET:cp_offset] = bytes(self.deltas).ljust(layout.words, b'\0')
        struct.pack_into(f'<{len(self.codepoints)}I', data, cp_offset, *self.codepoints)
        counts = len(self.entrants), len(self.texts), len(self.codepoints)
        checksum = (self.font_layout + sum(counts) + sum(data[PALETTE_OFFSET:])) & 0xffffffff
        struct.pack_into('<9I', data, 0, magic, WIDTH | HEIGHT << 16, 0, *counts,
                         checksum, len(data), self.font_layout)
        return bytes(data)


def compile_rounded_scene(scene, font=None, *, version=1):
    from compiler.engine import canvas_size
    if version not in (1, 2):
        raise ValueError('Unsupported rounded scene version')
    layout = RDC1_CURVES if version == 1 else RDC2_CURVES
    if canvas_size(scene) != (WIDTH, HEIGHT):
        raise ValueError(f'RDC{version} requires 1920 x 1080')
    if scene.get('paletteEvents'):
        raise ValueError(f'RDC{version} requires a constant palette')
    from fpga.demand_curve_compile import compile_curve_scene
    font = load_scene_font(scene) if font is None else font
    compiled = compile_curve_scene(scene, font, left_step=layout.max_left_step, layout=layout)
    verify_composition_budget(scene, font)
    image = compiled.image
    return RoundedImage(image.palette, compiled.entrants, image.texts, image.codepoints,
                        compiled.deltas, image.font_layout, version)


def verify_composition_budget(scene, font):
    """Reserve 20 of the 1,100 renderer clocks for the row handoff."""
    from fpga.composition_cost import CompositionWork
    from scripts.rounded_pixel_reference import RoundedPixelReference

    reference = RoundedPixelReference(scene, font)
    tokens = [text['end']-text['first'] for text in reference.descriptors]
    for row in range(HEIGHT):
        instructions = reference.instructions(row)
        text_count = unicode_count = packet_bound = 0
        for ins in instructions:
            width = ins.right-ins.left
            packets = (width+7)//8
            if ins.op == 'TEXT':
                text_count += 1
                count = tokens[ins.node.key]
                unicode_count += count
                packets = min(width, packets+count)
            packet_bound += packets
        work = CompositionWork(len(reference.endpoints(row)), len(instructions),
                               text_count, unicode_count, packet_bound)
        if work.candidate_clocks > 1080:
            raise ValueError(f'Rounded scene exceeds the renderer budget on row {row}')
