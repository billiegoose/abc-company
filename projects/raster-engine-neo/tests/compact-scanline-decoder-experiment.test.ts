import { expect, test } from 'bun:test';
import { decodeCompactScanline } from '../src/compact-scanline-decoder-experiment';

test('experimental MASK handles every valid length, bit position and exact output boundary', () => {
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
