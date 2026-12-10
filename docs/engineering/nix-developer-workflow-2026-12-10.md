# Interactive Linux Nix developer workflow — task 79

The assigned task worktree initially had an obsolete base without the root Nix flake. It was fast-forwarded to local main at `cacea1e` without touching the operator's main checkout or its independent Blink source changes. All implementation changes are confined to the host CLI, existing execution/storage adapters, tests and documentation. No FPGA programming, flash, camera access, toolchain installation, quota resizing or second store was involved.

The initial standalone launcher was integrated into `./fpga build .#...` following the operator's preference. `build-prod` exposes the existing source/named-target implementation; its old `build` spellings remain compatible. Native Nix export/import, rather than a separately exposed remote builder, retains the existing container and quota boundary.

## Live acceptance on the designated Intel Mac

The existing rootless Podman machine and persistent `fpgatool-nix` volume were reused. The internal APFS pool and external Podman backing pool were measured independently; each maintained the 20 GB free-space reserve. For these small builds the automatically acquired lease reserved 12 GB. The existing guest hard quota, pinned image and network-disabled container policy were unchanged.

The following identities are under `/nix/store/` (prefix omitted below). The first four runs exercised the initial launcher and the final two exercised the integrated `./fpga build` interface.

| Run | Derivation | Output | Cache | Missing inputs / native export bytes |
| --- | --- | --- | --- | ---: |
| Blink baseline | `hc3019fhb36hdqkdncgg5cj980xdvl4z-fpga-elaborate-auto-pipelined.drv` | `shv6pjqcgsci24gpv2gv7l6m0j4fwq1r-fpga-elaborate-auto-pipelined` | warm | 0 / 0 |
| Blink elaboration check | `qk2ncsm74mkl57b159w1l2nq79mzmyy4-blink-elaboration-check.drv` | `fyi4b5mfdli7xc4qmapq6n7f0bk7wc7x-blink-elaboration-check` | cold | 2 / 8,288 |
| Dirty Blink source | `ymay1yirncfpvd9pbv0nvpzfpq60kigc-fpga-elaborate-auto-pipelined.drv` | `i69f17rd7sxjj6h3vsi89s33d8ibx337-fpga-elaborate-auto-pipelined` | cold | 2 / 54,360 |
| Identical dirty source repeated | same as preceding row | same as preceding row | warm | 0 / 0 |
| Integrated CLI Blink baseline | same as first row | same as first row | warm | 0 / 0 |
| Integrated CLI Blink check | same as second row | same as second row | warm | 0 / 0 |

The dirty fixture was a reversible comment addition in the task worktree's tracked `tools/fpgatool/examples/hardware/blink.py`. Its actual Git source snapshot was `q4v37pww17k9clhai5fw0b9npp3isr9x-source`, versus `xjbnjk51k1fydyh04n80w0f51an3yxlk-source` for the initial baseline. Both dirty runs had identical source, derivation and output identities; the original tracked file was restored. The cold check verified both 12-file RTL bundles, GHDL elaboration and two native counter tests. Final integrated invocations copied only the selected output to macOS and verified its registered NAR size and hash before and after restoring.

Local ordinary attempt directories under `tools/fpgatool/build/nix-developer/`, in the same order as the table: `6224770f06074addb16f451d3ca68964`, `8bed703037dc4f328637547d6347cd6a`, `54970b7d9bee456fbe1c2549a3a280bb`, `4f2a61aa105d46fba78e443845e09116`, `9bad83f788644655aa8c6c2cf7ca720e`, `f35d1253730c4abbb06b0509c6f1f8a6`. Their `developer.json` records locate the corresponding `nix-attempts` execution receipt and closure/build logs. These are ordinary developer diagnostics, not protected physical evidence.

An early admission rejected a full-budget request without sufficient measurement cushion. The launcher now reserves a cushion within the requested peak. An early VM startup monitor incorrectly killed the successfully launched machine's process group; its marker and lease were retained, then recovered only after verifying the exact owner had exited and the VM and Podman processes were stopped. The startup-specific success lifecycle now preserves the running VM while normal commands retain process-group cleanup. Routine reclamation reported an unrelated incomplete pre-existing attempt in the main checkout; that unknown record was held, not deleted or repaired. Subsequent builds passed without requiring reclamation.

## Regression and limitations

The affected CLI, execution, storage reclamation, simulation monitoring, parity, Nix target and raster target test suites (158 tests, including 11 new developer tests) passed. Contention, changed owner, unresolved interruption, insufficient external free space, missing locked inputs, invalid guest missing-object lists and bounded binary transfer were exercised with isolated fixtures. Live build evidence is limited to the Blink elaboration package and its check; other Linux flake package/check names are evaluated generically and require explicit bounds. The developer output copy is capped, and host evaluation uses cooperative monitoring rather than a kernel-enforced host Nix store quota. See `tools/fpgatool/docs/nix-developer.md` for the operational contract.

### Final integrated dirty-source replay

The final `./fpga build` interface was also exercised with a second reversible tracked comment edit. Both runs evaluated `/nix/store/0i5ph9ggwp51dqksyp8rb87cv1mkmsfn-source`, derivation `/nix/store/p8mc4s59a40ly9nxb6fn41lr5lywqkj1-fpga-elaborate-auto-pipelined.drv` and output `/nix/store/mvih1q23kc2n66viyssdnxznnyrf4bzf-fpga-elaborate-auto-pipelined`. The cold run transferred 2 missing objects (54,368 bytes); the warm run transferred none. Both host output copies matched registered NAR hash `sha256-cUydHxb/fHCCAEYOz/ZQI8jdaIySs2ScrcVZbaiWRVc=`. Local developer attempts: `653878c1a7074f88806953b2356b68e3` and `9991c9db2a234eeea3ba63be730440eb`. The original source was restored.
