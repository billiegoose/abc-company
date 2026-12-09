# Raster runtime Nix migration (#61)

The evaluated `raster-engine/runtime` target supplies the production OpenXC7 recipe. The Nix package graph exposes `raster-engine--runtime--prepare`, `--elaborate`, `--map`, `--route`, `--accept`, and `--bitstream`; `raster-engine--runtime` aliases the last stage. The existing legacy engine remains the default. The opt-in named CLI uses the evaluated graph, existing admission adapter, immutable stage exports and acceptance replay. No editor startup, Bun dependency installation, font development environment or board programming is introduced by preparation.

Preparation uses the same staging and canonical firmware overlay functions as the legacy path. It retains the relative import layout, RFV2 binary and scene font metrics, without embedding a scene or font in the runtime firmware. Its receipt inventories authored inputs and generated outputs with SHA-256, and elaboration binds the prepared store path and full source inventory. Mapping, routing, acceptance and packing use the common OpenXC7 stage constructors. The corrected timing database remains a route dependency; fixed elaboration does not perform timing characterization. Seed 4, all three ordered BRAM transforms, parity buffering and the four clock roles come from the evaluated recipe rather than a duplicate raster build definition. The existing generic acceptance replays memory pin checks, padding, normalization, BRAM input LUT retention, sequential coverage, setup/hold and device resource checks before packing.

## Historical comparison references (not newly realized results)

| Metric | Dec 1 qualified runtime | Dec 5 unified OpenXC7 | Nix migration |
|---|---:|---:|---|
| Pixel Fmax, MHz (148.5 required) | 183.722214 | 183.722214 | Not measured |
| Renderer Fmax, MHz (74.25 required) | 84.580902 | 84.580902 | Not measured |
| USER DRCK Fmax, MHz (12 required) | Pass | 318.979279 | Not measured |
| USER UPDATE Fmax, MHz (12 required) | Pass | 1043.841309 | Not measured |
| Modeled hold violations | 0 | 0 | Not measured |
| LUTs | 9127 | 9243 | Not measured |
| FFs | 8931 | 8931 | Not measured |
| RAMB36 / RAMB18 | 21 / 2 | 21 / 2 | Not measured |
| DSP | 0 | 0 | Not measured |
| BRAM padding candidates / retained identity LUTs | See historical audit | 11 / 112 | Not measured |

The unified count includes 116 conservatively charged distributed-memory LUTs. The historical physical and behavioral records remain scoped to their original artifacts. Read-only verification in this task confirmed the full-file hashes of all three retained runtime images:

- `raster_engine_20261130_234213_8a5aff77`: `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`.
- `runtime_font_hot_seed4_1796077707`: `fe7ffd97a150e25850027291e5ac90970ae3ea44c2d4757274da50c413225a4f`.
- `raster_engine_runtime_20261205_195954_2b8f0fdd73cc408d9a09bcf44767a487`: `b55c84ccb08a568759c206083a1eeafda16cd1066f70795be084a578cfa2433a`.

All three have identical bytes strictly following the first configuration synchronization word, SHA-256 `466ca82bc6f8c5d189881c67986080dddae877b2099add99c6efb9753e995796`. This hash excludes the synchronization word itself. No claim of a new configuration-equivalent bitstream is made.

The Dec 3 benchmark measured 1639.86 seconds end to end, including timing database preparation (123.28 s), elaboration (98.38 s), mapping (707.06 s), routing (541.28 s), routed acceptance (5.99 s), and packing (133.90 s). The Dec 5 reference took about 2208 seconds and retained about 2.58 GB logical artifacts. The Dec 3 observed OpenXC7 peak was 5,975,220,224 bytes of charged container memory and 3,094,745,088 bytes of allocated workspace artifacts. New cold/warm build costs are not available. References: `docs/engineering/raster-runtime-assets-closeout-2026-12-01.md`, `docs/engineering/raster-backend-benchmark-2026-12-03.md`, `docs/engineering/raster-unified-openxc7-2026-12-05.md`.

## Validation performed and remaining admission

- Host reproduction using the actual filtered source inventory: 182 inputs, 192 output files, deterministic preparation in two independent directories, canonical overlay and font metrics byte equality, RFV2 decoder accepts the 4256-byte asset.
- Read-only Linux derivation evaluation of Blink, raster runtime, raster preparation check and architecture assertions passed. No realized raster derivation is implied by evaluation.
- 73 focused host regression tests passed (6 Nix targets, 29 Nix execution, 10 raster target, 9 transform, 14 recipe, 5 immutable implementation bundle).
- No new native runtime qualification or exact-HDL scene replacement run; these are still required. No new bitstream, physical qualification or baseline promotion.

The existing guest project 53001 has 26,904,088,576 bytes hard quota with 26,109,198,336 bytes used at inspection, leaving 794,890,240 bytes. Available guest memory was 6,914,340 KiB; host available space was 40,400,678,912 bytes. Cold realization was not admitted. The opt-in raster profile proposes 7 GiB capped memory, 3600 seconds for the named build, at least 8 GiB remaining enforced guest quota, and a 4 GiB conservative evidence export ceiling. These are initial bounds based on the previous measured build, not empirically qualified capacity for a new Nix raster build. Build scratch is requested inside the existing quota-bound Nix volume. The default smaller profile and existing host peak/retained admission, writer cleanup and reserve remain in force. No quota increase, eviction, additional store, VM change or board operation was performed.

Once capacity is explicitly reconciled, import the exact Linux derivations under a separate admitted operation, realize the preparation check and canonical graph via the shared execution adapter, run the canonical named CLI and its existing `raster-runtime-font-native`, `raster-runtime-scene-native`, and `raster-runtime-exact-hdl` qualification checks, and independently replay all receipts. Compare actual RTL, netlist, routed, FASM, frames and configuration digests, resources, four clock results, transform audits and cold/warm costs against the references above. Retain new evidence without modifying the historical checkpoints. Only after that work passes is this migration fully qualified. Physical observations require a separate authorized board session.
