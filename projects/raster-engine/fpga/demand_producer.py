# pyright: reportInvalidTypeForm=none
"""Connect span-level Y updates to the shared mixed X execution unit."""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t
from fpga.demand_y import make_demand_y, y_upload_t
from fpga.demand_x import execute_x, x_command_t, x_pixels_t


def make_demand_producer(image=None):
    y = make_demand_y(image)

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                config: font_v2_config_t, ready: uint1_t,
                text_data: uint24_t, font_a: uint32_t, font_b: uint32_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t) -> x_pixels_t:
        command: Reg[x_command_t]
        command_valid: Reg[uint1_t] = 0
        saved_command: x_command_t = command
        saved_valid: uint1_t = command_valid
        # A one-entry elastic boundary keeps Y ownership decoding out of X's
        # memory requests and backpressure paths. Both actors run every clock.
        generated = y(row, edge_count, upload, start, cancel | (~ready), ~saved_valid)
        pixels = execute_x(saved_command, saved_valid, config, ready,
            text_data, font_a, font_b, uint11_t(1920), start, cancel, take)
        if saved_valid & pixels.command_ready:
            command_valid = 0
        if generated.valid & (~saved_valid):
            command = generated.command
            command_valid = 1
        if start | cancel | (~ready):
            command_valid = 0
        return x_pixels_t(command_ready=0, text_address=pixels.text_address,
            font_address_a=pixels.font_address_a, font_address_b=pixels.font_address_b,
            valid=pixels.valid, bits=pixels.bits, count=pixels.count,
            layer=pixels.layer, background=pixels.background, x=pixels.x,
            done=pixels.done, error=(pixels.error | generated.error) & (~start) & (~cancel))
    return produce
