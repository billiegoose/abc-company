# Task #121 validation — 2026-12-18

Board-free validation of the protected authority kernel on the dedicated #121
branch, based on merged local main 646141aa. See AUTHORITY.md for implemented
operations, trusted boundaries, deferred adapters and refinement limitations.

## Completed gates

- `./test anana-i`: PASS, exit 0. Registry: 13 tests; accepted ABI: 21 tests;
  ANANA native/HDL/kernel/invariant suites: 27 tests. No skips.
- `platform/fpgatool/test.sh -v test_channels.ChannelTests.record test_file_reader test_mini_filesystem`:
  PASS, exit 0, 38 tests including evidence regeneration and 37 legacy filesystem
  regressions. Filesystem upload messages in this suite come from in-memory/mock
  fixtures, not physical flash writes.
- `bash projects/anana-i/authority/check.sh`: PASS, exit 0; pinned Lean 4.33.1,
  118 public theorems and 48 exact paper references, accepted executable traces
  and isolated APPLEPIE fixtures. Accepted semantics/source pins unchanged.
- Explicit evidence regeneration for crossbar and authority: PASS. A subsequent
  normal `./test anana-i` reproduced the exact saved artifact identities.
- `git diff --check`: PASS.

## Exact evidence

Each native digest equals its independently emitted-HDL trace digest. Full
stimulus, emitted RTL files, compiler/source identities and coverage counters are
in the corresponding checked-in `tests/*-validation.json` manifests.

| Suite | Clocks | Native = HDL SHA-256 | GHDL synthesized VHDL SHA-256 |
| --- | --- | --- | --- |
| channel | 18370 | `43f7098a59a2407b16801913d44ed394aed2dd0c0e1d0b1fe4db401dccdef568` | `3da465f0686743aac649d274dbe2c600d4c60273dafe29983a79fe1f6c34bb62` |
| crossbar | 6600 | `4239fe9e9170d7c4e2d65579dbd03ffd681f40ce7def6f5f1a2d8c064c1d36a3` | `f9403a917bf9fb06391547c3df9342c03cd35102b264dc974b69553752620b7e` |
| authority | 391 | `525b55420dd9167a500a4301944736f36cb2d8f94faf96209ca802bda7d483e7` | `c02cdc5f59199c9dfb38d6aaa2e6ffa0064ccaf00755082047861f3db83d9133` |

The authority policy record is 31,632 logical bits (3,954 bytes), checked by a
structural invariant against the ABI's 16 KiB ceiling. Its fixed table bounds
are 8 application identities, 32 grants, 32 admins and 16 sessions. The shared
simulation guard monitored actual host free space throughout each container run;
read-only host checks showed over 38 million KiB available, above the 20 GB reserve.
No manual capacity/physical lease was acquired or recovered, and no protected
artifacts were reclaimed.

## Failed attempts and resolution

Initial HDL attempts exposed width/constant elaboration incompatibilities, which
were corrected without compiler-pin changes. The long authority traffic workload
exceeded the HDL watchdog: all directed cases plus eight seeded rounds are now
compared in HDL, with the longer 80 traffic rounds and 240 policy transitions
checked natively. GHDL synthesis also passes. The transport-only specialization
was separated to preserve its original implementation and 6,600-clock test budget.
A stale launcher hash in the predecessor channel manifest was regenerated, then
the entire normal ANANA gate passed. No failed gate was converted to success.

## Evidence limits and downstream work

These are native, canonical emitted-HDL and GHDL synthesis results. They are not
mapped FPGA area, measured 100 MHz setup/hold closure, physical readout, actual
flash/catalog integration or a formal RTL refinement proof. Those gates remain
with whole-machine integration and separately authorized final qualification.
Inspection is dependent #122; verified MFS1/catalog service integration is
#123/#124. Their unsupported adapters do not expose alternate policy semantics.
No FPGA, JTAG, UART, flash, camera, persistence, picker or human visual operation
was performed. Production Raster Engine and fixed-name filesystem sources were
not modified.
