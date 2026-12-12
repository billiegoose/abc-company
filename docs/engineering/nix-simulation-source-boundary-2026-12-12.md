# Development HDL simulation source boundary — 2026-12-12

Task #98 closes the source-contamination finding from task #83. Development
elaboration selects regular `.py`, `.bin`, `.txt` and `.json` files from the
entry's parent directory and the shared examples directory. The selector
reuses the build manifest's private-path exclusions and prunes generated
subtrees before traversing them or charging their bytes to the snapshot.
Additional reserved directory names are `cache`, `venv`, `env`,
`.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox` and `.nox`; directories
containing `pyvenv.cfg` are also excluded. `capture.json` and `developer.json`
are reserved output filenames, not development design assets.

Exclusions are relative to each explicitly selected source root. This is
important for raster staging under `build/raster-engine-source/<attempt>`:
the staged Python modules, font binaries, scene binaries, text and
`scene-font-metrics.json` remain inputs, while nested build/cache outputs and
other attempts do not. Untracked design inputs remain supported. This is a
conservative directory-based source boundary, not static dependency analysis;
changes to other admitted files within those roots can still invalidate the
cache. Source symlinks and directory symlinks in the admitted scope are
rejected, while unrelated file types and excluded trees are not admitted.
The 10,000-file and 256 MiB snapshot limits, including the 4 KiB per-file
charge, remain unchanged. Compiler pins, compilation identity, execution
admission, and CLI options are unchanged.

## Reproduction and regression

The three new source-selection tests initially failed against the original
selector: generated capture/receipt files changed the source identity,
nested outputs contaminated staged raster inputs, and a directory symlink
was not rejected. After the fix, all three passed, including the test with a
257 MiB sparse generated binary and the much smaller test snapshot budget.
Changing selected Python, binary, text and JSON assets or the font-reload
compilation environment changes the input identity.

## Actual HDL cache experiment

Starting from local main `42632e889a01d611380a77c57bad41c7415c1964`, with the
source-boundary fix in the working tree, copy the existing small 640×480 VGA
bars example directly under the tool root. This intentionally exercises the
original failing directory layout rather than the examples-only scope:

```sh
cp tools/fpgatool/examples/vga_test_bars.py tools/fpgatool/task98_cache_fixture.py
python3 -B tools/fpgatool/fpgatool.py sim tools/fpgatool/task98_cache_fixture.py \
  --sim-backend hdl --no-open --frames 1 --cycles 10000000
# Repeat without changing or removing the generated capture or receipts.
```

The temporary fixture's original SHA-256 was
`428f3b34c71a0d6c0a76ff1165836a39332c3ce6bfcc593c2749eae766117775`.
The real selected scope contained 329 files, charged 4,796,271 bytes.
The third run changed only `_MAIN_CLK_MHZ` from 100.0 to 50.0; the fourth
restored the original bytes. Each run captured one complete 640×480 frame.
No physical hardware was accessed.

| Run | Elaboration derivation basename prefix | Nix cache | Native cache |
| --- | --- | --- | --- |
| Original | `z8i4yjf26rnwhrsp76rb2nd0xfyg66b1` | cold | compiled |
| Repeat after outputs | `z8i4yjf26rnwhrsp76rb2nd0xfyg66b1` | warm | reused |
| Changed clock | `iqhsb4njmzaz45xmr6s2xmd7q2wnpbwz` | cold | compiled |
| Restored clock | `z8i4yjf26rnwhrsp76rb2nd0xfyg66b1` | warm | reused |

Both warm transcripts explicitly reported `Cache: warm` and `Using cached
hardware simulation.` They transferred zero missing derivation-input bytes
and had empty missing-path lists. The initial and changed runs each transferred
3,537,192 bytes. The two elaboration identities were:

- Original: `/nix/store/543ymcc8cv0bqn4ysgsqy1lpmpyq5wwh-fpga-simulation-elaborate`,
  NAR `sha256-WiwSi5m/kPFUKN6W1p2Np1kPjTczD84uEMz+0D6rZ5g=`, 11,615,328 bytes;
  RTL SHA-256 `006859a1ca61ab66caf03fc70777a0286c62f25481e2ffbe870fef944d8bfaa1`.
- Changed: `/nix/store/g8ygpcfq7mpcvs8gmmr1iv6hvc53yrvn-fpga-simulation-elaborate`,
  NAR `sha256-xvdkw8/llXUM+kpsehE5fgnGQwH02cXENCSNZs/FWKw=`, 11,614,064 bytes;
  RTL SHA-256 `13b3c58d1054fa6b330812e1e43efc1fcc8f3a5448da41377b482a4a500ba4e0`.

Native compiler: Verilator 3.911 devel (`verilator_3_910-5-g9d055f8c`),
Apple clang 21.0.0 (`clang-2100.1.1.101`). Original executable cache key
`a5a24ec62c2b89939794007f`, SHA-256
`cf0d89a4a307bdeae986d2ddcb0ec68fb5080704df0763b2017c68d5781779ed`;
changed key `cca89001f0bd965d96fa6bfa`, SHA-256
`5b5de52799578c4bc91602ec6795d6f67e59659ed3a67efa9b70ca1052105946`.
The original executable hash remained identical after the changed and restored
runs. PipelineC input remained `b5a81c92f22a` throughout.

The ordinary task-local developer and execution receipts identify each run:

| Run | `build/nix-developer/` attempt | `build/nix-attempts/` attempt |
| --- | --- | --- |
| Original | `b816c2eec8f342ada20ff5d25c1c1833` | `2c54444e8a6149179e283542c70a969a` |
| Repeat | `3c7d9d4d21c149c3821f6acd7b220125` | `535a97e466fb4694851acbfb19f4f74a` |
| Changed | `331fdf52035943869c5df17f2a7c320c` | `497f3b946d004016bf63303a7f9a82c1` |
| Restored | `46579295f13b4406bcf59a5756c532f5` | `b46457ac353b4ef89b10fc8b25ce9407` |

Transcripts, original fixture copy and capture JSON copies are in the task
worktree's `tools/fpgatool/build/task98-evidence/`. These are ordinary local
cache diagnostics, not permanently rooted Nix artifacts or physical
qualification evidence. Remove the temporary root-level fixture after the
experiment; do not add it to the maintained hardware registry.

## Focused validation and storage

96 host tests passed using the existing task #83 Python environment with
Pillow, running `unittest` with `PYTHONPATH=.:tests` from `tools/fpgatool`:
`test_simulation_sources`, `test_compiled_sim`, `test_simulation_capture`,
`test_python_source_closure`, `test_nix_developer`, `test_nix_execution`,
`test_cli`, `test_source_build`, and `test_build_manifest`. The first host
attempt lacked Pillow and could not run six capture tests; all passed on the
second attempt. No new environment or compiler installation was required.
The expensive full raster suite and physical qualification were deliberately
not rerun; staged raster input compatibility was covered by focused tests.

Routine lease-bound reclamation returned no eligible outputs. Before the
experiment host/external free space was approximately 32.47/30.21 GB;
following the four simulations it was approximately 32.35/30.21 GB. All four
simulations used the maintained automatic admission guard and existing
bounded Nix execution adapter.
