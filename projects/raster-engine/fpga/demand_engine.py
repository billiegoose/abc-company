# pyright: reportInvalidTypeForm=none
"""Demand-driven Y/X producer, packet buffers and scanline ownership."""
from pypeline import *
from vga.types import vga_timing_signals_t
from hardware.font_v2.loader import font_v2_load_t
from fpga.loader import load_t
from hardware.font_v2.types import packed_font_config_t
from fpga.pingpong import (schedule_pipelined, decode_schedule, schedule_timing_t,
                          y_result_t, y_job_t)
from fpga.scanout import scanout_t
from fpga.demand_y import y_upload_t
from fpga.demand_producer import make_demand_producer
from fpga.demand_x import x_pixels_t
from fpga.demand_pixels import make_packet_scanout


@struct
class demand_output_t(NamedTuple):
    scanout: scanout_t
    text_address: uint12_t
    font_address_a: uint10_t
    font_address_b: uint10_t
    deadline: uint1_t
    invalid: uint1_t
    busy: uint1_t
    font_enable: uint1_t = 0


@struct
class demand_font_t(NamedTuple):
    config: packed_font_config_t
    ready: uint1_t

def make_demand_engine(image=None, shared_memory=False, *, packed=False):
    producer = make_demand_producer(image, shared_memory, packed=packed)
    font_t = demand_font_t if packed else font_v2_load_t
    word_t = uint36_t if packed else uint32_t
    draw = make_packet_scanout(None if image is None else image.palette, shared_memory)

    @hw_func
    def engine(sig: vga_timing_signals_t, enabled: uint1_t, edge_count: uint10_t,
               upload: y_upload_t, palette_upload: load_t, font: font_t,
               text_data: uint24_t, font_a: word_t, font_b: word_t) -> demand_output_t:
        scheduler_enabled: Reg[uint1_t] = 0
        producer_ready: Reg[uint1_t] = 0
        local_enabled: uint1_t = scheduler_enabled
        local_ready: uint1_t = producer_ready
        scheduler_enabled = enabled & font.ready
        producer_ready = local_enabled & font.ready
        pending: Reg[y_result_t]
        pending_packet: Reg[uint24_t] = 0
        producer_job: Reg[y_job_t]
        producer_packet: Reg[x_pixels_t]
        packet_job: Reg[y_job_t]
        timing: Reg[schedule_timing_t]
        beam: Reg[vga_timing_signals_t]
        render_sig: Reg[vga_timing_signals_t]
        render_load: Reg[load_t]
        render_packet: Reg[uint24_t] = 0
        previous_ready: Reg[uint1_t] = 0
        blank: Reg[uint1_t] = 0
        scanout_fault: Reg[uint1_t] = 0
        old_packet: uint24_t = pending_packet
        old_job: y_job_t = producer_job
        old_pixels: x_pixels_t = producer_packet
        old_packet_job: y_job_t = packet_job
        restart: uint1_t = local_enabled & (~previous_ready) & blank
        previous_ready = local_enabled
        state = schedule_pipelined(timing, local_enabled, pending, restart)
        pixels = producer(old_job.row, edge_count, upload, font.config, local_ready,
            text_data, font_a, font_b, old_job.start, old_job.cancel, uint1_t(1))
        # Register the complete pixel packet and its owner before scheduler
        # arithmetic. Memory addresses below bypass this packet boundary and
        # retain the caller-owned RAM's one-clock request/response contract.
        producer_packet = pixels
        packet_job = old_job
        flush: uint1_t = (~local_ready) | old_job.start | old_job.cancel
        pending = y_result_t(valid=old_pixels.valid & (~flush),
            end_x=uint11_t(old_pixels.x+uint12_t(old_pixels.count)), layer=0,
            row=old_packet_job.row, epoch=old_packet_job.epoch,
            error=old_pixels.error & (~flush))
        pending_packet = (uint24_t(old_pixels.bits) | (uint24_t(old_pixels.layer) << 8)
            | (uint24_t(old_pixels.background) << 14) | (uint24_t(old_pixels.count) << 20))
        producer_job = state.job
        video = draw(render_sig, render_load, render_packet)
        if video.underrun:
            scanout_fault = 1
        if not local_enabled:
            scanout_fault = 0
        observed = scanout_t(video=video.video, active=video.active, layer=video.layer,
            underrun=scanout_fault, debug=video.debug)
        write_index: uint16_t = state.load.index
        if palette_upload.palette_write:
            write_index = palette_upload.index
        render_load = load_t(request=0, address=0, ready=state.load.ready, error=0,
            run_count=4096, palette_write=palette_upload.palette_write, row_write=0,
            run_write=state.load.run_write, index=write_index, data=palette_upload.data)
        render_packet = old_packet
        render_sig = beam
        timing = decode_schedule(sig)
        beam = sig
        blank = (sig.pos.y >= 1080) & (sig.pos.y < 1124)
        return demand_output_t(scanout=observed, text_address=pixels.text_address,
            font_address_a=pixels.font_address_a, font_address_b=pixels.font_address_b,
            deadline=state.deadline, invalid=state.invalid, busy=state.busy, font_enable=pixels.font_enable)
    return engine
