# Legacy text oracle

These are independent column-major data and renderer fixtures from fpgatool
`c2fcd49580c83e70840f1673914bc290a805a1cb`, retained for Raster's legacy Python
text rasterizer. See `provenance.json` for original paths, hashes, and adaptations.
They are test inputs, not selected production fonts. Do not replace them with
current fpgatool exports: the atlas layout and kerning recipe changed.

The renderer's imports use this private package instead of changing `sys.path`
or importing the production `hardware` namespace. Its rendering algorithm and
the column/advance data remain unchanged. Tests retain Raster's existing
SPACE advance adjustment without changing the reference bitmap.
