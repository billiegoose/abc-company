# Validation and review record

Software-only work begun December 17 and checked through December 18, 2026
(America/New_York). Worktree base and audited production sources:
`dd215a8a5b7479ab347dd984da4661e7d4e89cb7`, latest merged local main at task start.
Branch: `yardmaster/abc-company/130-formalize-general-anana-capability-broke-r4`.
No merge, push, PR, live credential read, service restart, authorization, camera,
FPGA, flash, RTL, filesystem-format or production-service change was performed.

## Exact commands and observed results

| Command | Observed result |
| --- | --- |
| `bash projects/anana-i/authority/check.sh` | PASS: Lean 4.33.1 (commit 819816b2e0a3bf405af45ae5c7af2491d8f5bee6); 118 public theorems compiled and axiom-audited; 48 distinct exact paper references checked; 113 executable generic/APPLEPIE assertions passed; 5 isolated implementation fixtures passed. Source hashes for 42 pinned files, historical archive checksum and paper source/PDF hashes matched. |
| `(cd platform/lab_broker && python3 -m unittest discover -s tests -v)` | PASS, initial full isolated broker regression. Verbose harness output was truncated; the subsequent quiet run below records the complete count. |
| `(cd platform/lab_broker && python3 -m unittest discover -s tests -q)` | PASS: 77 tests, 48.126 seconds, no skips reported. Existing suite exercises temporary sockets, SQLite transactions, independent namespaces, shell/agent/app clients, camera admission, restart/reboot, compatibility fences, lost replies and failure paths. |
| `python3 projects/anana-i/authority/build-paper.py` | PASS: Tectonic 0.17.0, cached resources only, 5-page two-column PDF; no overfull horizontal or vertical boxes. Source/PDF hashes and compiler version recorded in `paper-build.json`. |
| `mutool draw -q -r 110 -o /tmp/anana130-r4-paper/review-%d.png projects/anana-i/authority/PAPER.pdf` | PASS: all five final pages rendered for visual review. Rendered images are temporary review artifacts, not repository inputs. |
| `mutool draw -q -F txt -o /tmp/anana130-r4-paper/review.txt projects/anana-i/authority/PAPER.pdf` | PASS: text extraction for completeness, identifiers and reproducible-command checks. |
| `python3 -m py_compile projects/anana-i/authority/check.py projects/anana-i/authority/build-paper.py projects/anana-i/authority/test_applepie_audit.py` | PASS. Bytecode is ignored and not committed. |
| `tar -tzf projects/anana-i/authority/history/interconnect-v1-draft.tar.gz` | PASS: complete historical ABI SPEC/JSON/reference/vectors and `test_interconnect_v1.py` present. Source revision `2d2b1fa7776cd8788fc524b5ed13bbda737168b6`; byte checksum in manifest. |

The proof gate bypasses elan's auto-installing shim and rejects a missing or
wrong pin. It uses fresh temporary `.olean` outputs, finite heartbeat/depth
limits, 60-second subprocess timeouts and nonzero-on-failure execution. It scans
code for proof escape hatches and audits every public theorem, not only the
paper's named results. No custom axioms or placeholders are admitted; standard
Lean logical axioms are explicitly allowlisted. Compilation is not merely a
build-only smoke test: the executable main runs both generic and APPLEPIE traces.

No Swift application code changed, so the native app was not rebuilt or launched.
No broad FPGA/Nix implementation tests were needed or run. Lean, cached LaTeX,
SQLite fixtures and PNG rendering were small software operations; measured host
availability before paper work was 36,088,840 KiB, above the 20 GB reserve.
No shared capacity or physical-board reservation was acquired or disturbed.

## Main results and review focus

The 13 principal results M1–M13 are isolated in `Results.lean` and listed with
hypotheses in the paper. The total count of 118 includes supporting transition
facts, reachable-state invariants, adapter properties and counterexamples; it is
not a claim of 118 independent security contributions.

The model's strict safe-reassignment property does not hold for current broker
expiry/death recovery. Five temporary-state tests reproduce both unfenced
reassignment paths, active-sequence retry after revocation without new admission,
attempted/uncertain journal semantics, and the actual loss of contested-handoff
intent when a waiter expires while an operation remains active. Existing production tests intentionally
continue passing their current policy. No production behavior was changed.

Formal coverage includes issuance provenance, unauthorized entry rejection,
non-escalating exact-name administration, principal/incarnation separation,
immutable catalog identity and named rebinding, consent replay/session binding,
suspension/revocation/reset, bounded conditional observations with delivery-time
checks, reservation exclusivity, stale fences/operation IDs, drain, unresolved
work across death/expiry/restart, and trusted reconciliation.

APPLEPIE coverage combines named adapter proofs and executable traces for
registration vs authorization, separate shell approval, cooperative agent
identity, app restrictions, FIFO renewal/cancel/expiry, definite dead-waiter
retirement before contested-tenure accounting, delayed handoff with no active work,
non-latched handoff during active work, exact idle and
application checkout boundaries, camera role/connection/TCC gates, revocation,
natural completion, abandonment, uncertainty and restart. Wire receipts,
process-inspection internals, persistence and compatibility exclusion are covered
by source mapping and existing isolated implementation tests, not claimed as
verified Lean refinements.

Review the explicit noncascading administrative revocation, suspension of ordinary
use only, namespace-qualified exact selectors, global event invalidation,
provisioning limits, one-lane execution model and external trust assumptions.
`APPLEPIE-AUDIT.md` records discrepancies and proposed follow-ups;
`REFINEMENT-117.md` supplies the staged ABI/RTL plan. No pending hardware or
operator observation is required to complete this software research task.

Final visual review inspected all five rendered pages. Body text, equations,
fully qualified theorem references, numbered main results and outcome table are
readable, with no clipping, overlap, missing glyphs or overflowing columns.
The long source revision and regression command were given layouts preserving
legibility and command spaces. Paper source and final PDF hashes match the
successful build record. Whitespace and staged-scope checks passed before commit.


## Review fixes, December 18, 2026

**Retired trusted identities.** Unfenced restart now keeps only already-live,
non-retired root/picker identities. It retains all retirement tombstones and
retires other live subjects. Root and picker receive no exception to retirement;
recovery of a retired boot authority requires a fresh fenced domain and fresh
trusted incarnations. `Anana.Execution.reachable_retirement_safe` is an inductive
invariant over every execution transition, including generic policy changes and
restart. `Anana.Results.execution_incarnation_retirement` establishes persistent
inactivity plus ordinary/admin denial through arbitrary execution continuations.
The executable trace covers both trusted identities, repeated restart, rejection
of old incarnation registration/session reopening, and distinct fresh-domain
trusted identities. The existing unresolved-operation safety property still holds.

**Contested-tenure source fidelity.** The adapter consults contested-tenure
handoff only when no operation is active, matching the audited Python code.
Traces cover delayed polling without active work, completion while a waiter is
still live, and expiration of a waiter during active work. In the last case the
owner remains and may admit a fresh operation after completion.
`test_expired_waiter_during_work_does_not_latch_contested_handoff` reproduces
admission at t=0, queueing at t=590 and reconciliation at t=620 against the real
broker in a disposable namespace. The adapter theorem
`Anana.ApplePie.active_operation_does_not_latch_handoff` proves release-flag
preservation for an active operation and live holder. The audit and paper now
explicitly distinguish actual behavior from the stronger proposed latched-yield
policy. Production behavior is unchanged.

Re-ran the full authority gate (118 public theorems, 48 distinct paper references,
113 trace assertions and 5 isolated fixtures), all 77 existing isolated broker
tests (48.126 seconds), and Python compilation. Rebuilt the PDF offline without
overfull boxes, overwrote the previous temporary page renders, and visually
inspected all five updated pages. Equations, the expanded M3 retirement result,
new handoff discussion, theorem names and outcome table remain readable without
clipping or overlap. Source/PDF provenance hashes were regenerated. No app/UI
screenshots or production sources changed, and no physical access occurred.
