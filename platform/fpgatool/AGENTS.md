# Development environment

- Use `./test.sh` for Python tests. It prepares the patched Pypeline runtime and
  runs in the pinned Podman/Nix simulation shell with GHDL and compiler dependencies.
  It forwards unittest arguments, e.g.
  `./test.sh discover -s tests -p 'test_mini_filesystem*.py' -v`.
- To configure direct `.venv/bin/python` invocations or an IDE interpreter, run
  `.venv/bin/python scripts/setup-dev.py`. Repeat after recreating `.venv` or
  changing the toolchain pin or patches; no manual `PYTHONPATH` is required.

# Agent lab access

Follow [the shared lab checkout contract](docs/applepie-lease.md). Native Codex
threads use T3's actual injected identity and `./fpga lease checkout`; PGC
uses its actual routing session. Do not substitute a human shell authorization.
After operator permission, `./fpga capture board` or `./fpga capture monitor`
returns an APPLEPIE JPEG path for the native image tool. Check in when finished.
No lease is required for software-only work.

# Human FPGA qualification

When a physical FPGA qualification step needs the operator's attention (for
example, permission to configure the board, inspection of VGA output or LEDs,
mouse movement, or other physical interaction), notify the operator through ntfy
and wait for their response in the current T3 thread. Do not fail or abandon a
task merely because the operator has not responded yet.

1. Post a clear request in the current T3 thread, identifying the target, the
   requested action or authorization, and the expected observations. Obtain the
   actual link to that thread using `t3 thread list --json` (from the project or
   worktree; use `--project` if necessary). Identify your own thread by its task
   and title; do not guess a thread ID or select an unrelated thread. If needed,
   use `t3 thread show --json <thread-id>` to confirm the link. The CLI may return
   the link in Markdown form; extract the raw HTTPS URL for the notification.
2. Publish a concise notification to the operator's ntfy topic using the tested
   HTTP procedure below. Replace the example URL and message with the actual
   thread link and requested action. The `Click` header makes the notification
   open the T3 thread. No installed `ntfy` CLI is required.

   ```sh
   thread_url='https://app.t3.codes/threads/ENVIRONMENT/THREAD'
   curl --fail-with-body --silent --show-error --max-time 20 \
     -H 'Title: ANANA FPGA qualification needs attention' \
     -H "Click: $thread_url" \
     --data-binary 'Task #N: Please inspect the VGA output and reply in this T3 thread.' \
     'https://ntfy.sh/poor_girls_codex_billiegoose'
   ```

   Check that the request succeeds and returns a message ID. This confirms
   publication, not receipt or authorization. If publication fails, report the
   error in the T3 thread and retry cautiously; avoid repeated notifications for
   an unchanged request. Keep notification contents minimal and never include
   credentials, private logs, or other sensitive material.
3. Wait for the operator's reply using the agent harness's human-response wait
   mechanism, or bounded `sleep` calls when no such mechanism is available.
   Remain responsive to incoming messages and keep the qualification pending.
   Do not busy-poll, repeatedly notify, fabricate an observation, or treat
   silence as a failed physical test. Resume only after receiving the required
   explicit response.
4. Preserve the existing physical authorization, exclusive board ownership,
   and qualification evidence requirements. A notification is not authorization
   to configure the board, write flash, or access a camera. Keep any authorized
   live test and its resource lease within their permitted duration. If that
   duration expires, safely end the physical session, release resources as
   required, preserve the pending evidence, and obtain fresh authorization
   before resuming. Do not extend authorization implicitly or mark a pending
   observation as passed.

The ntfy HTTP publication and clickable T3 thread notification were tested with
and confirmed by the operator on 2026-12-02 (task #34).

# FPGA design guidance

Apply these guidelines throughout the ANANA workspace when creating or
modifying FPGA designs, including RTL generated from Python or PipelineC.

## Correctness by construction and conspicuous failure

The architecture should make incorrect execution impossible under its stated
operating contract, rather than attempt to recover gracefully from incorrect
execution. A violation of an established architectural invariant is a bug,
not an additional operating condition to support.

- Guarantee deadlines, storage capacities, throughput, and ownership constraints
  by construction. Derive conservative worst-case bounds and enforce them at
  the admission boundary. Measurements and passing examples are useful evidence,
  but are not substitutes for an architectural guarantee.
- Reject invalid or inadmissible external work before execution. Once work has
  been admitted, the hardware must fulfill its contract. Do not transfer the
  burden of correctness from admission to runtime recovery.
- Do not spend hardware resources on recovering from scenarios that the design
  guarantees cannot occur. Avoid speculative retry paths, deadline-triggered
  cancellation, fallback rendering, and automatic resynchronization introduced
  solely to accommodate violations of internal invariants. Such mechanisms
  increase resource use, critical-path complexity, and the state space that
  must be verified.
- Never silently conceal an internal invariant violation. Prefer an obvious,
  persistent, reproducible malfunction to a plausible-looking but incorrect
  result. In a display engine, conspicuous visual corruption is preferable to
  silently dropping pixels, blanking a scanline, or substituting stale data.
  A visually subtle defect may be mistaken for a dead pixel or a scene error.
- Prefer simulation assertions and unmistakable diagnostics over automatic
  recovery. A sticky fault indicator or conspicuous diagnostic display can be
  appropriate when it aids debugging without hiding the violation or burdening
  the normal datapath. Do not require synthesized defensive checks for every
  invariant when the guarantee can instead be established by construction.
- Qualification must fail when admitted work violates its contract, even if
  subsequent output happens to be correct. Test invalid external inputs at
  the admission boundary. Deliberate invariant-breaking experiments are useful
  for debugging, but successful recovery is not evidence of architectural
  correctness.
- Distinguish impossible internal failures from legitimate external operations
  and environmental conditions. Reset, clock synchronization, and external
  protocol validation remain valid requirements where the operating contract
  calls for them. Do not assume that an external request implies a need for
  immediate interruption; prefer scheduling it at a quiescence boundary.
  Preserve necessary safety, security, and isolation boundaries; conspicuous
  failure does not authorize access to another owner's memory or violation of
  electrical limits.
- When an allegedly impossible failure occurs, investigate the violated
  assumption, implementation defect, or incorrect bound. Repair the guarantee
  rather than expanding the normal state machine to accommodate the bug.

For real-time rasterization specifically, a missed scanline deadline after
scene admission is an architectural assertion failure. The design goal is a
renderer that cannot miss its deadlines, not one that hides missed deadlines.

## Scheduled transitions instead of cancellation

Bounded hardware computations should normally run to completion. If the
architecture establishes a finite worst-case execution time, changes can be
scheduled around that bound instead of introducing interruption, rollback,
and recovery into every participating actor.

- Queue requests to change active configurations, programs, or scenes. Keep
  the active transaction's inputs and generation immutable until completion.
- Identify natural quiescence boundaries in the pipeline schedule. Stop
  issuing new work after the final scheduled transaction, let downstream
  consumers retire normally, and transfer ownership only after completion.
- Prefer one explicit activation boundary over repeated generation comparisons,
  cancellation propagation, and restart machinery throughout the datapath.
- Do not add cancellation merely because it is familiar from software. Its
  latency, resource cost, timing fanout, and verification obligations must be
  justified by an actual requirement that cannot be satisfied by scheduling.
- For rasterization, queue the next scene address and prepare its assets in
  advance. Complete and publish the current frame's final scanline normally.
  After the relevant consumers drain, select the next prepared, admitted scene
  during vertical blanking, with a guaranteed startup budget for the next
  frame. If preparation is incomplete at the selection cutoff, retain the
  current scene for another frame. This is scheduling before admission, not
  recovery from a missed rendering deadline.
- Asset storage, palette access, and clock-domain ownership must remain valid
  through the transition. A pending address alone is not evidence that its
  assets are ready. Do not overwrite active assets before their final use.

## Performance planning

For substantial FPGA implementation changes, the [incremental mapped
qualification and ticket-authoring contract](docs/incremental-hardware-qualification.md)
is mandatory across the workspace: full-capacity device/latency allocations,
RAM-backed bulk storage by default, independent behavior/native/HDL evidence,
pinned guarded mapping and structural review at each implementation milestone,
and scheduled integrated routing and final qualification. Apply its scoped
exceptions explicitly. No simulator or HDL synthesis substitutes for mapping;
no advisory mapped ranking substitutes for routed timing acceptance.

- Optimize and debug incrementally. Organize the design into appropriate
  hierarchical blocks and partitions so major blocks can be evaluated separately.
- Register all block inputs and outputs, accounting for the resulting latency in
  interfaces and integration.
- When compiling major blocks individually, target a higher speed than the final
  design requires. Retain approximately 10–20% timing margin at the block level to
  help achieve timing closure after integration.
- Plan around the resource types and locations available in the target device
  while coding the design, including RAM blocks, DSP blocks, PLLs or equivalent
  clocking resources, and transceivers where available.
- Pipeline the design to improve performance, keeping data and control signals
  aligned through the added stages.

## Synchronous design practices

- Follow synchronous design practices to simplify timing constraints and improve
  reliability across process, voltage, and temperature (PVT) conditions.
- Use clocked state transitions. Avoid asynchronous logic that depends on
  propagation delays or clock skew for correct operation; those assumptions do
  not scale reliably across device families, architectures, or speed grades.
- Account for glitches and race conditions when interfacing with asynchronous
  signals, and synchronize crossings appropriately.
- Provide appropriate timing constraints so synthesis and place-and-route tools
  can optimize the design and produce meaningful timing analysis. Synchronous
  structure alone does not guarantee timing closure; check timing after fitting
  or place-and-route and after integrating blocks.

These guidelines are adapted from the supplied Intel Quartus Prime Pro Edition
guidance, sections 1.5.1, “Performance Planning General Guidelines,” and 1.5.2,
“Follow Synchronous Design Practices.” For further background, see “Synchronous
FPGA Design Practices” in the Intel Quartus Prime Pro Edition User Guide: Design
Recommendations. Apply the principles using this project's target device and
toolchain.
