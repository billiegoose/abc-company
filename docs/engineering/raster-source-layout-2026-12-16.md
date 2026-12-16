# Raster Engine source ownership migration (#109)

Baseline: `70798446` (#108). No board operations were performed.

Browser, shared JavaScript, HTTP, host compiler/orchestration, reusable FPGA modules, production firmware variants and regression tests now have distinct source locations. Production native tests import their variants explicitly; no `fpga.__path__` mutation remains. The compiler staging boundary retains the existing flat module identities and translates explicit checkout imports into their qualified staged names. Generated output remains in the existing ignored build directories.

## Verification

- Workspace dependency setup succeeded.
- Git-backed Nix target registry: all 21 targets validated.
- Independent preparation comparison using only the declared Nix input manifests: 113 generated files on each side, no missing or additional files, identical SHA-256 values except `fpga/staging.py` itself.
- JavaScript: 146 passing, one pre-existing Amber scene assertion failure, reproduced independently from an untouched Git archive of the baseline.
- Registered Python host suite: 104 tests, five failures and five radius subtest errors, with the same failing cases independently reproduced from the untouched baseline. Historical wire-format assertions and scene assets were not rewritten to conceal these failures.
- Real loopback HTTP/Python and isolated broker with mock hardware: four tests passed.
- Production scanout and lease native simulation: nine tests passed without package-path shadowing.
- Runtime font, RAM commit, reload acknowledgment, scene reload and staged RDC2 assets: twelve pinned native tests passed (402.290 seconds). Maximum-length RDC2 replay took 25,862 renderer clocks from exclusive grant to ready. The outer command initially timed out, but the container completed and its final transcript recorded OK.

The full project entrypoint cannot be reported green because the existing host suite fails before dispatching the full native suite. A fresh exact generated-HDL runtime regression and physical qualification are not established by this migration. The prior qualification records remain unchanged.

## Remaining work

Repair stale historical Amber fixtures and radius-test curve setup in a separate change, then repeat the complete project and exact runtime HDL regressions. Preserve historical qualification bytes rather than updating goldens without identifying their provenance.
