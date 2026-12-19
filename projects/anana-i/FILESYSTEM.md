# Scoped principal-authorized MFS1 service (#124)

`anana_i/filesystem.py` joins the #121/#122 secured fabric to the #123 strict
immutable journal. Public ingress is the existing ABI v2 request, response,
payload and cancellation transport. The filesystem lane has no external
producer or supplied disclosure guard. `filesystem_qspi.py` owns the physical
QSPI command path, with generic startup held at array op NONE and verify-only
QE, followed by the existing read-only quad-output burst engine. The pin mux
changes owner only after startup is idle; neither block addresses nor the
private block return are public outputs of the QSPI composition. Legacy fixed-name
readers, standalone ANANA core and Raster Engine are unchanged.

## Trust and result staging

The broker authenticates and authorizes the exact selector before dispatch.
Named READ resolves the latest FF row, including deletion/absence handling;
snapshot READ and OPEN_HASH resolve the requested same-Name digest across all
retained candidates. The immutable volume and journal verification establish
that the selected binding stays current through commit. No raw address or
metadata prefix is disclosed. Exact-name LIST/HISTORY require RECORD as well
as their operation right; the journal filters protected names, protected
hashes, aliases and overlapping extents before staging. OPEN_HASH writes only
digest and little-endian uint32 size, never creates a grant. A protected
verification port can resolve a current binding before admin INSTALL; a single
same-domain certificate is stored, not authority. The root or delegated admin
must still satisfy normal policy, same Name and current object checks. Root may
issue named grants on absent names. A physical volume is immutable within a
domain; a changed flash requires fencing, fresh mount/domain and new grants.
The physical profile does not claim permission persistence across reconfiguration.

A 128×512 synchronous RAM is the full private 8192-byte allocation (8191 usable).
No payload is offered until all output bytes are sealed and the matching ticket,
domain, transaction, live principal, grants, conditions, lifetime and selection
are checked on the broker's commit edge. Zero-byte errors are also reauthorized
before revealing their class. A matching cancel before commit discards all
staged bytes; after commit the result finishes under its saved authorization.
Failed commits are emitted by the broker only. The endpoint has no CLOSE or
exclusive grant/permission owner; transient RAM is released on successful
service terminal handshake or a broker rejection, and the fabric reservation
remains until the requester terminal drains. Reset requires fencing all ends.

## Bounds

The journal's full uncached resolve budget is reserved for READ/OPEN_HASH;
LIST/HISTORY reserve 4M clocks, admin/lifecycle 4096 committed clocks. Separate
4M retire/cancellation deadlines apply at the broker. The private lane uses
one 1–64-byte read at a time and packs every unpausable wire byte. The wire
cost is 400+20×64 clocks plus at most 20 clocks for completion and registered
handoff, below the 1720-clock contract. Stage read adds one synchronous RAM
clock per 64 bytes. Even with 64-cycle consumer stalls the full result retires
within 4M. Widened 64-bit range arithmetic prevents offset+length wrap.
The stage RAM is disjoint from the journal index and classifications.

The #123 classifier is corrected here to honor the independent N² comparison
ceiling as well as the 4M elapsed-cycle bound. Each protected-name outer row
scans all N rows; each row not marked directly scans all N rows for aliases.
At least P of N are marked directly, so the two scans together do at most
N² comparisons. An internal comparison counter adds fail-closed enforcement.

## Qualification

The native integration test exercises the actual secured broker and journal
with independent ABI v2 flash fixtures and byte-level scoreboards. The QSPI lane
has a separate pin-edge flash stimulus, covering verify-only startup, QE-disabled
fault, exact short/full blocks and the 1720-clock limit. The canonical HDL
fixtures elaborate the block-lane and physical-QSPI compositions; the pinned
regression records exact source/compiler/RTL, RAM instances, native/HDL trace
and synthesis identities. These are software qualification, not a physical
board, timing or placed resource claim. No hardware is accessed by the tests.

### Recorded software qualification (2026-12-19)

- Actual broker/journal native integration, private endpoint, verify-only pin
  model, bounded QSPI block transfers, timeout/fault guards, partial-stage
  discard, cancellation and prolonged consumer stall tests passed.
- Block-lane canonical native/emitted HDL: 5,013 exact matching cycles through
  the actual secured broker, recorded in
  [tests/filesystem-validation.json](tests/filesystem-validation.json).
  Native and HDL trace SHA-256:
  `71a001d6ed7e32cce25d24493fe2de90ba733a815f26b4afb71a83795b0e719c`.
  GHDL synthesis SHA-256:
  `0836a0f6ed5bb0be82ef7855bab88518bdc35a118d3fac8d7d2f5a23ab9b86e3`.
- The complete physical-pin composition also passed board-free GHDL synthesis
  ([tests/filesystem-qspi-validation.json](tests/filesystem-qspi-validation.json),
  520 emitted RTL files; synthesis SHA-256
  `7b63f0c5f54cc60df0e0013b9e419e838c0a4fedbe27cfae3696f57c87cce817`).
  This is synthesis evidence, not a physical-pin HDL parity trace or a placed
  resource/timing result. Both canonical compositions instantiate exactly
  128×512, 1024×512 and two 1024×1 memories.
- The corrected journal passed its independent native/HDL and synthesis
  regression, including the full native occupancy stress and the comparison
  and cycle ceilings (see [JOURNAL.md](JOURNAL.md)). Independent ABI v2 vectors,
  subsystem registry, authority, channels, crossbar and inspection regressions
  passed. Predecessor trace hashes are unchanged; the authority and inspection
  synthesis evidence was regenerated. The inspection manifest inventories all
  ANANA I Python sources, including the two filesystem modules not reachable
  from its boundary; their source hashes were refreshed after the final
  filesystem-only fault-path changes. Channels/crossbar inventories were
  refreshed for the root test selector; their exact HDL replays passed.
- Focused legacy MFS1 readers/host filesystem, QSPI, core and fault-path tests
  passed. No physical FPGA, flash or camera operation was performed. Mapped
  resources, routed timing and physical CLI qualification remain downstream
  obligations in #127 and #128.
- `./test raster-engine font` passed all eight stages, including native Raster
  simulation (1,528.8 seconds) and 97 Font tests. An earlier outer harness
  timeout interrupted the regression. Before retry, the exact owned container's
  create/start/died/remove lifecycle and absence were verified under the shared
  scratch lock; only its stale marker was cleared. The complete retry ran under
  the normal capacity guard, exited zero and cleared its own marker; no storage
  reclamation, capacity override or physical operation was performed.
