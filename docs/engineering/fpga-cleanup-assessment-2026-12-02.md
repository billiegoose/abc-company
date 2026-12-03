# FPGA cleanup assessment, December 2, 2026

Task 41 targets 40,000,000,000 bytes of actual host free space. The initial
`df -k .` measured 17,420,532 KiB available on the macOS Data volume
(17,838,624,768 bytes). The shortfall was 22.16 GB.

The primary checkout is `/Users/billie/code/billiegoose/abc-company`.
Its `tools/fpgatool/build` tree was 19,198,436 KiB (~19.66 GB). Even
that entire tree would leave the host below 40 GB at the initial reading.
It contains protected qualification evidence. The additional FPGA build trees
in the task worktrees accounted for about 2.65 GB, including later work whose
custody and eligibility have yet to be verified.

## Candidate paths for review

The following paths are relative to the primary checkout's
`tools/fpgatool/build/basys3/`. These are superseded ordinary successes
identified in the December 1 inventory and qualification closeout on main
(`ab110ef`). Both completed packing on November 30. The corresponding
staged source directories exist under `tools/fpgatool/build/raster-engine-source/`.

| Candidate | Allocated KiB | Disposition |
| --- | ---: | --- |
| `raster_engine_20261130_180354_1dcdc20f/pipelinec/` | 1,974,620 | Generated implementation intermediates. Preserve the bitstream, outer logs, scripts and separate staged inputs. |
| `raster_engine_20261130_183202_32a1d399/pipelinec/` | 1,974,612 | Same scope. Preserve the bitstream, outer logs, scripts and separate staged inputs. |

The table is a read-only screening inventory. The shared retirement procedure
on main requires exact-path approval and a recheck under the capacity lease,
including owner release and checks for active consumers. The two candidates
account for 4.04 GB of allocated space before filesystem sharing effects.
At the initial reading their full reclamation would put the host at about
21.88 GB free.

The three superseded failed attempts account for another 6.88 GB before
keeping diagnostics and reproducers. Their identifiers end in
`195843_e32b9a32`, `201353_5183e77e`, and `215855_b2fec39f`.
The recorded failures concern BRAM mapping, renderer setup, and pixel setup,
respectively. They require separate review before compaction.

The primary `out` tree accounts for 5.64 GB, largely historical validation
under review hold. The Podman raw image accounts for roughly 33.7 GB of
physical allocation and contains installed toolchains and mixed guest state.
Those measurements identify where to investigate further. They do not
establish reclaimable bytes, and the host and guest measurements overlap.
No build output, environment, or qualification evidence was removed during
this assessment.
