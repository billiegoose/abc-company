# Nix compiler parity qualification — 2026-12-11

Task #82. All four current parity targets passed software qualification at implementation revision `f043d91c408e564e7ca0e3a67e95c1638e435def`. No physical board operations were performed.

## Exact-artifact results

| Target (under `tests/regression-suite/`) | Initial sweep (MHz) | Confirmation (MHz) | Added mix cycles | Final routing acceptance | GHDL |
|---|---:|---:|---:|---|---|
| `pypeline-parity-auto` | 70.25 | 146.86 | 2 | 162.34 MHz; 0 modeled hold violations | 512 cycles passed |
| `pypeline-parity-auto-vivado` | 78.858 | 127.535 | 1 | setup +1.896 ns; hold +0.155 ns | 512 cycles passed |
| `pypeline-parity-registers` | — | — | 0 | 361.40 MHz; 0 modeled hold violations | 512 cycles passed |
| `pypeline-parity-registers-vivado` | — | — | 0 | setup +7.714 ns; hold +0.225 ns | 512 cycles passed |

All targets retain the 100 MHz constraint. The automatic cases retain a failing first measurement, a measured latency adjustment, a distinct confirmation run, the fixed two-cycle region, and bounded AUTO_FSM evidence. The explicit-register cases use the same unchanged fixture with zero automatic mix cycles. OpenXC7 timing is modeled, not vendor signoff.

## Implementation

- Both OpenXC7 targets use the shared elaborate/map/route/accept/pack graph. A separate Nix GHDL proof consumes the same immutable ordered RTL and binds its elaboration NAR, stage manifest, fixture digest and transcript.
- The Vivado variants use the reviewed private Nix environment and stage receipts, with ordered staged RTL validation and the existing backend-report replay. All four have the named `parity-exact-rtl` qualification check.
- Source-based and named parity builds dispatch to Nix, including selection of the reviewed Vivado variant. The physical adapter admits only the reviewed volatile manual observation contract.
- The first automatic Vivado run timed out during confirmation under the 1200-second deadline. The automatic profile now uses a bounded 1800-second deadline; the fixed profile remains at 600 seconds. Private receipts were re-enrolled after comparing the observed installation, runtime, device data, scripts and execution settings to the approved inputs. No memory, CPU, scratch or network limits were relaxed.

## Retained evidence

Archive: `$HOME/.local/share/abc-company/fpga/evidence/task82-parity-f043d91`. All 727 files (107,533,398 bytes) were copied and verified against their source identities. Inventory SHA-256: `85a1c950c917dada74d34f7d637ee659c9bd0d37e769660475aa9db4e3fd49a3`. These are exact exported files, not a claim of permanent Nix store rooting.

| Target | Bitstream SHA-256 |
|---|---|
| `pypeline-parity-auto` | `79f8ee8cea818b883f5227af82a8e8f9569144b2fe0e404b323d3281a2803836` |
| `pypeline-parity-auto-vivado` | `bf6ac9311f39ddf7904a4def77a52a4f282b4a14b379544221e722bc8351e86f` |
| `pypeline-parity-registers` | `d103cfa3f818902f35972445e2ed5372f33cb28af65d36445404742dd42b69b1` |
| `pypeline-parity-registers-vivado` | `736a5fd0f3f08c20d2fd7ecd760ba43ed19ff648a4d2a58585c3d9f06da5d8aa` |

## Verification and limits

- Git-backed registry check: 21 canonical targets.
- Final host regression suite: 90 tests passed (parity, Nix targets, recipes, qualification, CLI, private Vivado stages and receipt identity). The generic test container lacked its pinned Nix library; the equivalent host tests used the provisioned environment.
- Physical plan validation succeeded for all four real recipes; actual observations are deferred to the subsequent physical qualification task.
- Routine reclamation used the supported maintenance lease. Native store reclamation failed closed on an unrelated missing historical attempt receipt and was not bypassed. Final host/external free space: approximately 40.7/32.1 GB.
