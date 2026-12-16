# pyright: reportInvalidTypeForm=none
"""Pixel-domain half of the moving raster row engine.

Keep the existing packed packet prefetch actor. Frame admission and row
requests follow a noninterruptible schedule.
The CPU completion token crosses a two-register synchronizer. Its success
payload is bundled and remains stable before the token and until the next
completion. The input beam, decoded schedule and RAM consumer are staged
exactly as in the existing packed split renderer.
"""
from pypeline import *
from vga.types import vga_timing_signals_t,vga_12bpp_t
from firmware.fpga.demand_row_handoff import row_request_t
from fpga.pingpong import decode_schedule,schedule_timing_t
from firmware.fpga.demand_pixels import make_packet_scanout
from fpga.loader import load_t
from fpga.scanout import scanout_t
from hardware.ram_ownership import synchronize_bit


@struct
class moving_frame_status_t(NamedTuple):
    request: row_request_t
    rendering: uint1_t
    deadline: uint1_t
    live: uint1_t


@hw_func
def schedule_moving_frame(timing: schedule_timing_t, safe_blank: uint1_t,
                          permitted: uint1_t, completed: uint1_t,
                          success: uint1_t) -> moving_frame_status_t:
    request: Reg[row_request_t]
    frame_live: Reg[uint1_t] = 0
    rendering: Reg[uint1_t] = 0
    deadline: Reg[uint1_t] = 0
    previous: row_request_t = request
    live: uint1_t = frame_live
    fault: uint1_t = deadline
    available: uint1_t = (previous.token == completed) & success
    # Once row zero has been requested the entire frame is admitted.
    # Permission changes affect only the next frame, never its current rows.
    if not fault:
        if live:
            if timing.bootstrap:
                # The previous frame must have retired at its final handoff.
                deadline = 1
                rendering = 0
            elif timing.handoff:
                if timing.end_frame:
                    frame_live = 0
                    rendering = 0
                elif timing.claim:
                    if available & (previous.row == timing.wanted):
                        rendering = 1
                        if timing.start_next:
                            request = row_request_t(row=timing.following,token=~previous.token)
                    else:
                        # No further requests, cancellation, or automatic
                        # recovery after an internal invariant violation.
                        deadline = 1
                        rendering = 0
        elif permitted & safe_blank:
            if previous.token == completed:
                request = row_request_t(row=0,token=~previous.token)
                frame_live = 1
            else:
                deadline = 1
    return moving_frame_status_t(request=previous,rendering=rendering,
        deadline=deadline,live=frame_live)


@struct
class moving_scanout_status_t(NamedTuple):
    request: row_request_t
    output: scanout_t
    rendering: uint1_t
    deadline: uint1_t
    synchronized_completion: uint1_t
    enabled: uint1_t
    lease_ack: uint1_t = 0


def make_moving_scanout(palette_init=None,*,shared_memory=False,packet_readers=None,palette_reader=None,admission_end=1084):
    draw=make_packet_scanout(palette_init,shared_memory,
        packet_readers=packet_readers,terminal_packets=True,palette_reader=palette_reader,
        registered_coordinates=True)

    @hw_func
    def scan(sig: vga_timing_signals_t,permit: uint1_t,
             completed: uint1_t,success: uint1_t) -> moving_scanout_status_t:
        complete: uint1_t = synchronize_bit(completed)
        permitted: uint1_t = synchronize_bit(permit)
        # Acknowledgement covers both receipt of a grant and all remaining
        # pixel accesses after its withdrawal. Do not acknowledge release
        # merely because a frame has not started yet.
        lease_seen: Reg[uint1_t] = 0
        lease_drain: Reg[uint1_t] = 0
        old_seen: uint1_t = lease_seen
        old_drain: uint1_t = lease_drain
        lease_drain = old_seen
        success_sample: Reg[uint1_t] = 0
        completed_ok: uint1_t = success_sample
        success_sample = success
        timing: Reg[schedule_timing_t]
        beam: Reg[vga_timing_signals_t]
        render_sig: Reg[vga_timing_signals_t]
        blank_start: Reg[uint1_t] = 0
        prefetch_start: Reg[uint1_t] = 0
        render_load: Reg[load_t]
        safe_blank: Reg[uint1_t] = 0
        blank: uint1_t = safe_blank
        scheduled=schedule_moving_frame(timing,blank,permitted,complete,completed_ok)
        lease_seen = permitted | scheduled.live
        output=draw(render_sig,render_load,uint24_t(0),blank_start,prefetch_start)
        # Diagnostic only: no feedback into the producer, ownership, or
        # scheduling machinery. Match the four-clock video output latency.
        visible_history: Reg[uint4_t] = 0
        visible: uint1_t = visible_history[3]
        visible_history = (visible_history << 1) | uint4_t(sig.active)
        invariant_fault: Reg[uint1_t] = 0
        diagnostic: uint1_t = invariant_fault
        invariant_fault = diagnostic | scheduled.deadline | output.underrun
        if diagnostic:
            # A whole-screen persistent magenta diagnostic, not a subtle
            # missing run or silently substituted background pixel.
            ink: uint4_t = uint4_t(15) if visible else uint4_t(0)
            output = scanout_t(video=vga_12bpp_t(r=ink,g=0,b=ink,
                hs=output.video.hs,vs=output.video.vs),active=visible,
                layer=0,underrun=output.underrun,debug=output.debug)
        render_load=load_t(request=0,address=0,ready=scheduled.rendering,
            error=0,run_count=4096,palette_write=0,row_write=0,run_write=0,
            index=0,data=0)
        render_sig=beam
        blank_start = beam.pos.x == 1920
        prefetch_start = beam.pos.x == 1928
        timing=decode_schedule(sig)
        beam=sig
        # Restrict the actual request as well as activation. An outstanding
        # transaction that retires too late cannot shorten the guaranteed
        # startup interval. The registered blank predicate permits at most
        # one additional pixel clock beyond the raw early-blank window.
        safe_blank=(sig.pos.y >= 1080) & (sig.pos.y < admission_end)
        return moving_scanout_status_t(request=scheduled.request,output=output,
            rendering=scheduled.rendering,deadline=scheduled.deadline,
            synchronized_completion=complete,enabled=scheduled.live,
            lease_ack=old_seen | old_drain)
    return scan
