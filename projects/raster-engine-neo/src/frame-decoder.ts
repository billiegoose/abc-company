/**
 * Decode a compact Y-program into successive X-program scanlines.
 *
 * Binary input formats
 * ====================
 * Diagrams show bits most-significant first. Each Y-program instruction
 * consists of consecutive 16-bit words in the order shown. Serialized
 * words and resource table elements are little-endian.
 * Reserved bits must be zero. Dimensions and offsets are direct values
 * except for the glyph dimension encoding described below.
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
 * Glyph table (Uint32Array)
 * ------------------------
 *   rrrhhhhh rrrwwwww iiiiiiii iiiiiiii
 *   h: height (5 bits), zero encodes 32
 *   w: width (5 bits), zero encodes 32
 *   i: starting index in bitmap row ID table (16 bits)
 *
 * Up to 1024 fixed-size descriptors, four bytes each. Glyphs start at
 * the activating ROW and expire at activationY + height. Placement and
 * decomposition of larger bitmaps are software responsibilities.
 *
 * Bitmap row ID table (Uint16Array)
 * --------------------------------
 *   iiiiiiii iiiiiiis
 *   i: bitmap dictionary word index (15 bits)
 *   s: halfword selector (0 = low, 1 = high)
 *
 * Up to 65536 row IDs. Each glyph references height consecutive IDs,
 * starting at its descriptor's index. Sequences may overlap or be shared.
 * The entire referenced sequence must fit in the table without wrapping.
 *
 * Bitmap row dictionary (Uint32Array)
 * -----------------------------------
 *   mmmmmmmm mmmmmmmm mmmmmmmm mmmmmmmm
 *
 * Up to 32768 words. Glyphs of width 1..16 select a 16-bit halfword;
 * glyphs of width 17..32 use the entire word and require selector zero.
 * Bit zero of the selected mask is the leftmost pixel; zero bits are
 * transparent. Bits beyond glyph width are ignored. Masks wider than
 * 24 pixels must be split when emitted as X-program MASK instructions.
 *
 * Curves retain their provisional separate typed-array entries.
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
  glyphs: Uint32Array,
  bitmapRowIds: Uint16Array,
  bitmapRows: Uint32Array,
  width: number,
  height: number,
): Generator<Uint32Array, void, unknown> {
  let y = -1;
  let i = 0;
  let activeShapes = [] as Shape[];
  let activeGlyphs = [] as Glyph[];
  const buckets: Paint[][] = Array.from({ length: width + 1 }, () => []);
  const occupancy = new Uint32Array(Math.ceil((width + 1) / 32));
  const bucketLengths = new Uint32Array(width + 1);
  function insert(event: Paint) {
    buckets[event.x][bucketLengths[event.x]++] = event;
    occupancy[event.x >>> 5] |= 1 << (event.x & 31);
  }
  // For each row in the frame...
  for (let row = 0; row < height; row++) {
    // console.log("\nrow =", row);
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
        case 1: {
          const word2 = program[++i];
          const id = (word2 & 0xFF) | ((word2 >> 6) & 0x300);
          const descriptor = glyphs[id];
          const glyph: Glyph = {
            y: row,
            x: word & 0x7FF,
            w: ((descriptor >>> 16) & 31) || 32,
            h: ((descriptor >>> 24) & 31) || 32,
            c: (word2 >> 8) & 0x3F,
            i: descriptor & 0xFFFF,
          };
          activeGlyphs.push(glyph);
          break;
        }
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
            i: (word2 & 0xFF) | (word2 >> 6) & 0x300,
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
    activeGlyphs = activeGlyphs.filter((glyph) => glyph.y + glyph.h > row);

    // Mark start paint and stop paint positions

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
      if (end > start && start < width) {
        insert({
          type: "span",
          x: start,
          color: shape.c,
          delta: 1,
        });
        if (end < width) insert({
          type: "span",
          x: end,
          color: shape.c,
          delta: -1,
        });
      }
    }

    for (const glyph of activeGlyphs) {
      const rowId = bitmapRowIds[glyph.i + row - glyph.y];
      const word = bitmapRows[rowId >>> 1];
      const mask = glyph.w <= 16
        ? (word >>> ((rowId & 1) << 4)) & 0xffff
        : word;
      if (glyph.x < width) insert({
        type: "mask",
        x: glyph.x,
        color: glyph.c,
        width: glyph.w,
        mask,
      });
    }

    insert({ type: "edge", x: width });

    // Composite paint events
    let activeScanline: number[] = [];
    const activePaintLayers = new Array<number>(64).fill(0);
    let low = 0, high = 0;
    let activeMasks: Mask[] = [];
    let foreground: number = -1;
    let background: number = -1;
    let lastX = 0;
    for (let i = 0; i < occupancy.length; i++) {
      let bits = occupancy[i];
      occupancy[i] = 0;
      while (bits) {
        const x = (i << 5) + 31 - Math.clz32(bits & -bits);
        bits &= bits - 1;
        const bucket = buckets[x];
        for (let j = 0; j < bucketLengths[x]; j++) {
          const e = bucket[j];
          const index = high ? 63 - Math.clz32(high) : low ? 31 - Math.clz32(low) : 0;

          if (e.x > lastX) {
            if (activeMasks.length === 0) {
              emitRun(activeScanline, e.x - lastX, index);
            } else if (activeMasks.every((mask) => mask.color === activeMasks[0].color)) {
              const color = activeMasks[0].color;
              if (color <= index) {
                emitRun(activeScanline, e.x - lastX, index);
              } else {
                if (foreground !== color || background !== index) {
                  activeScanline.push(SET_COLORS(color, index));
                  foreground = color;
                  background = index;
                }
                const end = Math.min(e.x, activeMasks.reduce(
                  (x, mask) => Math.max(x, mask.x + mask.width), lastX,
                ));
                for (let x = lastX; x < end; x += 24) {
                  const len = Math.min(24, end - x);
                  let word = 0;
                  for (const mask of activeMasks) {
                    const offset = x - mask.x;
                    if (offset >= mask.width) continue;
                    const bits = mask.width === 32 ? mask.mask : mask.mask & (0xffffffff >>> (32 - mask.width));
                    word |= bits >>> offset;
                  }
                  activeScanline.push(MASK(len, word & (0xffffff >>> (24 - len))));
                }
                if (e.x > end) emitRun(activeScanline, e.x - end, index);
              }
            }
          }
          if (e.type === "span") {
            const count = activePaintLayers[e.color] += e.delta;
            const bit = 1 << (e.color & 31);
            if (e.color < 32) {
              low = count ? low | bit : low & ~bit;
            } else {
              high = count ? high | bit : high & ~bit;
            }
          } else if (e.type === "mask") {
            activeMasks.push(e);
          }
          if (e.type === "edge") break;
          lastX = e.x;
          if (activeMasks.length) {
              activeMasks = activeMasks.filter((mask) => mask.x + mask.width > lastX);
            }
        }
        bucketLengths[x] = 0;
      }
    }


    // Layers may remain active beyond the right viewport edge.

    // Emit scanline
    yield new Uint32Array(activeScanline);
  }
}

function emitRun(words: number[], length: number, color: number) {
  const last = words[words.length - 1];
  if ((last >>> 30) === 1 && (last & 255) === color) {
    const previous = (last >>> 8) & 65535;
    const merged = Math.min(65535, previous + length);
    words[words.length - 1] = RUN(merged, color);
    length -= merged - previous;
  }
  while (length > 0) {
    const n = Math.min(65535, length);
    words.push(RUN(n, color));
    length -= n;
  }
}

function RUN(length: number, color: number) {
  // console.log(`RUN(${length}, ${color})`);
  return (1 << 30) | (length << 8) | color;
}
function SET_COLORS(foreground: number, background: number) {
  // console.log(`SET_COLORS(${foreground}, ${background})`);
  return (2 << 30) | (foreground << 8) | background;
}
function MASK(length: number, mask: number) {
  // console.log(`MASK(${length}, ${printUint32(mask)})`);
  return (3 << 30) | (length << 24) | mask;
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

type Glyph = {
  y: number;
  x: number;
  w: number;
  h: number;
  c: number;
  i: number;
};

type Edge = {
  type: "edge";
  x: number;
};

type Span = {
  type: "span";
  x: number;
  color: number;
  delta: 1 | -1 | 0;
};

type Mask = {
  type: "mask";
  x: number;
  color: number;
  width: number;
  mask: number;
};

type Paint = Edge | Span | Mask;

function printUint32(x: number) {
  const a = (x >>> 24) & 0xFF;
  const b = (x >>> 16) & 0xFF;
  const c = (x >>> 8) & 0xFF;
  const d = x & 0xFF;
  return [a, b, c, d].map((e) => e.toString(2).padStart(8, "0")).join("_");
}
