import { expect, test } from "bun:test";
import { expandPalette } from "../src/palette";

test("expands every RGB444 color exactly to normalized RGBA", () => {
  for (let base = 0; base < 4096; base += 64) {
    const palette = Uint32Array.from({length: 64}, (_, i) => base + i);
    const rgba = expandPalette(palette);
    expect(rgba.length).toBe(256);
    for (let i = 0; i < 64; i++) {
      const rgb = palette[i];
      expect(Array.from(rgba.subarray(i*4, i*4+4), v => Math.round(v*255))).toEqual([((rgb >>> 8)&15)*17, ((rgb >>> 4)&15)*17, (rgb&15)*17, 255]);
    }
  }
});

test("rejects invalid RGB444 palettes", () => {
  expect(() => expandPalette(new Uint32Array(63))).toThrow();
  const palette = new Uint32Array(64);
  palette[63] = 0x1000;
  expect(() => expandPalette(palette)).toThrow();
});
