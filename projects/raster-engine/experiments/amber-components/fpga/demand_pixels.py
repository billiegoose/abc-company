# pyright: reportInvalidTypeForm=none
"""Two packet-row buffers and a small prefetch queue feeding palette scanout.

One record carries up to eight mask pixels plus foreground/background layers.
The shared X interpreter has already executed TEXT. There is no color-run
re-encoding or layer-priority work in this consumer. All RAM payload uses data
lanes; each byte bank has 4096 entries, avoiding native BRAM cascades.
"""
from pypeline import *
from ram import make_ram
from fifo import make_fifo
from vga.types import vga_timing_signals_t, vga_12bpp_t
from fpga.loader import load_t
from fpga.scanout import scanout_t
from fpga.diagnostics import debug_t


def make_packet_scanout(palette_init=None, shared_memory=False, *, packet_readers=None,
                        terminal_packets=False, palette_reader=None, registered_coordinates=False):
    """Use local packet RAM unless given three synchronous byte-bank readers."""
    if packet_readers is None:
        packet_low, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
        packet_mid, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
        packet_high, _ = make_ram(uint8_t, 4096, ports=('w', 'r'), read_latency=1)
    else:
        packet_low, packet_mid, packet_high = packet_readers
    if palette_reader is not None:
        palette = palette_reader
    elif shared_memory:
        from fpga.demand_memory import read_palette
        palette = read_palette
    else:
        palette, _ = make_ram(uint12_t, 64, ports=('w', 'r'), read_latency=1, init=palette_init)
    queue, _ = make_fifo(uint24_t, 8)

    @hw_func
    def scanout(sig: vga_timing_signals_t, load: load_t,
                packet: uint24_t, blank_start: uint1_t = 0,
                prefetch_start: uint1_t = 0) -> scanout_t:
        phase: Reg[uint1_t] = 0
        pointer: Reg[uint12_t] = 0
        outstanding: Reg[uint4_t] = 0
        fetched: Reg[uint24_t] = 0
        fetched_valid: Reg[uint1_t] = 0
        total: Reg[uint12_t] = 0
        ended: Reg[uint1_t] = 0
        mask: Reg[uint8_t] = 0
        foreground: Reg[uint6_t] = 0
        background: Reg[uint6_t] = 0
        left: Reg[uint4_t] = 0
        primed: Reg[uint1_t] = 0
        display: Reg[uint1_t] = 0
        fault: Reg[uint1_t] = 0
        underrun: Reg[uint1_t] = 0
        selected: Reg[uint6_t] = 0
        active0: Reg[uint1_t] = 0
        active1: Reg[uint1_t] = 0
        hs0: Reg[uint1_t] = 0
        hs1: Reg[uint1_t] = 0
        vs0: Reg[uint1_t] = 0
        vs1: Reg[uint1_t] = 0
        layer1: Reg[uint6_t] = 0
        output_active: uint1_t = active1
        output_hs: uint1_t = hs1
        output_vs: uint1_t = vs1
        output_layer: uint6_t = layer1
        checked: uint24_t = fetched
        checked_valid: uint1_t = fetched_valid
        first_blank: uint1_t = blank_start
        prefetch: uint1_t = prefetch_start
        if not registered_coordinates:
            first_blank = sig.pos.x == 1920
            prefetch = sig.pos.x == 1928
        row_request: uint1_t = prefetch & load.ready
        can_display: uint1_t = display | (sig.start_of_frame & primed)
        request: uint1_t = phase & load.ready & (~first_blank) & (~ended) & (~outstanding[3]) & (~fault)
        addr: uint12_t = uint12_t(load.index)
        r0 = packet_low(packet_low.p0_in_t(addr=addr, wr_data=uint8_t(packet), wr_en=load.run_write, valid=1),
                 packet_low.p1_in_t(addr=pointer, valid=request))
        r1 = packet_mid(packet_mid.p0_in_t(addr=addr, wr_data=uint8_t(packet >> 8), wr_en=load.run_write, valid=1),
                    packet_mid.p1_in_t(addr=pointer, valid=request))
        r2 = packet_high(packet_high.p0_in_t(addr=addr, wr_data=uint8_t(packet >> 16), wr_en=load.run_write, valid=1),
                  packet_high.p1_in_t(addr=pointer, valid=request))
        fetched = uint24_t(r0.p1.rd_data) | (uint24_t(r1.p1.rd_data) << 8) | (uint24_t(r2.p1.rd_data) << 16)
        fetched_valid = r0.p1.valid
        offer: uint1_t = checked_valid & phase & load.ready & (~first_blank) & (~ended) & (~fault)
        boundary: uint1_t = sig.active & can_display & load.ready & (~fault) & (left == 0)
        flush: uint1_t = (~phase) | first_blank | (~load.ready)
        fifo = queue(boundary | flush, checked, offer)
        take: uint1_t = boundary & fifo.data_out_valid
        # The packet colors may be loaded speculatively while left == 0.
        # No packet is consumed until boundary & FIFO-valid, and the first
        # pixel uses fifo.data_out directly below. For subsequent pixels,
        # the registered colors are then already correct. This removes
        # sig.active/can_display/fault from the color-register enables.
        if left == 0:
            foreground = fifo.data_out[13:8]
            background = fifo.data_out[19:14]
        selected_pixel: uint6_t = background
        if mask[0]:
            selected_pixel = foreground
        if boundary:
            word: uint24_t = fifo.data_out
            selected_pixel = word[19:14]
            if word[0]:
                selected_pixel = word[13:8]
        color = palette(palette.p0_in_t(addr=uint6_t(load.index), wr_data=uint12_t(load.data),
                        wr_en=load.palette_write, valid=1),
                        palette.p1_in_t(addr=selected, valid=1))
        # Palette read and sync/active tags both describe the pixel two clocks
        # earlier. Geometry and packet validation never feed palette RAM.
        active1 = active0
        hs1 = hs0
        vs1 = vs0
        layer1 = selected
        selected = selected_pixel
        hs0 = sig.hsync
        vs0 = sig.vsync
        if not load.ready:
            phase = 0
            outstanding = 0
            ended = 0
            total = 0
            primed = 0
            display = 0
            fault = 0
            underrun = 0
        else:
            if phase & fifo.data_out_valid:
                primed = 1
            if sig.start_of_frame & primed:
                display = 1
            if first_blank:
                phase = 0
                outstanding = 0
                ended = 0
                total = 0
                fault = 0
            elif row_request:
                next_y: uint11_t = 0
                if sig.pos.y < 1079:
                    next_y = sig.pos.y + 1
                pointer = uint12_t(next_y[0]) << 11
                phase = 1
                total = 0
                ended = 0
            elif phase:
                if request & (~take):
                    outstanding = outstanding + 1
                elif take & (~request):
                    outstanding = outstanding - 1
                if request:
                    pointer = pointer + 1
                if offer:
                    if not fifo.data_in_ready:
                        fault = 1
                        underrun = 1
                    if terminal_packets:
                        if checked[23]:
                            ended = 1
                    else:
                        count: uint4_t = checked[23:20]
                        combined: uint12_t = total + uint12_t(count)
                        if (count == 0) | (count > 8) | (combined > 1920):
                            fault = 1
                            underrun = 1
                        total = combined
                        if combined == 1920:
                            ended = 1
            if sig.active & can_display & (~fault):
                if left == 0:
                    if not fifo.data_out_valid:
                        fault = 1
                        underrun = 1
                    else:
                        word: uint24_t = fifo.data_out
                        mask = uint8_t(word) >> 1
                else:
                    mask = mask >> 1
        # Update the packet-length counter independently from the controller's
        # load/blank/request/phase nesting. These mutually exclusive actions
        # have the same priority as the original state machine, but a much
        # shorter mux/control cone feeding this 4-bit register.
        clear_left: uint1_t = (~load.ready) | first_blank | row_request
        step_left: uint1_t = phase & sig.active & can_display & (~fault)
        if clear_left:
            left = 0
        elif step_left:
            if left != 0:
                left = left - 1
            elif fifo.data_out_valid:
                if terminal_packets:
                    left = uint4_t(fifo.data_out[22:20])
                else:
                    left = uint4_t(fifo.data_out >> 20) - 1
        active0 = sig.active & can_display & load.ready & (~fault)
        rgb: uint12_t = 0
        if output_active:
            rgb = color.p1.rd_data
        return scanout_t(video=vga_12bpp_t(r=rgb[11:8], g=rgb[7:4], b=rgb[3:0],
            hs=output_hs, vs=output_vs), active=output_active, layer=output_layer,
            underrun=underrun, debug=debug_t(reason=0, x=0, y=0, row=0, word=0,
            address=0, previous_end=0, credits=0))
    return scanout
