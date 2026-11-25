# pyright: reportInvalidTypeForm=none
"""Connect span-level Y updates to the shared mixed X execution unit."""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t, packed_font_config_t
from fpga.demand_y import make_demand_y, y_upload_t
from fpga.demand_packed_x import execute_packed_x
from fpga.demand_x import execute_x, x_command_t, x_pixels_t


def make_demand_producer(image=None, shared_memory=False, *, packed=False):
    y = make_demand_y(image, shared_memory)
    paint = execute_packed_x if packed else execute_x
    config_t = packed_font_config_t if packed else font_v2_config_t
    word_t = uint36_t if packed else uint32_t

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                config: config_t, ready: uint1_t,
                text_data: uint24_t, font_a: word_t, font_b: word_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t) -> x_pixels_t:
        command: Reg[x_command_t]
        command_valid: Reg[uint1_t] = 0
        request_row: Reg[uint11_t] = 0
        request_edges: Reg[uint10_t] = 0
        request_start: Reg[uint1_t] = 0
        request_cancel: Reg[uint1_t] = 1
        request_ready: Reg[uint1_t] = 0
        saved_command: x_command_t = command
        saved_valid: uint1_t = command_valid
        local_row: uint11_t = request_row
        local_edges: uint10_t = request_edges
        local_start: uint1_t = request_start
        local_cancel: uint1_t = request_cancel
        local_ready: uint1_t = request_ready
        # A one-entry elastic boundary keeps Y ownership decoding out of X's
        # memory requests and backpressure paths. Both actors run every clock.
        generated = y(local_row, local_edges, upload, local_start, local_cancel, ~saved_valid)
        pixels = paint(saved_command, saved_valid, config, local_ready,
            text_data, font_a, font_b, uint11_t(1920), local_start, local_cancel, take)
        if saved_valid & pixels.command_ready:
            command_valid = 0
        if not saved_valid:
            # The payload is irrelevant while empty. Capture it independently
            # of the downstream valid/cancel logic so that only the one-bit
            # slot tag depends on the Y interpreter's output-valid decision.
            command = generated.command
        if generated.valid & (~saved_valid):
            command_valid = 1
        if start | cancel | (~ready) | local_start | local_cancel:
            command_valid = 0
        request_row = row
        request_edges = edge_count
        request_start = start & ready
        request_cancel = cancel | (~ready)
        request_ready = ready
        active: uint1_t = ready & (~start) & (~cancel) & (~local_start) & (~local_cancel)
        return x_pixels_t(command_ready=0, text_address=pixels.text_address,
            font_address_a=pixels.font_address_a, font_address_b=pixels.font_address_b,
            valid=pixels.valid & active, bits=pixels.bits, count=pixels.count,
            layer=pixels.layer, background=pixels.background, x=pixels.x,
            done=pixels.done & active, error=(pixels.error | generated.error) & active,
            font_enable=pixels.font_enable & active)
    return produce
