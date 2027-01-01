import {validateFrame} from "./frame-validator";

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
  validateFrame({program, curves, glyphs, bitmapRowIds, bitmapRows}, width, height);
  let y = -1;
  let i = 0;
  type Entry = { event: Paint; slot: number };
  type LiveShape = Shape & { start: Entry; end: Entry; curve: Uint16Array };
  type LiveGlyph = Glyph & { entry: Entry };
  const shapeUpdates: LiveShape[][] = Array.from({ length: height }, () => []);
  function schedule(shape: LiveShape, row: number) {
    if (row < height) shapeUpdates[row].push(shape);
  }
  let activeGlyphs: LiveGlyph[] = [];
  const buckets: Entry[][] = Array.from({ length: width + 1 }, () => []);
  const occupancy = new Uint32Array(Math.ceil((width + 1) / 32));
  function remove(entry: Entry) {
    if (entry.slot < 0) return;
    const x = entry.event.x;
    const bucket = buckets[x];
    const last = bucket.pop()!;
    if (last !== entry) {
      bucket[entry.slot] = last;
      last.slot = entry.slot;
    }
    entry.slot = -1;
    if (!bucket.length) occupancy[x >>> 5] &= ~(1 << (x & 31));
  }
  function place(entry: Entry, x: number) {
    if (entry.slot >= 0 && entry.event.x === x) return;
    remove(entry);
    if (x < 0 || x > width) return;
    entry.event.x = x;
    entry.slot = buckets[x].length;
    buckets[x].push(entry);
    occupancy[x >>> 5] |= 1 << (x & 31);
  }
  place({ event: { type: "edge", x: width }, slot: -1 }, width);
  // For each row in the frame...
  for (let row = 0; row < height; row++) {
    // console.log("\nrow =", row);
    // See if there are new instructions for this row
    while (y <= row && i < program.length) {
      const word = program[i];
      switch (word >>> 14) {
        case 0: {
          ++i; // ROW counts have already been validated.
          y = word & 0x7ff;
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
          activeGlyphs.push({ ...glyph, entry: { event: { type: "mask", x: glyph.x, color: glyph.c, width: glyph.w, mask: 0 }, slot: -1 } });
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
          schedule({ ...shape, curve: curves[shape.i],
            start: { event: { type: "span", x: shape.x, color: shape.c, delta: 1 }, slot: -1 },
            end: { event: { type: "span", x: shape.x + shape.w, color: shape.c, delta: -1 }, slot: -1 },
          }, row);
          break;
        }
        case 3:
          break;
      }
      i++;
    }

    // Update only boundaries whose position or visibility has changed.
    for (const shape of shapeUpdates[row]) {
      if (shape.y + shape.h <= row) {
        remove(shape.start);
        remove(shape.end);
        continue;
      }
      const dt = row - shape.y + 1;
      const db = shape.y + shape.h - row;
      const curve = shape.curve;
      const top = dt <= curve[0] ? curve[dt] : 0;
      const bottom = db <= curve[0] ? curve[db] : 0;
      const start = shape.x + (shape.k & 8 ? top : 0) + (shape.k & 2 ? bottom : 0);
      const end = shape.x + shape.w - (shape.k & 4 ? top : 0) - (shape.k & 1 ? bottom : 0);
      if (end > start && start < width) {
        place(shape.start, start);
        if (end < width) place(shape.end, end);
        else remove(shape.end);
      } else {
        remove(shape.start);
        remove(shape.end);
      }
      // Revisit on the next curved row, at the bottom curve transition,
      // or at expiration. Straight interiors need no geometry processing.
      const expiry = shape.y + shape.h;
      const topRows = shape.k & 12 ? curve[0] : 0;
      const bottomRows = shape.k & 3 ? curve[0] : 0;
      const bottomStart = expiry - bottomRows;
      let next = expiry;
      if (dt <= topRows || (bottomRows && row >= bottomStart)) next = row + 1;
      else if (bottomRows) next = Math.min(next, bottomStart);
      schedule(shape, next);
    }
    shapeUpdates[row].length = 0;
    let live = 0;
    for (const glyph of activeGlyphs) {
      if (glyph.y + glyph.h <= row) {
        remove(glyph.entry);
        continue;
      }
      activeGlyphs[live++] = glyph;
      const rowId = bitmapRowIds[glyph.i + row - glyph.y];
      const word = bitmapRows[rowId >>> 1];
      const event = glyph.entry.event;
      if (event.type === "mask") event.mask = glyph.w <= 16
        ? (word >>> ((rowId & 1) << 4)) & 0xffff : word;
      if (glyph.x < width) place(glyph.entry, glyph.x);
    }
    activeGlyphs.length = live;

    // Composite paint events
    let activeScanline: number[] = [];
    let runColor = -1;
    let runLength = 0;
    const activePaintLayers = new Array<number>(64).fill(0);
    let low = 0, high = 0;
    let activeMasks: Mask[] = [];
    let foreground: number = -1;
    let background: number = -1;
    let lastX = 0;
    for (let i = 0; i < occupancy.length; i++) {
      let bits = occupancy[i];
      while (bits) {
        const x = (i << 5) + 31 - Math.clz32(bits & -bits);
        bits &= bits - 1;
        const bucket = buckets[x];
        const index = high ? 63 - Math.clz32(high) : low ? 31 - Math.clz32(low) : 0;

        if (x > lastX) {
          if (activeMasks.length === 0) {
            if (runColor !== index) {
              if (runLength) activeScanline.push(RUN(runLength, runColor));
              runColor = index;
              runLength = 0;
            }
            runLength += x - lastX;
          } else if (activeMasks.every((mask) => mask.color === activeMasks[0].color)) {
            const color = activeMasks[0].color;
            if (color <= index) {
              if (runColor !== index) {
                if (runLength) activeScanline.push(RUN(runLength, runColor));
                runColor = index;
                runLength = 0;
              }
              runLength += x - lastX;
            } else {
              if (foreground !== color || background !== index) {
                if (runLength) {
                  activeScanline.push(RUN(runLength, runColor));
                  runLength = 0;
                }
                activeScanline.push(SET_COLORS(color, index));
                foreground = color;
                background = index;
              }
              const end = Math.min(x, activeMasks.reduce(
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
                if (runLength) {
                  activeScanline.push(RUN(runLength, runColor));
                  runLength = 0;
                }
                activeScanline.push(MASK(len, word & (0xffffff >>> (24 - len))));
              }
              if (x > end) {
                if (runColor !== index) {
                  if (runLength) activeScanline.push(RUN(runLength, runColor));
                  runColor = index;
                  runLength = 0;
                }
                runLength += x - end;
              }
            }
          } else {
            // Mixed colors: resolve only the bounded glyph-covered interval.
            const end = Math.min(x, activeMasks.reduce((end, mask) => Math.max(end, mask.x + mask.width), lastX));
            const pixel = (pos: number) => {
              let color = index;
              for (const mask of activeMasks) {
                const offset = pos - mask.x;
                if (offset < mask.width && mask.color > color && ((mask.mask >>> offset) & 1)) color = mask.color;
              }
              return color;
            };
            let pos = lastX;
            for (; pos + 4 <= end; pos += 4) {
              if (runLength) { activeScanline.push(RUN(runLength, runColor)); runLength = 0; }
              activeScanline.push(pixel(pos) | (pixel(pos + 1) << 8) | (pixel(pos + 2) << 16) | (pixel(pos + 3) << 24));
            }
            for (; pos < end; pos++) {
              const color = pixel(pos);
              if (runColor !== color) {
                if (runLength) activeScanline.push(RUN(runLength, runColor));
                runColor = color; runLength = 0;
              }
              runLength++;
            }
            if (x > end) {
              if (runColor !== index) {
                if (runLength) activeScanline.push(RUN(runLength, runColor));
                runColor = index; runLength = 0;
              }
              runLength += x - end;
            }
          }
        }
        if (x === width) break;
        for (let j = 0; j < bucket.length; j++) {
          const e = bucket[j].event;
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
        }
        lastX = x;
        if (activeMasks.length) {
          activeMasks = activeMasks.filter((mask) => mask.x + mask.width > lastX);
        }
      }
    }


    // Layers may remain active beyond the right viewport edge.

    // Emit scanline
    if (runLength) activeScanline.push(RUN(runLength, runColor));
    yield new Uint32Array(activeScanline);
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
