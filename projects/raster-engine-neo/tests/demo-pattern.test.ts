import { expect, test } from 'bun:test';
import { createDemoPattern } from '../src/demo-pattern';
import { decodeCompactScanline } from '../src/compact-scanline-decoder';

test('demo programs cover every pixel exactly and exercise all opcodes', () => {
  const opcodes = new Set<number>();
  for (const width of [1, 17, 239, 240, 241, 1920, 3841]) {
    const pattern = createDemoPattern(width, 1080);
    const output = new Uint8Array(width);
    for (let y = 0; y < 240; y++) {
      const program = pattern.program(y, 0);
      let length = 0;
      for (const word of program) {
        const opcode = word >>> 30;
        opcodes.add(opcode);
        if (opcode === 0) length += ((word >>> 6) & 2047) + 1;
        if (opcode === 2) {
          const n = ((word >>> 25) & 31) + 1;
          expect(n).toBeLessThanOrEqual(25);
          length += n;
        }
        if (opcode === 3) length += 5;
      }
      expect(length).toBe(width);
      output.fill(255);
      decodeCompactScanline(program, output);
      expect(output.every(index => index < 64)).toBe(true);
    }
    expect(pattern.program(0, 120)).toBe(pattern.program(0, 0));
  }
  expect([...opcodes].sort()).toEqual([0, 1, 2, 3]);
});
