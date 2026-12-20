# Pre-placement structural analysis

Originally evaluated on 2026-12-05 in commit `6ff8b425`; integrated into the Nix-only workspace on 2026-12-17.

For substantial FPGA implementation work, running and reviewing this analysis
is a required milestone gate under the [incremental qualification
contract](incremental-hardware-qualification.md). The rankings themselves
remain advisory: an analyzer pass is not a timing or resource acceptance.

## Usage

`./fpga analyze PATH/TO/MAPPED.json --text --limit 10`

Omit `--text` for JSON, or add `--all-endpoints` for complete endpoint metrics. The analyzer consumes an existing flat Xilinx 7-series mapped Yosys JSON netlist (or an ANANA conventional linked netlist); it does not launch synthesis or place and route. Use the actual route-input netlist when mapping transforms apply.

For a fresh synthesis-only run, use the existing Nix developer graph, then analyze the exported artifact:

```sh
./fpga build .#packages.x86_64-linux.examples--blink--map
./fpga analyze /path/to/printed/host/artifact/netlist.json --text
```

For a retained named OpenXC7 release use its `nix/map/netlist.json`. For a component with a different top module, specify `--module NAME`. Paths are relative to the caller, not to the tool directory. The analyzer is host-only and requires neither a virtual environment nor a lab lease. It does not create a second build workflow or alter Nix acceptance. Vivado checkpoints and routed JSON are not supported.

Re-evaluate available artifacts with `python3 platform/fpgatool/netlist_corpus.py /path/to/primary/checkout`. The evaluator discovers historical validation pairs, legacy build pairs and current named Nix `map/netlist.json` + `route/reports/timing.json` pairs. It reads them without modifying them and deduplicates exact netlist/report digest pairs. Retention means the available corpus can differ from the original experiment. The following results and paths describe the original December 5 corpus, not a new validation.

## Method

Rank unique endpoint nets separately within each destination clock domain by primitive depth, distinct combinational cone size, maximum upstream fanout, and a heuristic combining depth with logarithmic fanout along upstream paths. Report tied rank intervals; evaluate the worst end of each interval. Clock nets are excluded from fanout scoring. Register and synchronous BRAM boundaries cut propagation; distributed RAM and SRL asynchronous address dependencies are modeled separately. Unsupported primitives and combinational cycles are rejected rather than silently cut.

The timing report is loaded only after structural rankings are computed. Correlation uses surviving cell/port identities or exact net aliases. Unmatched endpoints count as misses. This is a retrospective localization experiment, not a timing classifier or an independent prospective validation.

## Results

- Analyzed attempts: 22; distinct netlist hashes: 20.
- Median analysis runtime: 3.170 seconds (existing netlists; excludes synthesis and corpus hashing).
- Reported same-clock setup failures: 11; matched: 10; unmatched: 1.
- Failing endpoints in the top 5% under at least one metric: 10/11. The union of four rankings can exceed 5% of the candidate signals.

| Metric | Top 1% | Top 5% | Top 10% | Median worst-tie percentile among matched failures |
|---|---:|---:|---:|---:|
| depth | 3 | 8 | 9 | 2.19% |
| cone_cells | 3 | 8 | 8 | 2.44% |
| max_fanout | 1 | 2 | 4 | 13.91% |
| path_pressure | 5 | 8 | 8 | 1.98% |

## Individual failures

| Netlist | Achieved/required MHz | Matching method | Depth percentile | Cone percentile | Fanout percentile | Pressure percentile |
|---|---:|---|---:|---:|---:|---:|
| out/validation/font36-live/initial-route/top.json | 88.72/148.50 | direct-port-only | 0.31% | 0.36% | 21.04% | 13.23% |
| out/validation/raster-demand-2026-11-12/route-4/top.json | 89.08/148.50 | missing-net-alias | — | — | — | — |
| out/validation/raster-single-line-2026-11-12/route-5/top.json | 116.54/148.50 | direct-port-only | 8.29% | 2.23% | 22.27% | 14.85% |
| out/validation/raster-timing-2026-11-19/route-11/top/top.json | 127.91/148.50 | direct-port-only | 11.97% | 13.39% | 6.26% | 3.63% |
| out/validation/raster-timing-2026-11-19/split-5/top/top.json | 124.35/148.50 | direct-port-and-net | 2.06% | 2.65% | 8.82% | 0.29% |
| out/validation/raster-unicode-page-scan-2026-11-13/route-6/top.json | 109.45/148.50 | direct-port-only | 0.64% | 0.08% | 14.37% | 0.13% |
| out/validation/shared-ram-clock-2026-11-13/route-7/top/top.json | 94.42/148.50 | direct-port-and-net | 0.27% | 1.18% | 28.50% | 3.91% |
| out/validation/shared-ram-clock-2026-11-13/route-8/top/top.json | 108.11/148.50 | direct-port-and-net | 2.32% | 15.57% | 0.10% | 0.13% |
| out/validation/shared-ram-clock-2026-11-13/route-9b/top/top.json | 109.12/148.50 | direct-port-and-net | 1.92% | 0.34% | 2.74% | 3.90% |
| tools/fpgatool/build/basys3/raster_engine_20261130_201353_5183e77e/pipelinec/top/fixed-route-input.json | 71.23/74.25 | direct-port-only | 4.19% | 4.74% | 28.01% | 0.06% |
| tools/fpgatool/build/basys3/raster_engine_20261130_215855_b2fec39f/pipelinec/top/fixed-route-input.json | 144.24/148.50 | direct-port-and-net | 3.28% | 4.26% | 13.44% | 0.33% |

## Limitations and next steps

These scores do not represent nanoseconds or guarantee setup, hold, CDC safety, physical congestion, or timing closure. Passing designs also contain highly ranked paths. Different seeds may share one netlist; the corpus is not a set of independent designs. The heuristic combines structural properties rather than modeling device delays or path sensitization. Some packed pins cannot be matched unambiguously. No historical artifacts were rebuilt, copied, deleted, or promoted. The production build and acceptance paths are unchanged.

Next: evaluate on unseen builds, investigate whether actionable warnings reduce iteration time, using the existing Nix map-stage workflow. A one-command named-target analysis shortcut remains a possible future convenience. Keep the analyzer advisory.

## Corpus identities

Paths are relative to the primary checkout. SHA-256 values identify the actual inputs rather than asserting that historical paths will remain available.

- `out/validation/font36-live/initial-route/top.json`
  - Netlist SHA-256: `537afb16c2cc933e5bba95567726e1f0e35533e141497c2370aabe76a14f17b4`
  - Report: `out/validation/font36-live/initial-route/top-timing.json`
  - Report SHA-256: `fbe422008d8bf4552c3bf98d84eaf5829fc0010194670ab8c00476ae7a757aa4`
- `out/validation/raster-demand-2026-11-12/route-4/top.json`
  - Netlist SHA-256: `a08d68f5cae35910574d4455d5957c62117e0ac17cc90466bd06ddadf5c101f4`
  - Report: `out/validation/raster-demand-2026-11-12/route-4/top-timing.json`
  - Report SHA-256: `9fb1c247da43e5365926b50e1a1408b7d5bf715bf0afa9c81e7e7609afdc0fb4`
- `out/validation/raster-font36/first-route/top.json`
  - Netlist SHA-256: `ade496c84391e2247eccb9e62955b5329854fe21ac07dde04173c9d57f1af2a9`
  - Report: `out/validation/raster-font36/first-route/top-timing.json`
  - Report SHA-256: `d947dde6044f0f78421cb99c188dfded22bd46fb852ce18e6157c9708ba0c437`
- `out/validation/raster-font36/registered-placement/top.json`
  - Netlist SHA-256: `93b0570c7097d12190a6a497c8de0bf25c50712e46ebd652b3fea29ff5c58ad0`
  - Report: `out/validation/raster-font36/registered-placement/top-timing.json`
  - Report SHA-256: `7cca33afdbbc9dc1c21069e64bd3c443a52b1c5ee1c66307f9750411fb56f974`
- `out/validation/raster-single-line-2026-11-12/route-5/top.json`
  - Netlist SHA-256: `269a0cd69c9339368879ca5faa4e7c1c08d6999d51c978ef8d5560b5f158a909`
  - Report: `out/validation/raster-single-line-2026-11-12/route-5/top-timing.json`
  - Report SHA-256: `f655f2e6f0bfc618f48383da8e53f5850053b233bda3122143fa4b3f9009104e`
- `out/validation/raster-timing-2026-11-19/route-11/top/top.json`
  - Netlist SHA-256: `b7d8084d8fc205608820963ff06c5ffd2f17374b06d038df9da9aa7630180421`
  - Report: `out/validation/raster-timing-2026-11-19/route-11/top/top-timing.json`
  - Report SHA-256: `e099163e4ffb0e0f9cc8b7a72273d82b078290de2d70f18fc6c0c7b5a08bc31a`
- `out/validation/raster-timing-2026-11-19/split-5/top/top.json`
  - Netlist SHA-256: `ec8f32040410a7a793692601ea1135f5186d796ca56d784838747276979edb2a`
  - Report: `out/validation/raster-timing-2026-11-19/split-5/top/top-timing.json`
  - Report SHA-256: `e5c37c6b0743debac70d022fd42bc4c4cb477f3d14a147b4d7fcb60b7c479c54`
- `out/validation/raster-timing-2026-11-19/split-6/top/top.json`
  - Netlist SHA-256: `ee70868950d34b0c4849e3ff9756197c54d58e6e068a29b62f821dcf9c09de5f`
  - Report: `out/validation/raster-timing-2026-11-19/split-6/top/top-timing.json`
  - Report SHA-256: `1132a3d9911bbd2db57e4bbaa257ea793324085b4de7afbe75a6e5327bc32ef5`
- `out/validation/raster-unicode-page-scan-2026-11-13/route-6/top.json`
  - Netlist SHA-256: `e5d3c6b9e67bf86b0727c585cd41f20c54f9f2d1728ea36e7f2fed671e65dcdc`
  - Report: `out/validation/raster-unicode-page-scan-2026-11-13/route-6/top-timing.json`
  - Report SHA-256: `83bb1b50ba9ca7fe3c760f871df6c54d5a320bb756adab9648374410b233e302`
- `out/validation/shared-ram-clock-2026-11-13/route-7/top/top.json`
  - Netlist SHA-256: `225e003436f3fe475ac677cd05a87bc40169f01df67ab78f9f20ffbfd1a76230`
  - Report: `out/validation/shared-ram-clock-2026-11-13/route-7/top/top-timing.json`
  - Report SHA-256: `c07fc9930c5bc850edac6307ae90174e63c84ba5921f5cdf2494b1c082499365`
- `out/validation/shared-ram-clock-2026-11-13/route-8/top/top.json`
  - Netlist SHA-256: `4d9447f26b9f3978eabecd15eeb936ee56292294455b6722eab697ca393b2b98`
  - Report: `out/validation/shared-ram-clock-2026-11-13/route-8/top/top-timing.json`
  - Report SHA-256: `71dfa3252a2733d80a073eb99aac07dbe9a1c62063066e49b95ce7a3f4d8891f`
- `out/validation/shared-ram-clock-2026-11-13/route-9b/top/top.json`
  - Netlist SHA-256: `e2a112f2587347a0e7a1ff15338986b59a924d0eaedbdf4cc3f18adfff3c3f92`
  - Report: `out/validation/shared-ram-clock-2026-11-13/route-9b/top/top-timing.json`
  - Report SHA-256: `8ef21dc1cebf712a6f9d3c55fd9d7b163b0346accfa9903df7c41d92e0f6363a`
- `out/validation/shared-ram-clock-2026-11-13/single-switch-probe/top.json`
  - Netlist SHA-256: `dfa79e85fa8ff659894efc867be9754743180d07868bdeecb65ad38abfa8263c`
  - Report: `out/validation/shared-ram-clock-2026-11-13/single-switch-probe/top-timing.json`
  - Report SHA-256: `80e4af91e131a2dfb496bd9e527372603a88254e75609502e4bd620b4a0f2022`
- `tools/fpgatool/build/basys3/fpgatool_uart_font_aa_20261202_185128_4104cd0241124ab3ad74e4712df2ab46/pipelinec/top/top.json`
  - Netlist SHA-256: `2824c6a4ef67f8a47b1be9e07325813f9493fc9390a012115c9781f7f83af904`
  - Report: `tools/fpgatool/build/basys3/fpgatool_uart_font_aa_20261202_185128_4104cd0241124ab3ad74e4712df2ab46/pipelinec/top/timing.json`
  - Report SHA-256: `d9c5df2c4f277617a0f20038db1ada66dfb66eb306fda112626e6d83b828d4e0`
- `tools/fpgatool/build/basys3/fpgatool_uart_font_binary_20261202_184228_0a9ee64866fe47919e7789ee20e1cbc6/pipelinec/top/top.json`
  - Netlist SHA-256: `3e4df9addac5c6d31a71ab05c24e8040e4c1cd8b8d9a76e4e738467af08fc9f1`
  - Report: `tools/fpgatool/build/basys3/fpgatool_uart_font_binary_20261202_184228_0a9ee64866fe47919e7789ee20e1cbc6/pipelinec/top/timing.json`
  - Report SHA-256: `2d16520cdb414871f3919fffca81ecdf08bf3b9069e0be4f7da7e6a1ecec1aec`
- `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_20261202_200625_f91ec5a66e534f988d3ffb7712ffbe7c/pipelinec/top/top.json`
  - Netlist SHA-256: `276308b7b975cacbaa0ac11bf8873f17b095c8c587a9dfdd6a2f9195cd5a067d`
  - Report: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_20261202_200625_f91ec5a66e534f988d3ffb7712ffbe7c/pipelinec/top/timing.json`
  - Report SHA-256: `b01d63d63493ac9232e33b57577dc6e8a60dec1a6731ddcc7cce558e5600b514`
- `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_packed_20261202_202957_0814181f2e3c4cc091df60ae103d0817/pipelinec/top/top.json`
  - Netlist SHA-256: `15fd66450eff6bce35539981b0f9e2a37b492b0620d945bbb76fbdf01ee9e7d7`
  - Report: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_packed_20261202_202957_0814181f2e3c4cc091df60ae103d0817/pipelinec/top/timing.json`
  - Report SHA-256: `d7ee55a77ed7405a2f7ce0a56fc46d403240902ea9c71fda7bf8243658972999`
- `tools/fpgatool/build/basys3/raster_engine_20261130_201353_5183e77e/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `fb8b27ecd7b5bb5a66be486479c974b65f81b53b68e75a45a8fd3f925400056b`
  - Report: `tools/fpgatool/build/basys3/raster_engine_20261130_201353_5183e77e/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `0e2299c9f3b3aeeed258883ffeb3c0e016a14d9ba6f4b65d8f13fa9ffd334ea8`
- `tools/fpgatool/build/basys3/raster_engine_20261130_215855_b2fec39f/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`
  - Report: `tools/fpgatool/build/basys3/raster_engine_20261130_215855_b2fec39f/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `2dc5044fe5ca107e002dcbb414f0bae5cdf7a4a8019e5c9a9f86a9a9ccedce55`
- `tools/fpgatool/build/basys3/raster_engine_20261130_234213_8a5aff77/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`
  - Report: `tools/fpgatool/build/basys3/raster_engine_20261130_234213_8a5aff77/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `2de3270ce0b9091d330f2b6c296b1567e9a275d2ba3ba53dca44b7bf8992eb3d`
- `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `8a0863af7c92aae97f3b05379ce83aceff45f77ce99304cd49ad2e9065a5175f`
  - Report: `tools/fpgatool/build/basys3/rounded_rdc2_staged_vbi_v1/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `f0daa592304bee922f09295e78774fbedd6880cd71cc24704ce14401a61ad045`
- `tools/fpgatool/build/basys3/runtime_font_cold_seed1_1796071141/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `fb8b27ecd7b5bb5a66be486479c974b65f81b53b68e75a45a8fd3f925400056b`
  - Report: `tools/fpgatool/build/basys3/runtime_font_cold_seed1_1796071141/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `05bb94b1ac7553fcef61bec71472d5c12b1dde14612d96e849b265d925d85b2f`
- `tools/fpgatool/build/basys3/runtime_font_hot_seed4_1796077707/pipelinec/top/fixed-route-input.json`
  - Netlist SHA-256: `e0213f3c36422e3677907bbc0decbe47f2d17dd9c737630522c6513fa79f1e8d`
  - Report: `tools/fpgatool/build/basys3/runtime_font_hot_seed4_1796077707/pipelinec/top/fixed-60-timing.json`
  - Report SHA-256: `2de3270ce0b9091d330f2b6c296b1567e9a275d2ba3ba53dca44b7bf8992eb3d`
