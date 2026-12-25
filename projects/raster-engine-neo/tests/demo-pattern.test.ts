import { expect, test } from 'bun:test';
import { createDemoPattern } from '../src/demo-pattern';
import { decodeScanline } from '../src/scanline-decoder';

test('demo programs cover every pixel exactly and exercise all opcodes', () => {
  const opcodes = new Set<number>();
  for (const width of [1, 17, 239, 240, 241, 1920, 3841]) {
    const pattern = createDemoPattern(width, 1080);
    const output = new Uint8Array(width);
    const view = new DataView(output.buffer);
    for (let y = 0; y < 240; y++) {
      const program = pattern.program(y, 0);
      let length = 0;
      for (const word of program) {
        const opcode = word >>> 30;
        opcodes.add(opcode);
        if (opcode === 1) length += (word >>> 8) & 65535;
        if (opcode === 3) {
          const n = (word >>> 24) & 63;
          expect(n).toBeLessThanOrEqual(24);
          length += n;
        }
        if (opcode === 0) length += 4;
      }
      expect(length).toBe(width);
      output.fill(255);
      decodeScanline(program, output, view);
      expect(output.every(index => index < 64)).toBe(true);
    }
    expect(pattern.program(0, 120)).toBe(pattern.program(0, 0));
  }
  expect([...opcodes].sort()).toEqual([0, 1, 2, 3]);
});

test('diamonds advance one scanline per 120 Hz tick at unchanged speed', () => {
  const pattern = createDemoPattern(1920, 1080);
  expect(pattern.program(0, 0.5)).toBe(pattern.programs[1]);
  expect(pattern.program(0, 1)).toBe(pattern.programs[2]);
  expect(pattern.program(0, 119.5)).toBe(pattern.programs[239]);
  expect(pattern.program(0, 120)).toBe(pattern.programs[0]);
});
