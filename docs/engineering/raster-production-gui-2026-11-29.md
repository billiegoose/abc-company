# Production RDC1 editor qualification — 2026-11-29

Production hardware remains the physically qualified Stage 11 live renderer. No new bitstream is required for the GUI consolidation.

- Stage 13: user confirmed live editor upload of Amber Components succeeded.
- User also confirmed `breakout.json` works on the production renderer without a firmware rebuild.
- Paint, temporarily converted to 1920 × 1080, was rejected with `Curve ROM supports radii through 31 pixels`. Independent software-only export reproduced the rejection. The saved scene contains 46 shapes, including shape 21 (126 × 84, radius 42), and a radius-30 shape. An in-memory diagnostic changing radius 42 to 31 still rejected the scene because its deltas exceed two bits. No scene file was changed by this diagnostic. Board camera capture showed no illuminated fault code.
- The existing curve RAM uses 16 profile pairs × 2 ends × 32 row-distance entries, with two-bit deltas. Measured maximum horizontal movements for radii 18, 24, 30, 31, 42 and 127 are respectively 3, 3, 4, 4, 5 and 8 pixels. The radius field and frontier movement constraints must both be respected. Do not silently clamp radii.
- GUI checkpoint `f3913fd` removes the FPGA engine selector and restricts the live upload API to RDC1. The rounded-capable software reference remains independent of FPGA engine selection.
- Follow-up tests: 27 Bun GUI/API tests passed; Python ran 38 tests with 28 passed and 10 skipped because the Pypeline runtime was not on PYTHONPATH. Resolution checks cover GUI scene switching and resolution edits, API rejection, and direct compiler rejection. Historical engineering targets remain separate.

Future larger-radius support should be qualified independently of the current working bitstream. The experimental variable-length curve cache is a possible direction, not yet a production capability.
