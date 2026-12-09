# Nix Vivado integration (#63)

The evaluated target registry selects the same logical Blink and parity design
sources for both backends. The Vivado graph binds the evaluated recipe, private
receipt digest, pinned compiler environment, ordered RTL, synthesis checkpoint,
routed checkpoint and acceptance before packing. The vendor stages are local
host artifacts, not substitutable Nix derivations. No proprietary installation
or checkpoint entered the Nix store. Public compiler objects alone were
provisioned through the admitted offline Nix adapter.

Use the existing named-target CLI with `--engine nix`, a valid capacity owner
SHA-256 and a bounded peak estimate. Explicitly enroll a new receipt when
reviewed scripts or execution settings change. Select it with
`FPGATOOL_VIVADO_RECEIPT`. The canonical fixed profile uses 600 seconds;
automatic parity uses the separately enrolled 1200-second profile, matching the
legacy native duration. All other private execution limits are unchanged.

```sh
python3 tools/fpgatool/vivado_identity.py enroll --receipt /private/path/fixed.json
python3 tools/fpgatool/vivado_identity.py enroll --receipt /private/path/auto.json --batch-seconds 1200
FPGATOOL_VIVADO_RECEIPT=/private/path/fixed.json ./fpga build --target fpgatool/blink-vivado --engine nix --capacity-owner-sha256 "$owner" --peak-bytes 5000000000
```

## Measured results

All three final attempts at `5f87387` passed implementation and independent
qualification replay. Exact generated RTL parity checks passed for both parity
variants. All clocks met 100 MHz; hold violations and unconstrained internal
endpoints were zero. The only reported DRC warning was CFGBVS-1. No physical
board operation or physical qualification was performed.

| Target | Setup slack (ns) | Hold slack (ns) | LUTs | Registers |
| --- | ---: | ---: | ---: | ---: |
| Blink | 4.370 | 0.251 | 41 | 33 |
| Explicit parity | 7.714 | 0.225 | 10 | 14 |
| Automatic parity | 1.896 | 0.155 | 274 | 193 |

Automatic characterization confirmed 127.535 MHz versus 78.858 MHz initially,
with mix latency 1 and fixed latency 2. The original 600-second attempt timed
out during characterization and published no bitstream. Its evidence was
retained alongside successful attempts. The public environment realization
was cold once and reused warm for the subsequent builds.

Protected local evidence: `~/.local/share/abc-company/fpga/evidence/vivado-nix-63-5f87387`.
Private receipts remain outside Git. Their digests are recorded in the build
manifests; earlier enrollments were not overwritten.

35 Vivado tests, 33 Nix tests and 8 build-manifest tests passed. In the broader
qualification suite, 34 tests completed successfully and one camera-evidence
test could not run because Pillow was absent from the existing Python
interpreter. The three real build-evidence replays passed independently.

## Round 1 review hardening

Map, route and pack receipts now include the ordered identities of the exact
stage-local execution inputs. Mapping stages only the expected HDL, XDC and
implementation Tcl; routing stages the implementation Tcl and packing stages
the bitstream Tcl. Each local input must match its upstream artifact, is checked
before and after execution, and is required in both the stage manifest and the
outer qualification inventory. Unexpected glob-matching RTL entries fail closed.
Downstream execution also compares predecessor receipts with the captured stage
manifest hashes, not just a freshly reconstructed internally consistent receipt.

The expanded Vivado suite passed all 38 tests, including a full qualification
fixture with rehashed modified inputs, omitted inventory entries, missing files,
and unexpected RTL. The earlier three real build results remain historical
qualification evidence for `5f87387`; they do not qualify the revised script
identity. Fresh private receipt enrollment and real build/replay are required
for the revised implementation. Task #61 held the shared capacity lease during
this review, so no vendor execution or additional capacity allocation was started.

## Round 2 — merged-source requalification

Merged local main at `d07549c` into the task branch, resolving the single
`nix_targets.py` conflict by retaining both raster and private Vivado target
dispatch. All three real targets rebuilt and independently replayed successfully
at merge commit `4b83177`, using fresh private input enrollment for the 600-
and 1200-second profiles. The earlier receipt identities remain unchanged.
The merged storage policy preserves the 20 GB host reserve; the existing
rootless Podman machine was restarted and the builds used an admitted warm-only
reservation (5.5 GB lease, 4 GB per operation). No quota change was necessary.

The actual Blink evidence was copied to a temporary fixture and replayed with
five distinct stage-local inputs individually modified and their outer hashes
recomputed, omitted from the inventory, and removed along with their inventory
entries. All 15 probes were rejected, as was an additional unexpected RTL file.
Both unmodified and restored real evidence passed. The protected originals
were not modified. Fresh evidence for all three targets, including exact input
receipts and private local checkpoint files, is retained at
`~/.local/share/abc-company/fpga/evidence/nix/vivado-nix-63-4b83177`, with a
hash-verified retention inventory. No physical operation was performed.

## Public environment context hardening

Before consuming a realized public Nix environment, the private executor now
requires its retained execution receipt to match the current resolved worktree,
capacity owner digest and independently discovered guest store mount. Historical
closure replay deliberately does not depend on today's lease or mount. This does
not relax the existing exact-source and private-receipt identity requirements.
Focused regression coverage rejects mismatches and missing context fields;
all three previously protected environment receipts also pass the closure
validator with and without their recorded context. The real vendor builds
remain qualified evidence for `4b83177`; this validation-only change was tested
without vendor execution. A subsequent build must use a fresh enrolled receipt
covering the revised script bytes.
