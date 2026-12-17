# RGB444 capture calibration — stimulus v1

These are digital stimuli for the qualified 1920 × 1080, 60 Hz RDC2 Raster Engine, not measurements of its analog output. No hardware or firmware modification is needed.

## Pages

Open the named `calibration-rgb444-v1-*` scenes in the normal Raster Engine editor. They use ordinary editable rectangular shapes, named drawing layers, a constant palette and the default Anana Regular font (no text objects). The manifest is authoritative for the unmodified fixtures.

| Page index | Scene suffix | Role | Patches |
|---|---|---|---:|
| 1 | red | fit | 16 |
| 2 | green | fit | 16 |
| 3 | blue | fit | 16 |
| 4 | neutral | fit | 16 |
| 5 | mixed | fit | 32 |
| 6 | validation | held out | 32 |

The first four pages cover every nibble value in order, including zero and full scale. The mixed page adds saturated secondaries, asymmetric channel combinations, multiple amber intensities and actual interface colors from the ANANA scenes/editor. Some intended RGB8 values deliberately map to the same RGB444 code: notably both near-black amber backgrounds become `000`. They are repeated digital stimuli, not independently distinguishable analog colors. Validation codes are unique and disjoint from all fitting patch codes.

Every page uses a `777` neutral surround, four separated asymmetric white corner markers, and three black/white page-identification bits at fixed positions near the top (least significant bit first, indices 1–6). The corner rectangles have distinct dimensions and known extents. These features support orientation, translation and horizontal/vertical scaling estimation. Registration and surround pixels are not fitting or validation samples.

The grid has four columns with 60-pixel horizontal and 24-pixel vertical gaps. Patches are 360 pixels wide and either 176 or 76 pixels tall. The manifest defines a 280-pixel-wide interior ROI inset by 40 horizontal and 16 vertical pixels, leaving 144 or 44 pixels of interior height. All coordinates use the active raster's top-left origin and half-open `[x, y, width, height]` bounds.

## Reproduction and admission

From `projects/raster-engine`:

```sh
python3 scripts/generate_rgb444_calibration.py --check
python3 -m unittest tests.python.test_rgb444_calibration
bun test tests/js/rgb444-calibration.test.js
```

Omit `--check` to regenerate the canonical scene JSON, RGB PNG references and `manifest.json`. The generator overwrites only its named artifacts; save experimental editor modifications under different scene names. PNGs are untagged, lossless, 8-bit RGB digital references with no color-management transform. Their pixels use `17 * nibble` rather than the original RGB8 source. The manifest records SHA-256 identities, page IDs, patch and ROI geometry, original RGB8 values, exact high-nibble RGB444 values, and expanded reference RGB8 values. Generation uses only the Python standard library.

The tests compare every reference pixel with the independent rounded compositor oracle and the palette emitted by the actual RDC2 compiler. The JavaScript test exercises normal scene discovery, loading, editing, saving and production HTTP export. All six pages pass the production geometry/frontier and composition timing admission checks. The fixtures do not modify FPGA source, configuration or the editor upload path.

## Measurement handoff to #25

1. Verify fixture hashes before use. Establish the authorized lab session, qualified RDC2 firmware identity and initial assets/restoration plan. Keep the compatible default RFV2 font layout; do not authorize a firmware restart merely to acquire these measurements. Use the ordinary editor upload flow and existing lab safeguards. Uploading a scene can write the runtime scene asset to flash, so obtain the applicable permission and account for journal/storage space. Offline exports and fixture tests do not access hardware.
2. Keep capture-card input mode, output dimensions, pixel format, RGB/YUV range, conversion settings, gain and any available automatic processing fixed and recorded. Capture losslessly where possible. Allow the page transition and capture pipeline to settle, then collect multiple frames of the same page. Record actual frame dimensions, acquisition settings, page identity, source hash and frame identity.
3. Locate the four white corner markers and fit the expected active-raster coordinate transform; verify the residuals and decode all three page bits. Reject wrong-page, clipped, unstable or poorly registered frames instead of sampling guessed positions. Check that transformed ROIs remain fully inside their patches; use a further inward inset if scaling/filtering spreads edges. Do not silently stretch a capture to the reference size.
4. For each fitting ROI, retain the measured capture RGB statistics (e.g. channel median, dispersion and clipping fraction over pixels and frames) alongside the intended RGB8 and exact RGB444 codes. Inspect independent channel responses, neutral tracking and cross-channel residuals on mixed colors. Repeated quantized codes help expose measurement variability; do not count them as distinct DAC settings. Record the capture range and conversion assumptions rather than presuming black and white equal 0 and 255.
5. Fit the model only from pages 1–5. Freeze model choice and parameters before evaluating page 6. Report held-out errors separately. Do not use page 6 to tune the model and then describe its errors as independent validation. If tuning is needed, reserve a fresh independent stimulus version.
6. Compare capture-relative RGB with the digital reference under the declared measurement convention. Neither these reference images nor capture-card RGB values constitute calibrated luminance, chromaticity, absolute colorimetry or a monitor characterization. The measured chain includes the VGA output, cable, ADC and capture conversion. Preserve raw observations, model/version metadata and restoration evidence.

No capture measurements or physical qualification were performed as part of stimulus design task #24.
