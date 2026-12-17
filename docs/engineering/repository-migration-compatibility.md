# Repository migration compatibility — task #113

Reviewed against the post-#111 baseline `6d499c33`. Fresh workspace, Raster and Asgard setup completed without inherited PYTHONPATH or PYTHONHOME.

## Confirmed regressions

- Retained `.bit` files under `tools/fpgatool/build` were rejected after relocating the host tool. Bitstream validation now admits that specific legacy root alongside the existing platform root, after resolving symlinks. Other source containment and hardware authorization remain unchanged. Verified against the retained November 30 Raster bitstream without programming the board.
- Asgard clients derived their import directory from the compatibility launcher symlink rather than the canonical host module directory. The shared programmer lookup now selects `platform/fpgatool/fpgatool.py`. Asgard's independent compiler profile and pins are unchanged.
- Raster HTTP used URL-encoded pathnames for filesystem paths. Startup failed in an actual checkout containing spaces. Native file URL conversion now covers the watcher, simulation subprocess, export subprocess and download directory. The real loopback application tests exercise all these paths in a spaced checkout, using isolated fake hardware.

## Findings not reproduced

Direct FPGA development imports succeeded after fresh setup. Generated Raster entries imported successfully in host staging and a temporary prepared-source layout matching the Nix directory hierarchy. The latter also passed with Python site registration disabled and only the patched compiler paths explicitly supplied. No firmware source changes were warranted. This was an import check, not a fresh Nix realization or physical qualification.

Maintained test entry points remain `./test`, `./fpga test --project raster-engine`, `./fpga test --project asgard`, and `platform/fpgatool/test.sh`; the earlier launcher corrections in #111 are present. Historical migration records retain their original commands.

## Verification

- FPGA host CLI: 52 tests passed, including legacy-root acceptance and symlink escape rejection.
- Raster JavaScript: 147 passed.
- Raster software Python: 115 passed, including five real loopback HTTP tests.
- Asgard focused compatibility and board-client software tests: 41 passed, including independent backend provenance verification.

No hardware operations, compiler pin changes, fresh FPGA synthesis or physical qualification were performed.
