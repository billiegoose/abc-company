# Operator-authorized FPGA storage revision — December 9, 2026

Task 61 waited for task 63 to finish and release its capacity lease. It acquired a new exclusive maintenance lease at 06:01:21 UTC. No running containers or out-of-band Nix/FPGA compiler processes were found. The existing raw Podman backing image had no host volume snapshots. No evidence was deleted, no VM resize was performed, and no hardware was accessed.

The operator removed the former fixed aggregate retention ceiling of 110,366,486,528 bytes. The mandatory 20,000,000,000-byte physical reserve, exclusive capacity lease, complete accounting, per-operation peak/durable-growth bounds and all protected-evidence rules remain in effect. Historical measurements and limits are retained in their dated records.

The existing enforced XFS Nix project 53001 was resized under the maintenance lease and independently rechecked using the existing project-tree and quota validation. Exact byte counts:

| Measurement | Before | After |
| --- | ---: | ---: |
| Project used bytes | 26,192,347,136 | 26,192,347,136 |
| Project hard limit | 26,904,088,576 | 36,929,765,376 |
| Project used inodes | 629,723 | 629,723 |
| Project hard inode limit | 671,101 | 695,259 |
| Host available bytes | 39,968,391,168 | 39,968,903,168 |

Guest filesystem availability before adjustment was 65,158,119,424 bytes. Block and inode accounting/enforcement were ON after adjustment. The new 10 GiB headroom plus the unchanged 2,415,919,104-byte writer margin requires a cold-build reservation of at least 13,153,337,344 bytes, subject to current measurements, other operation overhead and the remaining lease bounds. Smaller operations can request smaller enforced quota headroom using `tools/fpgatool/nix_quota.py` under a separate maintenance lease.

The live quota is shared by all worktrees. The source policy revision must be integrated into main and adopted by existing worktrees before those worktrees can use the new admission rule. Do not bypass older checks or weaken the physical reserve. The raster profile also has a separate 7 GiB available-memory preflight; this maintenance did not change VM memory or qualify a raster build.
