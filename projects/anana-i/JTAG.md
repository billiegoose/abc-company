# Optional resident JTAG transport (#125)

The optional `anana_i/jtag/adapter.py` exposes one BSCANE2 USER2 chain, not
USER1 SPI, configuration access, QSPI pins, or a new public service. The frozen
ABI v2 (RO-MFS1-1) governs data and authority. The minimal `anana_core.py` does
not import this package and continues to have no resident BSCAN primitive.
`tests/fixtures/jtag_boundary.py` demonstrates the actual secured filesystem and
inspection fabric connection; the optional machine composition must call
`validate_jtag_port(topology, lifecycle_sources)` at construction and connect
only that ordinary port. It must provision a separate principal and explicit,
scoped grants through the trusted bootstrap/lifecycle interface. The adapter
attests `[3]`, endpoint incarnation 1 and the trusted current domain. No host
field controls these wires. The provisioned port is the authenticated principal;
ANJ1 is not a separate user/password authentication protocol. Physical access
and later host integration remain subject to the lab broker and authorization.

Only canonical ABI destination `[2]` with READ, OPEN_HASH, LIST, HISTORY, or
`[5]` with INSPECT_SELF/INSPECT_ALL may be submitted. The ordinary fabric
performs complete frame validation, principal binding, service authorization,
commit and disclosure checks. Raw flash, administrative/lifecycle requests,
trusted source selection, grant minting and persistence are unreachable. Host
CANCEL is constructed internally from the saved request, not a raw control
frame. Neither a digest nor a scan generation confers authority.

## ANJ1 scan framing

Every exchange is one exact 160-byte (1280-bit) LSB-first scan, little-endian
fields, no alignment; CAPTURE loads the previous completed reply, SHIFT accepts
a prospective command, UPDATE admits only a full, non-overlong scan with
mailbox credit. An all-zero cell is a poll: it never changes mailbox state. An
all-zero returned cell means no reply was captured. No magic-search or resync
within a scan is supported. Partial/overlong scans do not execute, including
when clocking subsequently resumes. Unused bytes are zero. The independent
Python host codec is `anana_i/jtag/framing.py`; it does not access hardware.

| Bytes | Field | Command | Reply |
| --- | --- | --- | --- |
| 0–3 | magic | ASCII `ANJ1` | same |
| 4 | kind | command number | echo |
| 5 | status | zero | transport result |
| 6–7 | reserved | zero | zero |
| 8–15 | sequence | nonzero uint64, except STATUS | echo |
| 16–23 | domain | current uint64, except STATUS | trusted current value |
| 24–25 | offset | PAGE byte offset, otherwise zero | echo |
| 26–27 | count | zero | number of valid reply body bytes |
| 28–31 | cookie | nonzero uint32 per exchange | echo |
| 32–159 | body | SUBMIT: exact 128-byte ABI request; other: zero | count bytes, remainder zero |

| Kind | Command | Successful reply |
| --- | --- | --- |
| 1 | STATUS (zero sequence, domain, offset) | 12 bytes: sequence high-water uint64, state byte, flags byte (bit 0 mounted, bit 1 local framing fault), first-fault uint16 |
| 2 | SUBMIT | zero body; reserved/queued, **not** an ABI terminal |
| 3 | CANCEL | zero body; requests cancellation of matching live generation |
| 4 | TERMINAL | exact 32-byte ABI response after retirement |
| 5 | PAGE | up to 128 committed successful payload bytes at offset, never error prefixes |
| 6 | RELEASE | zero body; releases a completed generation |
| 7 | DISCONNECT | zero body; cancel/drain and discard, or release a completed generation |

Transport status: 0 OK, 1 BUSY, 2 STALE, 3 MALFORMED, 4 DENIED, 5 NOT_READY,
6 INTERNAL (sticky local fault or fabric first fault), 7 NO_RESULT. Transport
errors carry no body. The ABI response has its original status and count;
transport OK does not imply ABI OK. Malformed scans with unusable kind/cookie
need not yield a decodable reply. The underlying JTAG bit link is assumed to
transfer bits faithfully; the framing version, exact size, reserved fields and
ABI checks are not an error-detecting checksum or cryptographic authentication.

A host serializes commands, polls for credit/replies, and verifies kind, cookie,
sequence, domain and offset before acting. An exchange may be ignored if the
mailbox was busy at CAPTURE, even if it becomes free during SHIFT. Polls advance
the acknowledgment synchronizer; after its acknowledgment and a later CAPTURE,
the completed reply is available. A caller uses bounded polling/deadlines and
retries with a fresh cookie when uncertain. Never recycle cookies within a
live session, or treat a stale captured reply as a new command's completion.
After reconnect, establish a fresh exchange with STATUS (avoid old cookie
matches), observe high-water and state, and resolve/disconnect any retained
work before submitting a strictly greater sequence. Never reuse a sequence
in a domain; exhaustion requires a fresh fenced domain. A lost SUBMIT reply
can be reconciled by STATUS and TERMINAL, not by retrying with a new sequence.
A duplicate sequence returns STALE; it cannot repeat work. Duplicate/delayed
CANCEL or RELEASE for an older generation cannot affect its replacement.

Host publication requires a matching ABI terminal OK, then all requested pages
checked against its exact length, transaction and domain. A failed result has
no readable PAGE. RELEASE gives up the sole retained result; DISCONNECT while
pending asks the broker to cancel, drains its terminal, and discards the
result. Unplugging/stopping TCK is not a detectable disconnect and does not
revoke or reset the principal. A committed result can remain retained until
explicit release/disconnect or trusted fenced reset. It is already disclosed
to this authenticated ingress at the broker's commit boundary. Reconnecting
hosts on the same ingress have the same identity; changing the principal
requires trusted isolation and fresh provisioning, not a TAP reset.

## Bounded staging and flow control

One link mailbox, one ordinary outstanding request and one 8192×8 byte result
RAM (8191 usable). The latter is reserved before offering the request; request
valid remains asserted until admission. Transport states: 0 idle, 1 offering,
2 admitted/draining, 3 complete. The adapter always accepts the fabric's
payload and terminal while draining, irrespective of either JTAG phase or a
host's polling behavior. Thus an arbitrarily stopped JTAG clock cannot impose
fabric backpressure or occupy a retired fabric slot. No new request reuses
result RAM until the prior generation completes/discards/releases. A local
result overflow or inconsistent trusted terminal latches INTERNAL and prevents
publication/admission until fenced reset. An unadmitted offer cannot be
withdrawn: a cancellation/disconnect during that state records intent and
forwards it after admission; existing fabric admission, safe-boundary cancel
and retirement bounds still apply. Faults are not synthesized successes or
implicit fences. There is no finite wall-clock progress promise for a stopped
system clock or faulted fabric.

Commands other than PAGE are handled on the first eligible system-clock
edge after the two synchronization stages. PAGE reads at most 128 synchronous
RAM bytes, with one read-prime edge; its mailbox acknowledgment waits until the
entire page is frozen. This is at most 132 system edges from a stable new
request toggle (excluding metastability resolution). Acknowledgment then needs
two DRCK edges, followed by a subsequent CAPTURE. Neither clock must run while
its peer performs work; storage ownership, not its frequency ratio, is the
flow-control condition.

## Structural CDC and reset contract

The emitted RTL audit (`tests/jtag_audit.py`) identifies exactly one USER2
primitive, four clocked processes and the following crossings:

| Launch → receive | Data / control | Mechanism |
| --- | --- | --- |
| UPDATE → system clk | request toggle | two ASYNC_REG stages `req_meta`, `req_sync`; first stage only drives the second |
| UPDATE → system clk | 1280-bit incoming bundle | UPDATE holding register; unchanged until synchronized acknowledgment returns and a new credit-bearing scan completes |
| system clk → DRCK | acknowledgment toggle | two ASYNC_REG stages `ack_meta`, `ack_sync`; first stage only drives the second |
| system clk → DRCK | 1280-bit outgoing bundle | frozen reply published with ack; captured only after synchronized ack equals request; old reply held until a new command completes |
| DRCK → UPDATE | scan, count, credit, synchronized ack | **related TAP phases**: SHIFT/CAPTURE precede UPDATE; no arbitrary independent UPDATE edge |
| UPDATE → DRCK | request toggle for mailbox credit | **related TAP phases**: UPDATE before subsequent CAPTURE; request is unchanged throughout scan |
| trusted reset → all processes | reset | asynchronous assertion clears both sides of link ownership and scan state; release only with both ends isolated |

The control and payload RAM only operate in the system domain. TDI and TDO are
TAP-domain signals; TAP RESET itself does not alter the system transaction or
reset either toggle. The result RAM need not be physically zeroed on reset:
its range/validity ownership and all outgoing snapshots are destroyed, so no
old bytes are reachable. Fenced reset is a trusted system action coordinated
with the actual fabric, not a JTAG command; it requires isolation of all old
producers/consumers, stable reset release with TAP stopped and system reset
recovery/removal satisfied, and a fresh constant nonzero domain before
re-enabling scanning or admission. Domain changes without this reset are not
supported.

The above is a structural/behavioral audit, not a placed timing or metastability
analysis. Final machine integration must preserve the two synchronizer chains,
constrain the held data bundles (including bus skew) so every bit settles before
the receiving edge that observes the synchronized toggle, and constrain the
related DRCK/UPDATE paths to the actual minimum TAP phase separation at the
chosen JTAG clock rate. A conservative bundled-data constraint limits maximum
data delay to one receiving clock period, with margin for clock skew and setup;
only the asynchronous toggle launch to its first synchronizer stage may be
excepted from ordinary synchronous timing. A blanket asynchronous clock-group
false path is not sufficient for the bundled-data or related-phase crossings.
Verify reset recovery/removal and primitive clock routing in the final mapped
and routed machine. No placed resource fit, 100 MHz timing closure, zero hold,
physical transport rate, or hardware qualification is claimed by #125.

## Qualification and reproduction (2026-12-19)

Run `./test anana-i` (separate pinned resident transport stage), or
`platform/fpgatool/test.sh -v test_jtag_transport` for the focused gate. Each
worker has bounded subprocess and simulated-time deadlines, and must observe
an explicit successful testbench termination and pass an independent host
scoreboard. Normal runs compare committed manifest identities and do not update
evidence. `JtagHDLTests.record`, `record_integrated`, and `record_minimal` are
explicit evidence regeneration methods, not routine tests.

- Standalone emitted HDL passes independently running oscillators with faster
  and slower JTAG/system ratios, either clock stopped, partial/overlong and
  malformed scans, full mailbox, retry/generation checks, boot pending/fault,
  cancellation before admission and disconnect, exact 8191-byte buffer,
  first-fault/overflow, TAP reset, and fenced domain reset. Golden host framing
  literals and decoded HDL replies agree. GHDL also synthesizes its emitted RTL
  with the BSCAN primitive unbound (not a placed Artix-7 design).
- The actual fabric fixture passed through the emitted authority, inspection,
  journal and MFS1 service: boot, explicit ordinary grant issuance, exact
  coherent table dump, current record and content, history rows containing old
  hashes, and OPEN_HASH/READ of old content via an independently authorized
  `archive` snapshot. The corresponding read of the superseded `f` snapshot
  was denied, as was unauthorized read, forged subject metadata, and an
  administrative opcode. This is intentional: the immutable mount cannot mint
  a new historical same-name grant; reading `archive` does not confer `f`
  authority. The MFS1 model supplies the private read-only blocks; no raw flash
  interface or mocked broker/service is used by JTAG.
- The unchanged minimal machine was separately emitted and GHDL-elaborated:
  186 RTL files, zero BSCANE2 instances. Its explicit Nix closure also excludes
  the adapter. Legacy core, fixed-name filesystem and host mini-filesystem
  tests passed; no production Raster or legacy flash source changed.

| Gate | Exact artifact | SHA-256 |
| --- | --- | --- |
| Standalone | decoded-cell scan trace (30 replies) | `4698aa56d740ddcfcb7559100798b632bd173d81b81f12c4b8e6988ebea81d75` |
| Standalone | GHDL synthesized VHDL | `13b2646216902f2b57dab01537a988687098e904b20294d208febb74e839af4b` |
| Actual fabric | decoded-cell scan trace (38 replies) | `6f4538302c79e6d17652deb2a5115e3c83a6ba3f1a459beb25cb18071793320e` |
| Actual fabric | 472-file sorted emitted RTL manifest | `cbcc23d00a921dde64140c764b489598b503ab3890e963683ee4496ac3b8d585` |
| Minimal | 186-file sorted emitted RTL manifest | `21d23fbf3ea03c71d656ba7309fcfcecf850749ad0eca932e786a7e07a934366` |

The integrated fixture initially required corrections to compiler-reserved
identifier spelling and the private flash lane's registered return timing. The
corrected simulation terminated successfully at 663695 ns; the final independent
decoder rechecked every exact saved reply and regenerated the identical bench
and audit manifest. It was not rerun merely to refresh those hashes. The final
standalone fixture terminated at 803974 ns. The manifests
`tests/jtag-validation.json`, `tests/jtag-fabric-validation.json` and
`tests/jtag-minimal-validation.json` retain exact identities, and `tests/jtag-source-validation.json` binds the
source inputs, compiler locks, test fixtures, and these records. Update it
explicitly with `python3 projects/anana-i/tests/jtag_sources.py --record` only
after corresponding qualification. The root runner's
selector hash alone is refreshed in predecessor manifests; no predecessor RTL,
trace or stimulus is changed. All compilation/simulation used the existing
pinned guarded runner; no physical board, flash write, camera, UART, privileged
bridge or human visual operation was performed.

## #133: Integrated RTL reproducibility closure (2026-12-19)

The independent #126 host CLI qualification reproduced an exact integrated
RTL manifest mismatch after its scan scoreboard passed. Diagnosis started
from clean merged main `d582ccb1` (resident implementation `86d99df3`), without
merging or depending on #126. The committed aggregate alone had not preserved
the individual source paths/hashes; this task now preserves all 472 raw
relative-path SHA-256 entries in `tests/jtag-fabric-validation.json`.

### Controlled pre-fix experiment

Using the unchanged pinned PipelineC/runtime in the normal guarded
`platform/fpgatool/test.sh` container, run three separate Python subprocesses
with `PYTHONHASHSEED=0,1,0`. Each calls
`filesystem_regression.elaborate(fresh_temporary_directory, 'jtag_boundary.py')`
with a separately created output directory; use the compiler's emitted
`vhdl_files.txt` to read the raw bytes and hash each relative path, then hash
compact, sorted-key JSON of that map, exactly as `jtag_regression.evidence`
does. No normalization, compiler-cache reuse of emitted RTL, scan stimulus
change or expected-record update is involved. The three runs took 1039.131 s
(test time; 1047.540 s outer wall time).

| Pre-fix seed | Files | Manifest SHA-256 |
| --- | ---: | --- |
| 0 (first clean process) | 472 | `e328f9477081ce0511b35aae7686fc5eb9ad180e51ced0eea6f205c04722279e` |
| 1 | 472 | `cbcc23d00a921dde64140c764b489598b503ab3890e963683ee4496ac3b8d585` |
| 0 (second clean process) | 472 | `e328f9477081ce0511b35aae7686fc5eb9ad180e51ced0eea6f205c04722279e` |

Both reported historical aggregate identities are reproduced exactly. All
472 relative paths agree; 471 file hashes agree. Only `top/top.vhd` differs:
seed 0 `03e3a8e8a0f9391c5c27fbaf2dd1a7beea8afeb303a376caa15bf53efeebea7a`,
seed 1 `1ebc124a255d5ce3ea5fa5be8a07b7ae736cf058679f0ab644f97e195d7aa9ff`.
Thus the complete pre-fix seed-1 manifest is the newly retained per-file map;
substituting just the seed-0 top hash into a diagnostic copy reconstructs the
complete seed-0 map and its exact aggregate. Raw before/after VHDL comparison,
with context omitted, revealed only these two permutations (seed 0 to seed 1):

```diff
+global_to_module.adapter.domain <= domain;
 global_to_module.boundary.domain <= domain;
-global_to_module.adapter.domain <= domain;
 ...
+global_to_module.adapter.reset <= reset;
 global_to_module.boundary.reset <= reset;
-global_to_module.adapter.reset <= reset;
```

The compiler's shared global wire emitter in `VHDL.py` already sorts the
set of global wire names but iterates `read_insts`, a set of reader instance
names, without sorting. The two main functions read both `domain` and
`reset`, exposing that hash-seed dependence. The normal simulation runner did
not constrain the hash seed. Changing concurrent assignment order in this
case does not alter connectivity or VHDL semantics. The original run's exact
seed is not recorded; seed 1 reproduces its bytes, not necessarily its
original environment. The aggregate mismatch was not caused by relative-path
sorting, the BSCAN wrapper, or a changed design.

### Repair and exact identity

The runtime overlay applies `pipelinec-shared-wire-reader-order.patch` at
emission: `for read_func_inst in sorted(read_insts)`. All assignments and
regions are emitted as before, with deterministic order. `native_runtime.py`
includes `VHDL.py` and the new patch in its existing source/patch fingerprint;
no upstream checkout, compiler revision, production Nix stage, ABI, or
hardware source is modified. The production Nix compiler stage already pins
`PYTHONHASHSEED=0`; this repair is scoped to the shared simulation/development
overlay. No normalization of emitted RTL or relaxation of exact comparisons
is used. The original integrated aggregate remains unchanged. The new
`test_integrated_reproducibility` uses seed 0, the old failing seed, in a
fresh process and output directory, and compares all exact static evidence
(including all 472 hashes). The full actual-fabric test independently emits
with seed 1 and compares all evidence including the scan trace after its
scoreboard. The static-only test cannot record evidence. The runtime cache
unit test also verifies the patched `VHDL.py` overlay leaves the original
compiler file unchanged.

| Source/toolchain identity | Exact value |
| --- | --- |
| Qualified clean implementation commit | `5d3d6f7ca94cfddb8038fd9e04cf70f192ec2975` |
| PipelineC pinned revision | `b5a81c92f22ae613ffb1bfcad30db7410922f2c7` |
| Upstream `VHDL.py` SHA-256 | `93d9a9fc8387dc259a31499220e167c1758fd2928b3d380401ade6c0c2f7b730` |
| Patched `VHDL.py` SHA-256 | `d56544d6de7103951774e62c25cdc36c9ca4798a6e16cfb5e3d6c199466c19c9` |
| Patch SHA-256 | `e63ae452ed43a59896ed833252405b7eb85add8b92e72274b93c0abf5d9eab96` |
| Root `flake.lock` SHA-256 | `69402e63d69ec30b54780471be3043720c2cc81b9ff5f9f61671732f2c56ea1a` |
| Toolchain `flake.lock` SHA-256 | `249fbdc90ad935ebd00738fedf56ba681d05e9a5671cce0d824fbbad47f50c6e` |
| `toolchain.lock.toml` SHA-256 | `b7bd7a1fd0645f47330058199fc53b21ed43c6067c141ac05faef023d78366fb` |
| GHDL | `6.0.0 (tarball) [Dunoon edition]` |

Both standalone and integrated evidence now explicitly identify the loaded
VHDL emitter; all five previously identified compiler module hashes match.
Three earlier source inventories (channel, crossbar and authority) include
all compiler patch files by construction, so their only change is the added
patch digest. The other four predecessor manifests are byte-identical. No
historical predecessor artifact/evidence value was replaced. All 267 source
digest checks across the eight inventories (including 65 resident source
identities) passed a separate read-only audit.

### Clean pinned qualification

`./test anana-i` from clean commit `5d3d6f7c` completed with exit 0:

| Stage | Result | Outer wall time |
| --- | --- | ---: |
| Setup | PASS | 0.6 s |
| Registry | 13 passed | 1.1 s |
| ABI v2 | 21 passed | 0.4 s |
| Core / channels / crossbar / authority / inspection / journal / filesystem | 41 passed | 5258.7 s |
| Resident JTAG (including new reproducibility test) | 8 passed | 2085.1 s |
| Total | 83 tests passed, no skips | 7346.466 s |

To rerun the focused qualification use
`platform/fpgatool/test.sh -v test_jtag_transport`, or just
`platform/fpgatool/test.sh -v test_jtag_transport.JtagHDLTests.test_integrated_reproducibility`.
The full run independently reproduced all 472 canonical raw RTL identities
for both seeds. The actual-fabric GHDL scoreboard terminated at 663695 ns,
38 replies, trace `6f4538302c79e6d17652deb2a5115e3c83a6ba3f1a459beb25cb18071793320e`;
its original exact aggregate is
`cbcc23d00a921dde64140c764b489598b503ab3890e963683ee4496ac3b8d585`.
Standalone clock/CDC tests terminated at 803974 ns, 30 replies, and the
original standalone scan and synthesized VHDL hashes match the table above.
Minimal specialization re-elaborated 186 RTL files with zero BSCANE2
instances and the original exact minimal aggregate. The adapter, bench,
BSCAN model, CDC audit and reply counts remain identical. All seven earlier
validation source gates passed. The focused host overlay unit suite
(`PYTHONPATH=platform/fpgatool:platform/fpgatool/tests
platform/fpgatool/.venv/bin/python -B -m unittest -v test_dev_environment`)
passed 2 tests in 0.254 s; `git diff --check` passed.

The maintained simulation runner held the single shared scratch guard,
monitored host and separate Podman backing-volume availability every second
(with a 20,000,000,000-byte reserve plus shutdown headroom), and verified
container removal before releasing the guard. No reserve/capacity stop or
unresolved execution marker occurred. Immediately after qualification the
reacquired guard reported host free 53,125,963,776 bytes and external Podman
backing volume free 71,695,089,664 bytes; `podman ps` was empty. Before the
full suite host availability was 51,814,664 KiB. No manual lease, reclamation,
physical FPGA access, flash write, camera authorization, or broker bypass
was performed. No production or minimum-machine artifact changed.

Local reproducible diagnostic outputs and logs are under ignored
`.cache/task133/` (not required for the committed evidence; disposable under
the storage policy). Pre-fix probe log SHA-256:
`8d0577b6e28dc1831ade89ba941218b97297a9ca4a1240f350ed485507946849`.
Full pinned suite log SHA-256:
`e5a3bcb16bf48d09ffbefcdd12767fe2ca36fc3a8f599448bec2407f5b2056e1`.
