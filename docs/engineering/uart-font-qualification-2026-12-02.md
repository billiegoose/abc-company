# UART font renderer qualification — 2026-12-02

Task #13 exercised all four original renderer implementations on Basys 3 serial `210183735787` (device `0x0362d093`). All four software qualification attempts passed, and the operator confirmed the visible text output of each exact programmed bitstream. No firmware functionality was added to obtain a UART acknowledgement.

| Target | Seed | Pixel clock (MHz) | Native tests | Modeled hold violations | Human visual result |
| --- | ---: | ---: | ---: | ---: | --- |
| Legacy binary | 1 | 158.680 | 29 | 0 | Passed |
| Legacy antialiased | 1 | 149.030 | 28 | 0 | Passed |
| Standard RFV2 | 1 | 151.837 | 51 | 0 | Passed |
| Packed RFV2 | 2 | 153.870 | 54 | 0 | Passed (supplemental operator response) |

The RFV2 variants also passed both 12 MHz JTAG constraints and the corrected timing/model and font RAM mapping checks. These are modeled timing results, not vendor signoff. Historical standard RFV2 seed 2 missed the pixel constraint; seed 1 recovered closure without RTL changes.

## Exact evidence

All paths below are relative to the primary checkout. The retention registry protects the copied implementation, qualification, physical session and supervision bundles. The transfer was hash-verified with 21,679,820,800 host free bytes remaining. The original worktree is not required to retain the evidence.

### fpgatool/uart-font-aa

- Build: `tools/fpgatool/build/basys3/fpgatool_uart_font_aa_20261202_185128_4104cd0241124ab3ad74e4712df2ab46/build-manifest.json`.
- Source: `2f78d8007e3268d514faa36f2d0f16fda74b22cf`.
- Qualification: `tools/fpgatool/build/qualification/basys3/fpgatool_uart_font_aa_20261202_192709_4d87c6fe11944cb78f5605145dc7182f/qualification.json`; SHA-256 `267a441fdc09b06ece484c1f8a85d33ccdaff2f5a2d6772dbb9e44b2215686f2`.
- Bitstream: `tools/fpgatool/build/basys3/fpgatool_uart_font_aa_20261202_185128_4104cd0241124ab3ad74e4712df2ab46/vga_uart_1920_1080_aa_demo.bit`; SHA-256 `21a8c786b3581f6b9b7cad2110f5753ce96dda89c64f60101f5fa69ed9bc2a53`.
- Physical record: `tools/fpgatool/build/physical-qualification/basys3/batch_20261202_212858_88e970c5f4bc4f9ea0042c99688953fe/physical.json`; SHA-256 `d058742d05e8c1244d2ff10dc37c2c8638725bf0f5b4d959d721482cc70fd68a`.

### fpgatool/uart-font-binary

- Build: `tools/fpgatool/build/basys3/fpgatool_uart_font_binary_20261202_184228_0a9ee64866fe47919e7789ee20e1cbc6/build-manifest.json`.
- Source: `2f78d8007e3268d514faa36f2d0f16fda74b22cf`.
- Qualification: `tools/fpgatool/build/qualification/basys3/fpgatool_uart_font_binary_20261202_184228_6618a1b3f42b4c67bac600c4e27f7e5c/qualification.json`; SHA-256 `f9108bcd2b3dc0940d47d71545d0b8ce89276c013632d50fc4a4c809bb376402`.
- Bitstream: `tools/fpgatool/build/basys3/fpgatool_uart_font_binary_20261202_184228_0a9ee64866fe47919e7789ee20e1cbc6/vga_uart_1920_1080_demo.bit`; SHA-256 `c7024bc7b55ba5b0cfc2f01aa149b038cc536a11b8bc95707f15e7e3ac9c0cfa`.
- Physical record: `tools/fpgatool/build/physical-qualification/basys3/batch_20261202_212139_a0447ab5718847328a8db494537ce1f8/physical.json`; SHA-256 `811d8da3f20f36734d5fcc994eac2f800ff037be3e960b169db70a8f019c88cb`.

### fpgatool/uart-font-rfv2

- Build: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_20261202_200625_f91ec5a66e534f988d3ffb7712ffbe7c/build-manifest.json`.
- Source: `a2ee5480cdfb30c2bf5e8a79e37672939cb1e60a`.
- Qualification: `tools/fpgatool/build/qualification/basys3/fpgatool_uart_font_rfv2_20261202_200625_c8b5a5328b934ab5a3c00b5d3fc3cddc/qualification.json`; SHA-256 `7430f31c91b4751fa616445aae5204cba5e2b555d043e56a41c33ddbe1dab3c3`.
- Bitstream: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_20261202_200625_f91ec5a66e534f988d3ffb7712ffbe7c/vga_uart_1920_1080_font_v2_demo.bit`; SHA-256 `2ea7aeca12e4c632a6f888b40601302e070e2ab3bb76370b6bde80ab8454d43e`.
- Physical record: `tools/fpgatool/build/physical-qualification/basys3/batch_20261202_213739_8ee8560b1e8e4cd3bd725f744bf578ae/physical.json`; SHA-256 `c2715d9a706c8a8996b16db8b8120b10a98956e9dfae30edb18428100955d5ea`.

### fpgatool/uart-font-rfv2-packed

- Build: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_packed_20261202_202957_0814181f2e3c4cc091df60ae103d0817/build-manifest.json`.
- Source: `a2ee5480cdfb30c2bf5e8a79e37672939cb1e60a`.
- Qualification: `tools/fpgatool/build/qualification/basys3/fpgatool_uart_font_rfv2_packed_20261202_202956_490d042563384d9fb4302f5d36fc9d69/qualification.json`; SHA-256 `fa2dc89ee5a32e34d3d5d8a8e1cebac4188286e024473172aea97e8fea08b714`.
- Bitstream: `tools/fpgatool/build/basys3/fpgatool_uart_font_rfv2_packed_20261202_202957_0814181f2e3c4cc091df60ae103d0817/vga_uart_1920_1080_font_v2_packed.bit`; SHA-256 `63fe9cdc9047ee4d3dc021c0bae9b2533f5dc88d7e52c185b6463b741304d489`.
- Physical record: `tools/fpgatool/build/physical-qualification/basys3/batch_20261202_214752_f940c0d492c849ee8772ce741bf9f5da/physical.json`; SHA-256 `76ca81cb5bdc7a67a26a52f7e6382bb8e22c5ee27a4f79e15cc70fd7b04a4124`.

## Observations and limitations

The 45-byte UTF-8 specimen (SHA-256 `6043f0bc5d5a65502b93a182e499c615d90023cbe17418e4e7299b90fece501f`) tested ASCII text, backspace editing, lowercase letters and Unicode symbols. Host transmission was verified; the renderer has no machine-readable receive acknowledgement. Correct visible text is human evidence of reception. Legacy binary and antialiased output were confirmed, including the differing edge appearance. Both RFV2 variants verified exact 4,256-byte font readback before transmission. The current runtime fixture includes lowercase abc and both triangles, but not U+25A1. The operator’s observations of both RFV2 variants match that asset; the old recipe expectation incorrectly described the embedded reference glyph coverage.

The [operator supplement](uart-font-operator-supplement-2026-12-02.json) records the exact later standard RFV2 observation and the packed RFV2 visual confirmation. Packed RFV2 succeeded physically, but its original interactive recorder exited before accepting the operator response, so the generated baseline preserves the original pending machine-record status. No original record was rewritten or timestamp backdated. The packed operator response confirms text appearance; no additional independent board-diagnostic observation is asserted. The binary session lacked a separate initial-display checkpoint; the later variants recorded those checkpoints. Board leases were released between individual sessions.

## Flash and restoration

The first standard RFV2 attempt stopped before UART transmission because the selected font was ChiKareGo2. The operator explicitly authorized restoring the existing Anana Regular font selection. The verified journal changed only the authorized registration and supersession bytes; both font blobs remained intact, no erase was performed, and no scene change was requested. The live reload command was not acknowledged; the subsequent volatile configuration and exact font readback established the restored selection. See the retained `tools/fpgatool/build/task13-supervision/anana-restoration.json` and related before/after index evidence.

The agreed production raster-engine bitstream was restored by volatile configuration (SHA-256 `e1169b1b8af2c5043f336c51baf77381eaaf78f7ed97074381bebe7db0fff687`). The programmer confirmed configuration and device identity, and the board lease was released. No independent post-restoration READY or VGA attestation was collected. The restoration record and logs are retained under `tools/fpgatool/build/task13-supervision/raster-restoration/`.

The operator intends to revisit permanent bitstream retention in a separate issue; this task follows the current retention policy and deletes nothing.

## Final recipe requalification (review follow-up)

The original RFV2 baselines identify the clean recipe revisions actually built and exercised. The subsequent correction to the fixture-specific visual expectations changed both recipe hashes; the tightened mapping acceptance also changes the shared implementation source identity. These historical records demonstrate successful physical operation but must not be represented as promotions of the final corrected recipes. Exact recipe, source and test-requirement verification remains unchanged. Packed RFV2 still lacks an in-session attestation and separate board diagnostic confirmation.

Review follow-up verified the exact retained standard mapping (29 data + 3 parity write lanes) and packed mapping (32 data + 4 parity write lanes). Both expose 36 connected read lanes per port. The stricter gate accepts their correct widths and rejects the opposite width. Four new host-only mapping regression tests passed.

Fresh clean-source builds, software qualification, authorized physical sessions with the corrected expectations and complete diagnostics, and normal promotion are required to close the final RFV2 recipe qualification finding. At review time the host had 20,094,000 KiB available (20,576,256,000 bytes), only 576,256,000 bytes above the required reserve. A new RFV2 build campaign cannot be safely admitted on that margin. No fresh build, board operation, evidence rewrite, or verification bypass was attempted. Capacity must be reconciled before proceeding.

### Configuration reproduction: 2026-12-03 UTC (before final physical sessions)

After Task 41 reclaimed host capacity, both corrected RFV2 recipes were built and qualified from clean commit `fdce8f6858f944c168ed7f5b6756ac50e2972d3f`. The normal software qualification and promotion verifiers accepted both records. Standard passed 51 native tests, packed passed 54; both passed all constrained clocks, exact BRAM write-lane acceptance and zero modeled hold violations. The configuration payloads (2,192,012 bytes each) match their respective original physically exercised bitstreams byte for byte.

See the [compact reproduction record](uart-font-rfv2-reproduction-2026-12-03.json) for exact payload, source, recipe, baseline, bitstream and original physical-record identities. The two new software baselines intentionally retain `physical: pending`: the original hardware observations are linked through configuration identity, not represented as new physical sessions or a whole-file-hash-based physical promotion. Packed visual confirmation remains the separately recorded operator response; independent board diagnostic confirmation was not collected. No FPGA access or flash mutation occurred during reproduction. The earlier storage blocker is resolved. Under the updated main-branch artifact retention policy, the RFV2 reproduction evidence permits subsequent authorized retirement of generated outputs; no files have been deleted.

### Final physical qualification and promotion: 2026-12-03 UTC

The operator explicitly authorized both exact final RFV2 bitstreams for separate bounded sessions, including read-only font verification, the 45-byte UART stimulus and conditional quad-enable register operation. Both sessions completed with exit code zero, exact Anana RFV2 asset readback, complete UART transmission and live operator attestations confirming stable VGA, all three text lines, binary glyph appearance, seven-segment `2D0A`, decimal point off, LD14 on and LD15 off. No asset writes or erases were authorized or performed.

| Final recipe | Physical record SHA-256 | Result |
| --- | --- | --- |
| Standard RFV2 | `abc888b3333d5c98a0d596803ed425a25d059b69ae9fdba82c98b51068fefdcf` | Passed |
| Packed RFV2 | `9de671d90d0246c5f0dc5dc321e75a98b0e638af89a44bc3677a2a159a278560` | Passed |

Both final baselines were generated by the unmodified `./fpga qualify-promote --record ... --physical-record ...` verifier at the original clean source commit. Each now records build, behavioral and physical status as passed. The previous software-only baseline revisions remain in Git history, and the original physical records and operator supplement are unchanged. The [reproduction and final qualification record](uart-font-rfv2-reproduction-2026-12-03.json) binds each final baseline to its exact qualification, bitstream and physical session hashes. Historical artifact paths are provenance, not prerequisites for reading the compact committed attestations.

The agreed production raster-engine was restored by volatile configuration and device identity verified. The restoration record is included in the compact closeout. No independent post-restoration VGA observation was collected. The board lease was released. The final RFV2 physical qualification finding is closed.

### Main integration verification

Merged main at `be15316814d96f22041957a73e0202936f7a9264`. Resolved the overlapping qualification regression tests by preserving both undercount and overcount rejection and selecting native source roots from the registered target owners, including shared VGA target sets. All 101 tests across nine affected host suites passed: recipes (13), qualification (30), UART font qualification (2), UART font mapping (4), OpenXC7 acceptance (17), storage policy (10), build manifests (8), raster build targets (9), and raster timing acceptance (8).

The incoming changes did not alter the UART renderer design inputs, font assets, recipes, implementation code or native renderer tests. All four exact current-recipe physical baselines remain byte-identical to their pre-merge records, with both final RFV2 session and qualification digests verified. Native HDL and hardware tests were not repeated during this integration; their original clean-source qualification evidence remains unchanged. No hardware access or implementation builds were performed.
