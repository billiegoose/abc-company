/**
 * Decode a compact Y-program into successive X-program scanlines.
 *
 * Binary input formats
 * ====================
 * Diagrams show bits most-significant first. Each Y-program instruction
 * consists of consecutive 16-bit words in the order shown. Serialized
 * words and resource table elements are little-endian.
 * Reserved bits must be zero. All dimensions and offsets are direct values.
 *
 * Y-program (Uint16Array)
 * ----------------------
 * ROW (4 bytes):
 *   00rggyyy yyyyyyyy
 *   gggggggg ssssssss
 *   y: absolute Y coordinate (11 bits)
 *   g: number of new GLYPH instructions (10 bits)
 *   s: number of new SHAPE instructions (8 bits)
 *
 * GLYPH (4 bytes):
 *   01rrrxxx xxxxxxxx
 *   iicccccc iiiiiiii
 *   x: absolute X coordinate (11 bits)
 *   i: glyph table index (10 bits)
 *   c: palette index and stacking priority (6 bits)
 *
 * SHAPE (8 bytes):
 *   10rrrxxx xxxxxxxx
 *   iicccccc iiiiiiii
 *   kkkkrwww wwwwwwww
 *   rrrrrhhh hhhhhhhh
 *   x: absolute X coordinate (11 bits)
 *   i: curve table index (10 bits)
 *   c: palette index and stacking priority (6 bits)
 *   k: corner selection mask (4 bits, MSB to LSB: TL, TR, BL, BR)
 *      0b1000 top-left, 0b0100 top-right,
 *      0b0010 bottom-left, 0b0001 bottom-right
 *   w: width (11 bits)
 *   h: height (11 bits)
 *
 * Opcode 11 is reserved. ROW groups appear in nondecreasing Y order;
 * repeated Y coordinates are permitted. Counts describe newly allocated
 * primitives, not the total active population. The array length bounds
 * the program. Primitives expire automatically at the end of their height.
 * Higher palette indices win overlaps; equal indices compose as a union.
 * Uncovered pixels use palette index zero.
 *
 * Curve table (array of Uint16Array entries)
 * -----------------------------------------
 *   rrrrrhhh hhhhhhhh   Height (11 bits)
 *   rrrrrooo oooooooo   Absolute horizontal inset for row 0
 *   rrrrrooo oooooooo   Absolute horizontal inset for row 1
 *   ...                Exactly height offsets
 *
 * Up to 1024 curves. Offsets are unsigned absolute values, not deltas,
 * allowing direct access by local Y. Top corners use the offsets in
 * forward order; bottom corners use them in reverse order.
 * Enabled corner insets are additive on each edge, including where top
 * and bottom corner regions overlap vertically. The painted interval is
 * [x + TL + BL, x + width - TR - BR). If its end is at or before its
 * start, the shape contributes no pixels on that scanline.
 *
 * Glyph table (array of Uint16Array entries)
 * -----------------------------------------
 *   rrrhhhhh rrrvvvvv   First header halfword
 *   rrrwwwww rrrrrrrr   Second header halfword
 *   iiiiiiii iiiiiiii   Bitmap row ID 0
 *   iiiiiiii iiiiiiii   Bitmap row ID 1
 *   ...                Exactly height row IDs
 *
 * Up to 1024 glyphs. Height and width are 1..24; vertical offset is
 * unsigned 0..24 and delays rendering relative to the activating ROW.
 * A glyph expires at activationY + verticalOffset + height.
 * Each entry occupies 4 + 2 * height bytes (maximum 52 bytes).
 * Larger bitmaps are decomposed into adjacent glyphs by software.
 *
 * Bitmap row dictionary (Uint32Array)
 * -----------------------------------
 *   rrrrrrrr mmmmmmmm mmmmmmmm mmmmmmmm
 *
 * Up to 65536 entries, indexed by the glyph's 16-bit row IDs.
 * Each entry is a 24-bit mask in a 32-bit word. Bit zero is the leftmost
 * pixel; zero bits are transparent. Bits beyond glyph width are ignored.
 *
 * Resource tables use separate typed-array entries in this provisional
 * API. A packed resource directory and its address format are not yet
 * specified.
 *
 * Output
 * ------
 * One Uint32Array per scanline, in ascending Y order starting at zero.
 * Each uses the existing LITERAL / RUN / SET_COLORS / MASK instruction
 * format documented in scanline-decoder.ts and emits exactly width pixels.
 * No full-frame pixel buffer is required by this interface.
 */
export function* decodeFrame(
  program: Uint16Array,
  curves: readonly Uint16Array[],
  glyphs: readonly Uint16Array[],
  bitmapRows: Uint32Array,
  width: number,
  height: number,
): Generator<Uint32Array, void, unknown> {
  let y = -1, foreground = 0, background = 0;
  let i = 0;
  let activeShapes = [] as Shape[];
  let activeGlyphs = [];
  // For each row in the frame...
  for (let row = 0; row < height; row++) {
    // See if there are new instructions for this row
    while (y <= row && i < program.length) {
      const word = program[i];
      switch (word >>> 14) {
        case 0: {
          const word2 = program[++i];
          y = word & 0x7ff;
          let s = word2 & 0x0F;
          let g = word2 >> 8;
          break;
        }
        case 1:
          break;

        case 2: {
          const word2 = program[++i];
          const word3 = program[++i];
          const word4 = program[++i];
          const shape: Shape = {
            y: row,
            x: word & 0x7FF,
            w: word3 & 0x7FF,
            h: word4 & 0x7FF,
            c: (word2 >> 8) & 0x3F,
            i: (word2 & 0x0F) | (word2 >> 6) & 0x300,
            k: (word3 >> 12),
          };
          activeShapes.push(shape);
          break;
        }
        case 3:
          break;
      }
      i++;
    }

    // Remove inactive shapes
    activeShapes = activeShapes.filter((shape) => shape.y + shape.h > row);

    // Mark start paint and stop paint positions
    const paintEvents = [] as Paint[];
    for (const shape of activeShapes) {
      const dt = row - shape.y + 1;
      const db = shape.y + shape.h - row;
      const curveRows = curves[shape.i][0];
      const topLeftCornerOffset = ((shape.k & 0b1000) && curveRows >= dt)
        ? curves[shape.i][dt]
        : 0;
      const topRightCornerOffset = (shape.k & 0b0100) && curveRows >= dt
        ? curves[shape.i][dt]
        : 0;
      const bottomLeftCornerOffset = (shape.k & 0b0010) && curveRows >= db
        ? curves[shape.i][db]
        : 0;
      const bottomRightCornerOffset = (shape.k & 0b0001) && curveRows >= db
        ? curves[shape.i][db]
        : 0;
      const start = shape.x + topLeftCornerOffset + bottomLeftCornerOffset;
      const end = shape.x + shape.w -
        topRightCornerOffset - bottomRightCornerOffset;
      if (end > start) {
        paintEvents.push({
          x: start,
          color: shape.c,
          delta: 1,
        });
        paintEvents.push({
          x: end,
          color: shape.c,
          delta: -1,
        });
      }
    }

    // Sort paint events by x
    paintEvents.sort((a, b) => a.x - b.x);

    // Composite paint events
    let activeScanline: number[] = [];
    let activePaintLayers: number[] = new Array(64).fill(0);
    let lastX = 0;
    for (const e of paintEvents) {
      if (e.x > lastX) {
        const index = activePaintLayers.findLastIndex(Boolean);
        activeScanline.push(RUN(e.x - lastX, index === -1 ? 0 : index));
      }
      activePaintLayers[e.color] += e.delta;
      lastX = e.x;
    }

    const index = activePaintLayers.findLastIndex(Boolean);
    console.assert(index === -1);

    // Finish row in background color
    if (lastX < width) {
      activeScanline.push(RUN(width - lastX, 0));
    }

    // Emit scanline
    yield new Uint32Array(activeScanline);
  }
}

function RUN(length: number, color: number) {
  return (1 << 30) | (length << 8) | color;
}

type Shape = {
  y: number;
  x: number;
  w: number;
  h: number;
  c: number;
  i: number;
  k: number;
};

type Paint = {
  x: number;
  color: number;
  delta: 1 | -1;
};
