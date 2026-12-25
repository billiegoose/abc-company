/**
 * Compact Scanline Program: one unsigned 32-bit word per instruction.
 * Bits 31:30 select an opcode; the remaining fields are:
 *
 *   00 RUN        [29:17] reserved, [16:6] length-1, [5:0] index
 *   01 SET_COLORS [29:12] reserved, [11:6] foreground, [5:0] background
 *   10 MASK       [29:25] length-1, [24:0] mask (1..25 pixels)
 *   11 LITERAL    five six-bit palette indices, leftmost in [5:0]
 *
 * MASK emits bits from least significant to most significant, selecting the
 * foreground for 1 and the background for 0. SET_COLORS emits no pixels.
 * RUN and LITERAL do not alter the mask colors.
 *
 * Decode a valid, complete scanline into caller-owned storage. The program
 * must initialize colors before its first MASK and emit exactly output.length
 * pixels. A subarray may be supplied for either argument. Input is read-only;
 * malformed-program handling is intentionally unspecified at this stage.
 */
export function decodeCompactScanline(
  program: Uint32Array,
  output: Uint8Array,
): void {
  const state = {
    start: 0,
    foreground: 0,
    background: 0,
  };

  for (let i = 0; i < program.length; i++) {
    const word = program[i];
    switch (getField(word, FIELDS.OPCODE)) {
      case 0: {
        const index = getField(word, FIELDS.RUN.INDEX);
        const length = getField(word, FIELDS.RUN.LENGTH) + 1;
        const end = state.start + length;
        output.fill(index, state.start, end);
        state.start = end;
        break;
      }
      case 1: {
        state.foreground = getField(word, FIELDS.SET_COLORS.FOREGROUND);
        state.background = getField(word, FIELDS.SET_COLORS.BACKGROUND);
        break;
      }
      case 2: {
        const mask = getField(word, FIELDS.MASK.MASK);
        const length = getField(word, FIELDS.MASK.LENGTH) + 1;
        const start = state.start;
        const bg = state.background;
        const diff = state.foreground ^ bg;
        for (let i = 0; i < length; i++) {
          output[start + i] = bg ^ (-((mask >>> i) & 1) & diff);
        }
        state.start += length;
        break;
      }
      case 3: {
        output[state.start] = getField(word, FIELDS.LITERAL.ONE);
        output[state.start + 1] = getField(word, FIELDS.LITERAL.TWO);
        output[state.start + 2] = getField(word, FIELDS.LITERAL.THREE);
        output[state.start + 3] = getField(word, FIELDS.LITERAL.FOUR);
        output[state.start + 4] = getField(word, FIELDS.LITERAL.FIVE);
        state.start += 5;
        break;
      }
    }
  }
}

const FIELDS = {
  OPCODE: bitmask(2, 30),
  RUN: bitfields({
    INDEX: 6,
    LENGTH: 11,
  }),
  SET_COLORS: bitfields({
    BACKGROUND: 6,
    FOREGROUND: 6,
  }),
  MASK: bitfields({
    MASK: 25,
    LENGTH: 5,
  }),
  LITERAL: bitfields({
    ONE: 6,
    TWO: 6,
    THREE: 6,
    FOUR: 6,
    FIVE: 6,
  }),
};

function bitfields<T extends Record<string, number>>(
  widths: T,
): { [K in keyof T]: BitField } {
  let offset = 0;
  let fields = {} as { [K in keyof T]: BitField };
  for (const key in widths) {
    fields[key] = bitmask(widths[key], offset);
    offset += widths[key];
  }
  return fields;
}

function bitmask(width: number, offset: number = 0) {
  return {
    mask: ((1 << width) - 1) << offset,
    offset,
  };
}

type BitField = {
  mask: number;
  offset: number;
};

function getField(source: number, field: BitField) {
  return (source & field.mask) >>> field.offset;
}
