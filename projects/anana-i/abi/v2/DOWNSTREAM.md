# Downstream reconciliation — #132

ABI 2.0 frozen at commit `66d1a84e6246960eadf415422fc35297856bde03` before
editing either ticket. The initial follow-up pruned irrelevant retired-principal bookkeeping. Review
fixes then enforced commit-before-disclosure and recursive route validation; the
specification now presents those existing obligations as concise bullet lists.
The wire schema is unchanged.
`downstream-revisions.json` retains exact old/new titles, descriptions,
acceptance criteria, saved timestamps, dependency IDs and verified unchanged
fields. The supported documented Yardmaster REST API was used, with its required
`X-Yardmaster: 1` mutation header, followed by fresh GET verification. No database
writes, action/start endpoints, task launches or dependency edits occurred.
Both tickets were Ready, never started, with no active run at preflight and
remained Ready with their dependency edges and unrelated gates intact.

| Ticket | Revised title | Exact semantic changes |
| --- | --- | --- |
| #122 | Implement coherent principal-bound grant inspection and authorized JTAG access | Replace owner/target/token-generation dumps with subject/incarnation, selector, rights, conditions, lifetime and logical admin/session state. Separate INSPECT_SELF and explicitly granted broker inspection. Root/JTAG have no implicit data privilege. Keep coherent bounded capture, independent host decoder, deterministic serialization and stall/cancel gates. Fenced reset destroys authority; bootstrap grants require fresh trusted issuance. Keep protected state/alias/overlap denial, optional JTAG and no writer/persistence. |
| #124 | Expose MFS1 as a scoped principal-authorized read-only streaming service | Replace exclusive file capabilities/CLOSE/transfer with named and namespace-qualified exact-object authorization. OPEN_HASH returns a reference without minting READ. Require scoped LIST/HISTORY plus RECORD for storage metadata; protect names, hashes, aliases and overlaps. Require independently authorized shared readers, revoke/retire denial, safe transient cleanup without CLOSE and no stale-reference bypass. Keep actual broker/QSPI integration, byte-exact native/HDL/backpressure tests, boot faults, bounded chunks, prior regressions and separate physical qualification. |

#122 still depends on #121; #124 still depends on #123. Each now has five explicit
criteria (previously four). Full original descriptions/criteria are preserved in
the revision record, including all common physical/capacity safety boundaries.

Only #122 and #124 were authorized for revision. Remaining inconsistencies below
are follow-ups, not changes or authorization to start work:

- #125 still names ABI v1 and immutable inspection grants. It must use v2 frames,
  fresh authenticated ingress/domain binding, explicit broker inspection READ,
  scoped filesystem grants and reset fencing; retain all existing CDC/clock-stop,
  malformed-frame and non-JTAG specialization gates.
- #126 still names ABI v1, `files read HASH` without an originating Name and
  unscoped `files list`. Its CLI needs explicit named versus snapshot selection,
  exact-name metadata scopes, principal authorization and inspection semantics.
  Preserve binary-safe output, host hashing, subprocess tests and lab-lease gates.
- #118 already explicitly consumes replacement #132 and must implement the
  proposed 04/05 diagnostic allocations alongside preserved 01/02/03 and legacy
  ranges; no change requested here.

- #119, #120 and #123 retain the common v1 preamble; their channel, routing and
  query implementation must consume v2 widths, domain/principal separation and
  scoped query semantics from #132. #121 already explicitly refines #130/#132.
  These tickets were read only and were not revised.
