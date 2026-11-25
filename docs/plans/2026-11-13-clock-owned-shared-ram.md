# Clock-owned shared RAM between computer and GPU

Status: accepted architecture; standalone primitive proof and focused ownership HDL check passed; first Raster integration build running. This
supersedes the proposed write FIFO/mailbox as the Raster asset data path.

The computer/filesystem runs at 100 MHz, independently of the 148.5 MHz VGA
pipeline. A shared RAM ownership group has one physical copy of each memory,
one dedicated glitch-free clock selector, and explicit ownership handshakes.
The computer can use the group's ports while loading. The GPU can use both
ports while rendering. There is no payload FIFO or duplicate font RAM.

## Component boundary

Put reusable clock selection, synchronization and ownership control under
`tools/fpgatool/examples/hardware`. Keep Raster file names, binary formats,
font configuration, display blanking policy and asset validation in Raster.

Expose computer/display requests and responses for each physical RAM port,
plus request, quiescent, grant and transition status. RAM read latency remains
explicit. A grant is permission to issue accesses; a request is not a grant.
Quiescent means access enables are low and previous reads/writes have drained.
The controller must never assert both grants or change clocks while a grant
remains active. Both source clocks continue running during handoff.

Use one clock mux per ownership group, rather than one per byte bank. Reuse
existing RAM layouts and data-lane packing: clock ownership must not change
word width, port count, stored data, or qualified RAM geometry. In particular,
font memory must retain its two GPU read ports in one font BRAM.

## Handoff

1. Request release from the current owner. GPU release obeys the caller's safe
   display boundary; this is a policy input, not hard-coded in the component.
2. Wait for its explicit quiescent acknowledgement, including pipeline drain.
3. Withdraw its grant and disable both RAM ports before changing selects.
4. Switch the RAM group's clock and request mux while access enables are low.
5. Allow the primitive's documented switch interval, then synchronize the new
   grant into the destination domain before permitting accesses.
6. The new owner uses the existing memory contents; RAM is never reset merely
   because its ownership changes.

For 7-series devices use BUFGCTRL in the BUFGMUX_CTRL configuration: S pins
select, CE pins remain high, IGNORE pins remain low. AMD documents completion
within three cycles of the slower running input clock. Derive the wait from
both configured rates and add a guard cycle; do not use an ordinary LUT clock
mux or rely on an arbitrary routing delay. Source:
[AMD UG472, global clock buffers, pp. 44–46](https://docs.amd.com/api/khub/documents/1kFbRqzm2fhwGy~cLQG2yA/content).

## Raster integration

Move the filesystem, QSPI, live programmer and asset decoders to the native
100 MHz domain. Preflight a replacement before requesting RAM ownership, so a
bad or unchanged file does not interrupt the active image. An actual copy
requests computer ownership and waits for its grant before issuing writes.
Pause rendering for the copy, which may span frames at the slower flash rate.

After the last write and write-pipeline drain, return ownership with a stable
font configuration and scene-count descriptor. Capture that descriptor as part
of the handoff. Publish the new image at a safe blanking boundary, preserving
the existing row-prefill guard. A live-upload reload acknowledgement must wait
for the GPU-side publication, rather than merely the file client's completion.

Shared font, codepoint, node, descriptor and palette memories belong to this
ownership group. GPU-private row packet buffers and working counters remain on
the pixel clock. The GPU memory request/response interfaces should be separated
from RAM instances so ownership does not insert extra pixel-domain read stages.

## Acceptance checks

- Unit-test the controller with delayed acknowledgements, repeated handoffs,
  cancellation/lock loss, and independent phase offsets. Check grant exclusion,
  access exclusion during switching, drain before switch, and settled clock
  before grant.
- Exercise actual HDL at both rates: CPU writes a pattern, GPU reads it through
  both ports, CPU reacquires and changes it, GPU reads the replacement. Repeat
  with varied clock phase and verify no lost, repeated or corrupted words.
- Audit the implemented clock mux and physical RAM count. A clock-mux build is
  insufficient if inference silently duplicates the memory.
- Explicitly check RAM input and output timing in both ownership modes. The
  pinned timing tool labels the mux output as a distinct derived clock; its
  ordinary per-clock PASS can omit same-owner paths reported as cross-domain.
  Do not hide those paths with a broad asynchronous-clock exception.
- Use the existing isolated RFV2 timing profile without changing compiler pins
  or global device databases. Require no reported hold violations and preserve
  the established payload-lane audit.
- Run the software/native regression suite and full empty-memory HDL frame
  comparison. Qualify the complete route before requesting a board check.

The first clock-mux probe maps BUFGCTRL successfully in the pinned flow. Its
initial RAM description inferred three logical memory ports and duplicated the
RAM; a revised description multiplexes each physical port's address before its
clocked process. The revised probe now infers one RAMB36 and a dedicated BUFGCTRL. Its
computer-to-RAM path reports 4.00 ns, GPU-to-RAM 2.45 ns and RAM-to-GPU
6.61 ns under the existing isolated RFV2 profile. The latter has insufficient
block margin and these separate-clock diagnostic paths do not constitute
full mode-aware signoff. Five ownership-controller tests pass. The focused GHDL check passes four bidirectional ownership cycles with
64 updated words checked through both GPU ports per cycle, at a non-aligned
clock phase. The reusable RAM wrapper uses direct owner request bundles and a dedicated 180-degree
100 MHz computer memory clock, selected against the normal GPU clock for storage. Its read latency remains
one active-owner clock. The native single-clock RAM model is not used for this
clock-switching test. Raster now wires the filesystem, asset decoders, live proxy and shared RAM
service into the 100 MHz domain; GPU requests use the same RAMs under the
148.5 MHz lease. The first complete implementation build is running. The
existing default single-clock factories remain available for earlier software
fixtures. Full-frame regression reruns are deferred by user instruction. No probe or RFV2 bitstream has been loaded onto the physical board.

User instruction: skip broad regression reruns and optional exploratory tests;
retain the focused handoff smoke check and final route qualification.


## First integrated source

`projects/raster-engine/fpga/demand_memory.py` separates GPU memory requests
from storage. Font, codepoint, endpoint, descriptor and palette banks share one
clock mux. Packet buffers and Y working counts stay private to the pixel domain.
The existing byte-bank layouts and 1024×32 font geometry are retained.

Both file clients now have a backward-compatible `copy_granted` input. A copy
cannot issue its read command until the computer owns RAM. A changed asset
requests the lease; unchanged/bad preflight candidates keep the GPU running.
A lease is held across the remaining refresh clients, avoiding premature return
between font and scene copies. GPU activation captures a stable descriptor in
vertical blank and generates a font-ready edge for scanline bootstrap. Reload
acknowledgement waits for GPU publication.

Current complete build log:
`.migration-backups/2026-11-13/raster-owned-clock-build-7f.log`.
The isolated timing database is reused only after its corrected audit and
binary hash are recorded in the staged source directory. Compiler pins and the
global device database are unchanged. This source is not yet qualified for a
board load.

Route 7 preserved RAM geometry and reported no hold violations, but GPU timing
failed at 94.42 MHz. The X clipping bounds now have a separate pipeline stage
(six focused native checks passed). Falling-edge request registers were removed
because the pinned timing flow omitted their launch paths; a phase-shifted
computer RAM clock replaces them. Qualification remains pending.
