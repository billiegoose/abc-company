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
