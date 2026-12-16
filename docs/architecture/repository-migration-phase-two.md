# Phase two: compiler-visible hardware ownership (#107)

Reusable Pypeline IP is now under `hardware/python`, while Basys 3 board bindings and XDC constraints are under `hardware/boards/basys3`. Python package identities remain `hardware` and `fpgatool_board`. Standalone component compiler entries accompany the reusable IP; complete examples retain their existing CLI-compatible directory.

The explicit Blink (9 files), compiler regression (94 files), and raster (174 files) closures have identical membership after translating relocated paths. Blink input bytes are unchanged. The compiler regression and raster closures change only their respective import-root adapter and staging script. Physical XDC bytes are unchanged.

The public package comparison against a3b6412e found 24 unchanged and 173 changed derivation/output identities among 197 attributes. Toolchain packages and the unrelated RTL fixture graphs remain unchanged. All three private Vivado graph fixtures change identity; this is not a vendor build or physical requalification. All 22 check attributes evaluate. Historical qualification and evidence files remain unchanged.

Validation includes registry checks (21 canonical targets), 133 focused host cases (one relocated-directory fixture corrected and rerun), 24 passing native Pypeline cases with verified import origins, isolated immutable raster preparation, and exact source identity probes covering unrelated hardware additions and symlink rejection. This does not claim realization of all changed derivations or renewed hardware qualification. No Asgard changes or physical board operations.
