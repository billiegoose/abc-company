import { describe, expect, test } from "bun:test";
import { decodeCompactScanline } from "../src/compact-scanline-decoder";

// Test-only construction of wire words, independent of any future encoder.
const run = (length: number, index: number) => ((length - 1) << 6) | index;
const setColors = (foreground: number, background: number) =>
  (0x40000000 | (foreground << 6) | background) >>> 0;
const mask = (length: number, bits: number) =>
  (0x80000000 | ((length - 1) << 25) | bits) >>> 0;
const literal = (a: number, b: number, c: number, d: number, e: number) =>
  (0xc0000000 | (e << 24) | (d << 18) | (c << 12) | (b << 6) | a) >>> 0;

function expectDecoded(words: number[], expected: number[] | Uint8Array) {
  const program = Uint32Array.from(words);
  const output = new Uint8Array(expected.length).fill(0xff);
  decodeCompactScanline(program, output);
  expect(output).toEqual(Uint8Array.from(expected));
  expect(program).toEqual(Uint32Array.from(words));
}

describe("Compact Scanline Decoder", () => {
  test("RUN expands adjacent runs using length-minus-one and six-bit indices", () => {
    // Raw wire words: one zero, three index-63 pixels, then two index-17 pixels.
    expectDecoded([0x00000000, 0x000000bf, 0x00000051], [
      0,
      63,
      63,
      63,
      17,
      17,
    ]);
  });

  test("RUN supports the maximum length of 2048 pixels", () => {
    expectDecoded([0x0001ffff], new Uint8Array(2048).fill(63));
  });

  test("RUN can address every palette entry", () => {
    const indices = Array.from({ length: 64 }, (_, i) => i);
    expectDecoded(indices.map((index) => run(1, index)), indices);
  });

  test("SET_COLORS emits no pixels and MASK consumes bits least-significant first", () => {
    // Colors 17 and 34, followed by five mask bits 10110 (LSB first).
    expectDecoded([0x40000462, 0x88000016], [34, 17, 17, 34, 17]);
  });

  test("MASK supports one pixel and the full 25-bit payload", () => {
    expectDecoded(
      [setColors(63, 0), mask(1, 0), mask(1, 1), mask(25, 0x01000001)],
      [0, 63, 63, ...Array<number>(23).fill(0), 63],
    );
  });

  test("LITERAL emits exactly five six-bit indices in low-to-high field order", () => {
    // Each field differs; the final one exercises the highest palette index.
    expectDecoded([0xff103081, literal(63, 0, 32, 7, 16)], [
      1,
      2,
      3,
      4,
      63,
      63,
      0,
      32,
      7,
      16,
    ]);
  });

  test("mixed instructions preserve foreground/background state across runs and literals", () => {
    expectDecoded([
      setColors(9, 2),
      mask(3, 0b101),
      run(2, 63),
      literal(0, 1, 2, 3, 4),
      mask(2, 0b10),
      setColors(9, 7),
      mask(4, 0b0110),
      setColors(4, 3),
      setColors(6, 1),
      mask(2, 0b01),
    ], [9, 2, 9, 63, 63, 0, 1, 2, 3, 4, 2, 9, 7, 9, 9, 7, 6, 1]);
  });

  test("a glyph mask can be split at a background change without moving glyph pixels", () => {
    const glyph = "101100110010110011001"; // 21 pixels in display order
    const leftWidth = 8;
    const bits = (row: string) => parseInt(row.split("").reverse().join(""), 2);
    const foreground = 12;
    const expected = Array.from(
      glyph,
      (bit, x) => bit === "1" ? foreground : x < leftWidth ? 1 : 2,
    );
    expectDecoded([
      setColors(foreground, 1),
      mask(leftWidth, bits(glyph.slice(0, leftWidth))),
      setColors(foreground, 2),
      mask(glyph.length - leftWidth, bits(glyph.slice(leftWidth))),
    ], expected);
  });

  test("decodes a full 1920-pixel scanline using only literal instructions", () => {
    const indices = Array.from({ length: 1920 }, (_, x) => (x * 37 + 11) % 64);
    const words: number[] = [];
    for (let x = 0; x < indices.length; x += 5) {
      words.push(
        literal(
          indices[x],
          indices[x + 1],
          indices[x + 2],
          indices[x + 3],
          indices[x + 4],
        ),
      );
    }
    expect(words.length).toBe(384);
    expectDecoded(words, indices);
  });

  test("decodes into a framebuffer subarray without touching neighboring pixels", () => {
    const buffer = new Uint8Array(12).fill(0xff);
    const words = Uint32Array.of(
      run(1, 0),
      run(3, 7),
      literal(1, 2, 3, 4, 5),
      run(1, 11),
    );
    decodeCompactScanline(words.subarray(1, 3), buffer.subarray(2, 10));
    expect(buffer).toEqual(
      Uint8Array.of(255, 255, 7, 7, 7, 1, 2, 3, 4, 5, 255, 255),
    );
  });

  test("reusing output storage replaces every pixel of the previous scanline", () => {
    const output = new Uint8Array(5).fill(0xff);
    decodeCompactScanline(Uint32Array.of(run(5, 63)), output);
    expect(output).toEqual(Uint8Array.of(63, 63, 63, 63, 63));
    decodeCompactScanline(Uint32Array.of(literal(0, 1, 2, 3, 4)), output);
    expect(output).toEqual(Uint8Array.of(0, 1, 2, 3, 4));
  });
});

test('MASK handles every valid length, bit position and exact output boundary', () => {
  for (let length = 1; length <= 25; length++) {
    for (let bit = 0; bit < 25; bit++) {
      const backing = new Uint8Array(length + 4).fill(255);
      const output = backing.subarray(1, length + 3);
      const bits = 1 << bit;
      decodeCompactScanline(Uint32Array.of(
        7,
        0x40000000 | (63 << 6) | 17,
        0x80000000 | ((length - 1) << 25) | bits,
        9,
      ), output);
      expect(Array.from(backing)).toEqual([
        255, 7,
        ...Array.from({ length }, (_, i) => i === bit ? 63 : 17),
        9, 255,
      ]);
    }
  }
});
