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

## Approved cleanup

The operator approved the two exact `pipelinec/` paths above. Under the
capacity lease, both resolved to their expected locations, had no protected
registry overlap or tracked files, and had no open files reported by
`lsof +D`. No build container was running. Both trees were removed. Their
sibling bitstreams, outer logs, scripts and staged source trees were outside
the deletion scope. Available space rose from 16,889,416 to 20,839,912 KiB,
a measured increase of 4.05 GB.

Owner release for either attempt was not verified before deletion. The
December 1 closeout identified the attempts as cleanup candidates, and
the operator approved the exact paths in the Task 41 conversation.
Neither record establishes that the operator owned the builds or that
their owner released the trees. The open-file check established that
the trees were idle at the time of removal. During review, Task 41
asked the operator to confirm ownership or provide a release record
and flag any recovery need. Reconciliation is pending. For future
evictions, record owner release for each path before removing it.

The operator also authorized worktree cleanup. Three merged task worktrees
(1, 18 and 34) had no local changes, ignored files or open files. They were
removed with ordinary `git worktree remove` under the capacity lease. Their
branches and commits remain. Other worktrees had local content, unmerged
commits or no confirmed completed merge and were kept. The post-cleanup
measurement was 20,918,472 KiB available (21.42 GB), below the 40 GB target.

## VM disk review and Podman discard

The Vivado VM boots Ubuntu from `system.vdi` (4,097,024 KiB allocated).
A separate `vivado-compressed.vdi` (15,993,856 KiB allocated) holds
`/opt/Xilinx` on Btrfs with transparent Zstandard compression. This layout
let the installer reuse the downloaded archives on the original system disk
while writing the tool installation in compressed form. The Vivado
qualification record on main documents the discard failure and workaround.
Both disks were left intact.

The Podman VM uses a sparse 100 GiB raw image. With no build containers
running and under the capacity lease, `podman machine ssh -- 'sudo timeout
20s fstrim --verbose /var'` successfully discarded unused guest blocks.
Host image allocation fell from 32,908,144 to 28,628,944 KiB, a 4.38 GB
reduction. Host availability after the operation was 21,815,320 KiB
(22.34 GB). The guest's reported trim range includes already sparse
regions and does not measure bytes reclaimed on the host.

Podman reports 2.25 GB of writable layers across 33 stopped containers
and 380 MB of unused image storage. It also reports a 23.55 GB local
volume, `fpgatool-nix`, with no reclaimable space by its volume accounting.
The stopped layers include historical FPGA experiments and failures.
Further reclamation requires reviewing their contents and identifying
Nix store objects that can be regenerated from preserved inputs. No
containers, images or Nix store objects were deleted.

## Transparent compression of generated artifacts

The next inventory found 54 JSON files larger than 100 MiB, using 14.05 GB
of allocated storage. These files include Yosys stage checkpoints and
nextpnr routing inputs and outputs. They aid failure reproduction, timing
comparisons and rerouting. Programming a retained bitstream does not read
them.

Under the shared capacity lease, selected idle generated files were copied
into a temporary sibling directory and compressed using macOS transparent
file compression. The original paths and file bytes were preserved. Each
replacement had to use fewer allocated blocks, read back byte-for-byte
equal, preserve ownership, permissions, modification time, ACL and
application metadata, and pass the open-file check. macOS may assign a new
system-managed provenance attribute to the replacement inode. No tracked
files, files with open handles or multiply linked files were replaced.
Apple's `ditto --hfsCompression` did the bulk of the work. Some large
RTLIL files returned uncompressed copies, so a temporary checksum-verified
Homebrew bottle of `afsctool` was used on staging copies for those files.
The build workflow itself was not modified.

The operator requested Applesauce via `brew install
Dr-Emann/homebrew-tap/applesauce`. Version 0.5.30 was installed and run
with `compress --verify -c lzfse` on staged copies. It reduced 14
additional generated files by 500,846,592 allocated bytes. All 311
compressed files across the cleanup passes were independently read back
and matched their recorded SHA-256 digests. The four registered
qualification bitstreams also matched their recorded SHA-256 values.
File allocation fell by 19,108,687,872 bytes across the compression
passes. The host had 39,666,284 KiB available (40.62 GB), above the
40 GB target.
