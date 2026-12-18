# Sparse ANANA-I routing — #120

The synthesizable `anana_i/crossbar.py` consumes the merged #132 ABI **v2**, as
required by `abi/v2/DOWNSTREAM.md`; the task's v1 preamble is superseded. This is
single-clock transport and admission, not grant enforcement or a new board target.
Production Raster Engine, the fixed-name MFS1 reader, flash format and physical
interfaces are unchanged. No raw-service adapter or deployable direct-service
bypass is provided. All service requests use the same authenticated dispatch.

## Static topology and trusted boundary

`make_crossbar(Topology(...))` returns `(clocked_function, result_type)`. Ports,
source bindings, exact route incarnations, service-lane assignments and cycle
budgets are compile-time constants. Validation rejects malformed/duplicate paths,
missing ancestors, unregistered ingresses, zero/wide identities, duplicate service
bindings and excessive tables. Hardware instantiates the configured lanes only:
component 255 does not allocate 256 physical ports. There are 1–4 physical
requester ports, at most four registered source bindings, 1–4 private service lanes
and at most 32 registered paths. Service-free ancestors return UNSUPPORTED;
unknown exact destinations return NO_ROUTE. No wildcard or suffix fallback exists.

Paths retain all four canonical components throughout dispatch. The flattened
lookup is a static implementation of the complete registered ancestor hierarchy;
it needs no nested hardware. Every ancestor is validated when constructing the
immutable table. Endpoint incarnations cannot change while this fabric runs.
Reconfiguration requires external isolation, a fenced domain reset and a newly
configured topology; live rebind is not implemented by this static component.

Every request uses a protected `attestation_t(source, endpoint, domain)` sideband.
An ordinary port accepts exactly its configured source. A provisioned trusted
port may attest only registered sources under its component prefix, with their
exact source-endpoint incarnations. Application/incarnation are selected from
constant bindings, never request subject fields. Attestation wires, topology,
service credit, private returns and reset inputs must remain inaccessible to
application firmware. A subordinate router must separately enforce these same
rules on its physical children. No frame bit can enable trusted-child status.

The trusted boot/lifecycle controller must establish live broker principals and
keep each physical ingress bound until its accepted work and offered outputs
retire. Multiple ingresses may map to the same principal: ordinary admission
checks **all** occupied service lanes for that principal. Retirement/rebinding
requires draining or acknowledged isolation; changing a sideband is not a fence.
Service-specific opcode/selector/UTF-8/unused-field validation and current live
principal/grant checks belong to the protected service/controller. The fabric
validates common version, transaction, reserved bytes, path, domain and endpoint.

## Admission, arbitration and storage

Inputs/outputs use pre-edge ready/valid semantics. Every offered service request,
requester response and byte is registered and stable until transfer or trusted
fencing. Private return readiness depends on registered output occupancy and saved
ownership, never requester ready. A one-entry return register deliberately inserts
a recovery bubble after a full slot drains. No ready/valid combinational cycle
crosses a service boundary.

One ordinary request per physical requester, one per authenticated principal,
one per destination and four globally. Successful admission saves the complete
request, authenticated source/principal, owner port, domain and private ticket.
All ordinary and rejected requests occupy a reserved requester response slot;
an invalid client can consume only its own slot. Global round-robin advances on
**admission**, admits at most one per cycle, skips ineligible sources and permits
independent services to execute/drain concurrently. A continuously eligible port
waits behind at most `ports-1` admissions (three maximum). Eligibility is lost while
its principal/destination is occupied or service credit is absent; no finite wait
is promised if consumers/services violate their declared progress bounds.

`admissible[j]` is a protected **reservation credit**, not combinational service
ready. Before asserting it, the service must guarantee full immutable result
staging (up to 8191 bytes), an execution deadline and its private downward resources
for the next admitted request. Admission consumes that lane's credit by holding
it occupied until the requester consumes its terminal. Services must honor saved
work even if their credit later falls. Their request-ready may stall at most 64
clocks. There are no nested synchronous requests while holding an ordinary slot;
FS-to-QSPI uses its separately reserved private lane. This fabric does not itself
allocate 32764 bytes of result RAM or implement authorization commit; those remain
service integration obligations and cannot be replaced with optimistic credits.

Private `dispatch_t` adds saved source, application/incarnation and a **domain-wide
monotonic uint32 ticket** to the unmodified ABI request. Private service returns
include that ticket; payload returns also include domain, which ABI byte beats
lack. Tickets never wrap; exhaustion returns EXHAUSTED until a fenced new domain.
A return is accepted for publication only on its original service lane with the
saved ticket/domain/transaction. Old/misdirected envelopes drain without releasing
or mutating another transaction. Service frames cannot choose a return address.
The service learns its principal only through this dispatch, and must authorize
and commit disclosure before offering any payload. Event channels remain absent.

Byte streams have one saved owner per requester and destination. The router
checks 0/1 last, the 8191-byte ceiling and no payload after last. It accepts a
terminal only after all buffered bytes drain and no service byte is offered.
Response length must equal delivered bytes; nonempty success requires a last byte.
Zero-length success has no beat. Error prefixes may omit last. Invalid matching
private framing latches MALFORMED_FRAME and cannot publish a terminal success.
Services must offer a terminal only after their final byte handshake; an early
terminal during an unfinished stream is a service contract violation. Authorization,
result contents and opcode-specific result lengths remain service obligations.

## Cancellation, first faults and reset

`controls` is an independent per-port ABI CANCEL lane. `cancel_ready` does not
depend on ordinary-slot occupancy, result backpressure or service ready. A valid
control must authenticate the saved source/domain and exactly match destination,
endpoint incarnation and transaction; all CANCEL noncommon fields must be zero.
Unknown, malformed, foreign and duplicate controls have no effect and no terminal
of their own. Because the frozen public CANCEL frame contains no private ticket,
ingress adapters must drain old controls before reusing a (principal, destination,
transaction, domain) tuple. A delayed duplicate after identical tuple reuse is
indistinguishable on this ABI; the router must not guess which generation it meant.
Matching cancellation sets one persistent service-side bit until
retirement, including while dispatch/last byte/response stalls. It never retracts
an offer. The service implements precommit CANCELLED at its bounded safe boundary
and preserves a postcommit result. The bit is a request to that controller, not
proof of quiescence. Ordinary request inputs cannot carry CANCEL.

Each service's configured positive uint64 budget bounds admission through terminal
consumption, including waiting, execution and retirement. Production budgets must
cover the actual worst-case opcode (including uncached resolve) plus retirement;
credits must not advertise a shorter deadline. Test budgets are 1024 cycles.
A deadline wins over accepting a new service result on the expiry edge. Offered
service-request/response/byte stalls may last 64 clocks; the 65th latches
CHANNEL_STALL. These counters saturate by fail-stop before wrapping. Deadline,
stall and matching malformed-private-frame failures stop new admissions and
service result intake. Already offered records may drain **once**, while unresolved
ownership remains reserved. No timeout-generated success, retry or forced release
exists. A separate system first-fault reporter may consume the persistent code.

Only trusted `fenced_reset` may destroy reservations. The caller must first isolate
**all** old producers/consumers and supply a fresh, globally nonreused nonzero
`new_domain`; its trusted bootstrap source owns nonreuse across the entire device
lifetime. The router locally rejects zero/immediately repeated reset domains by
remaining disabled. A held reset establishes the domain only on its first edge.
The reset edge suppresses all handshakes, destroys saved
requests/return buffers/tickets and starts the new domain on the next edge. An
unfenced endpoint restart never clears this component's reservations or fault.
Old-domain service bytes/terminals are rejected even when transaction/ticket
numbers repeat. Broker grants/sessions also require independently coordinated
reset; this component does not create or preserve authority.

## Reproducible software/HDL evidence

Run `./test anana-i` for ABI, registry, prior core/channels and fabric checks.
Explicit evidence refresh is
`platform/fpgatool/test.sh -v test_crossbar.CrossbarTests.record`.
The existing Podman/Nix simulation runner enforces shared capacity admission.
The worker has a 480-second process-group watchdog, GHDL phase deadlines and a
simulation-time watchdog. Missing tools, partial traces, skipped discovery,
coverage gaps, divergence or failed synthesis exit nonzero. Normal tests never
rewrite committed evidence. `tests/crossbar-validation.json` identifies all sources,
compiler/locks, stimulus, exact complete native/HDL traces, RTL and GHDL synthesis.
GHDL analyzes relative source paths so temporary directory names cannot change
source-location comments in the synthesized artifact; its full text hash is checked
on repeated runs, as are every emitted RTL file and complete behavioral traces.

The board-free fixture has two requester ports (one trusted subtree), two distinct
service ports, a registered child source, and a depth-four destination with sparse
255/254/253 components. Services in this generic transport fixture are external
trusted test actors; the extended child binding does not enable a production v2
service. Directed cases cover identity forgery, absent/malformed routes, stale
incarnations/domains/tickets, independent progress while another last byte stalls,
64-clock legal stalls, cancellation, held reset, fail-stop and reset. Additional
native tests check four-port round-robin fairness, multiple ingresses sharing a
principal, frozen wire vectors, the full 8191-byte stream and overflow rejection. An independent queue/
transaction oracle checks every native output; HDL checks the same outputs on
every cycle and complete trace files must agree byte for byte. Seeded traffic has
bounded independent stalls, service reservation credit and cancellation.

No placement/routing, 100 MHz timing closure, zero-hold acceptance or physical
qualification is claimed from elaboration/simulation/synthesis. Final machine
composition must integrate the protected broker, staging and deadline obligations,
audit resources/timing and pass separately authorized final physical qualification.
No FPGA, flash, UART or camera operation is part of these checks.

## Validation result — 2026-12-18

Based on merged local main `d2e924de` including #119. `./test anana-i` passed
13 registry tests, 21 ABI/model tests and 12 pinned core/channel/fabric tests.
The fabric trace contains 6600 cycles, including 5000 seeded randomized cycles,
1768 cycles with both services occupied, successful independent completion while
the other final byte was stalled, and directed fault/fencing cases. Native and
HDL trace SHA-256 both equal
`4239fe9e9170d7c4e2d65579dbd03ffd681f40ce7def6f5f1a2d8c064c1d36a3`.
All emitted RTL hashes and the full synthesized-text hash reproduced on the final
normal test run. The prior channels still agree across 18370 cycles; their
behavioral trace identity is unchanged. Their evidence was refreshed because the
routine runner now includes the new fabric suite.

`platform/fpgatool/test.sh -v test_file_reader test_mini_filesystem test_fault_reporter`
passed 39 additional tests. Filesystem upload text in those tests comes from mock
transports; no physical operations occurred. Four-port fairness, shared-principal
exclusion, frozen request vectors, full-length transfer and overflow checks passed
natively. No skips or human observations were used. The existing shared capacity
guard admitted every simulation; temporary HDL/trace outputs were reclaimed by
the worker. No compiler pins, production hardware sources or qualification
artifacts changed. Final machine staging/authority/timing/physical gates remain
with their downstream integration tasks.
