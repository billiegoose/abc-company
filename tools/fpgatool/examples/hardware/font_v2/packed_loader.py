# pyright: reportInvalidTypeForm=none
"""Adapt the live RFV2 loader to a writable 36-bit render-time font."""
from pypeline import *
from hardware.font_v2.loader import DEFAULT_FONT_FILENAME, make_font_loader, font_v2_load_t
from hardware.font_v2.repack import repack_font, supports_packed_font, repack_result_t, packed_config_fields
from hardware.font_v2.types import packed_font_config_t

repack_response: Wire[uint36_t]
repack_request: Wire[repack_result_t]
fallback_crop_high: Wire[uint3_t]


@hw_func
def finish_copy(parsed: font_v2_load_t, active: uint1_t, abort: uint1_t) -> repack_result_t:
    converted: repack_result_t = repack_font(parsed, repack_response, active, abort)
    repack_request = converted
    fallback_crop_high = converted.fallback_crop_high
    return converted


def make_packed_loader():
    return make_font_loader(DEFAULT_FONT_FILENAME, finish_copy=finish_copy,
                            validate_copy=supports_packed_font)


load_packed_font = make_packed_loader()


@hw_func
def packed_config(loaded: font_v2_load_t) -> packed_font_config_t:
    return packed_config_fields(loaded.config, fallback_crop_high)
