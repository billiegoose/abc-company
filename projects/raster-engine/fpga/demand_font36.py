# pyright: reportInvalidTypeForm=none
"""Static font adapter for the Raster glyph timing probe."""
from pypeline import *
from hardware.font_v2.packed_renderer import packed_reader_t, read_packed_glyph_row
from hardware.font_v2.types import packed_font_config_t


def packed_probe_config(font):
    return packed_font_config_t(metadata_base=0, rows_base=font.rows_base,
        kerning_base=font.kerning_base, patterns_base=font.patterns_base,
        direct_map_base=font.direct_map_base, direct_first=font.direct_first,
        fallback_crop_high=font.fallback_crop_high, spacing=font.spacing)


def make_packed_reader(font):
    config = packed_probe_config(font)

    @hw_func
    def render(text_data: uint24_t, font_a: uint36_t, font_b: uint36_t,
               y: uint6_t, first: uint12_t, limit: uint12_t, origin: int13_t,
               start: uint1_t, stop: uint1_t, take: uint1_t) -> packed_reader_t:
        return read_packed_glyph_row(config, text_data, font_a, font_b, y, first, limit,
                                    origin, start, stop, take, uint1_t(1))

    return render
