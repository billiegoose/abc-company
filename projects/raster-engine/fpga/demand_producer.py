# pyright: reportInvalidTypeForm=none
"""Connect span-level Y updates to the shared mixed X execution unit."""
from pypeline import *
from hardware.font_v2.types import font_v2_config_t, packed_font_config_t
from fpga.demand_y import make_demand_y, y_upload_t, bank_edge_response_t, bank_y_status_t
from fpga.demand_packed_x import execute_packed_x
from fpga.demand_x import execute_x, x_command_t, x_pixels_t


@struct
class bank_producer_status_t(NamedTuple):
    pixels: x_pixels_t
    read: uint1_t
    address: uint9_t


def make_demand_producer(image=None, shared_memory=False, *, packed=False, banked=False, descriptor_source=None):
    if banked:
        y = make_demand_y(image, shared_memory, banked=True, descriptor_source=descriptor_source)
    else:
        legacy_y = make_demand_y(image, shared_memory)

        @hw_func
        def y(row: uint11_t, count: uint10_t, upload: y_upload_t,
              start: uint1_t, cancel: uint1_t, take: uint1_t,
              frame: uint32_t, generation: uint32_t,
              response: bank_edge_response_t) -> bank_y_status_t:
            result = legacy_y(row, count, upload, start, cancel, take)
            return bank_y_status_t(output=result, read=0, address=0)
    paint = execute_packed_x if packed else execute_x
    config_t = packed_font_config_t if packed else font_v2_config_t
    word_t = uint36_t if packed else uint32_t

    @hw_func
    def produce(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
                config: config_t, ready: uint1_t,
                text_data: uint24_t, font_a: word_t, font_b: word_t,
                start: uint1_t, cancel: uint1_t, take: uint1_t,
                frame: uint32_t, generation: uint32_t,
                response: bank_edge_response_t) -> bank_producer_status_t:
        command: Reg[x_command_t]
        command_valid: Reg[uint1_t] = 0
        request_row: Reg[uint11_t] = 0
        request_frame: Reg[uint32_t] = 0
        request_generation: Reg[uint32_t] = 0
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
        source = y(local_row, local_edges, upload, local_start, local_cancel, ~saved_valid,
            request_frame, request_generation, response)
        generated = source.output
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
        request_frame = frame
        request_generation = generation
        request_edges = edge_count
        request_start = start & ready
        request_cancel = cancel | (~ready)
        request_ready = ready
        active: uint1_t = ready & (~start) & (~cancel) & (~local_start) & (~local_cancel)
        fault_kind: uint4_t = 0
        if active & generated.error:
            fault_kind = generated.fault_kind
        elif active & pixels.error:
            fault_kind = 4
        result = x_pixels_t(command_ready=0, text_address=pixels.text_address,
            font_address_a=pixels.font_address_a, font_address_b=pixels.font_address_b,
            valid=pixels.valid & active, bits=pixels.bits, count=pixels.count,
            layer=pixels.layer, background=pixels.background, x=pixels.x,
            done=pixels.done & active, error=(pixels.error | generated.error) & active,
            font_enable=pixels.font_enable & active, fault_kind=fault_kind)
        return bank_producer_status_t(pixels=result, read=source.read & active,
            address=source.address)
    if banked:
        return produce

    @hw_func
    def legacy(row: uint11_t, edge_count: uint10_t, upload: y_upload_t,
               config: config_t, ready: uint1_t,
               text_data: uint24_t, font_a: word_t, font_b: word_t,
               start: uint1_t, cancel: uint1_t, take: uint1_t) -> x_pixels_t:
        result = produce(row, edge_count, upload, config, ready, text_data,
            font_a, font_b, start, cancel, take, 0, 0,
            bank_edge_response_t(valid=0, key=0, row=0, frame=0, generation=0))
        return result.pixels
    return legacy
