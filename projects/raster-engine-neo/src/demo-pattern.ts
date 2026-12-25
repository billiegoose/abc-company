/** A cyclic collection of compact scanline programs, compiled once at startup. */
export function createDemoPattern(width: number, height: number) {
  const period = 240;
  const programs: Uint32Array[] = [];
  const colors = [3, 4, 5, 6, 7, 8];
  for (let row = 0; row < period; row++) {
    const words: number[] = [];
    let x = 0;
    const run = (length: number, index: number) => {
      let remaining = Math.min(length, width - x);
      while (remaining > 0) {
        const n = Math.min(remaining, 2048);
        words.push(((n - 1) << 6) | index);
        x += n;
        remaining -= n;
      }
    };
    while (x < width) {
      const tile = Math.floor(x / 240);
      const center = tile * 240 + 120;
      const distance = Math.abs(row - 120);
      const color = colors[tile % colors.length];
      const left = center - (120 - distance);
      const right = center + (120 - distance);
      const end = Math.min(width, (tile + 1) * 240);
      run(Math.max(0, left - x), 0);
      const edge = Math.min(12, Math.max(0, right - x), width - x);
      if (edge > 0) {
        words.push(0x40000000 | (color << 6) | 0);
        words.push(0x80000000 | ((edge - 1) << 25) | (row % 2 ? 0x555 : 0xaaa));
        x += edge;
      }
      const inner = Math.max(0, right - x - 12);
      run(inner, color);
      if (right - x >= 5 && width - x >= 5) {
        words.push(0xc0000000 | color | (5 << 6) | (10 << 12) | (5 << 18) | (color << 24));
        x += 5;
      }
      run(Math.max(0, right - x), color);
      run(end - x, 2);
    }
    programs.push(Uint32Array.from(words));
  }
  return {
    programs,
    program(y: number, frame: number): Uint32Array {
      // A vertical phase shift makes the diamond lattice scroll seamlessly.
      return programs[(Math.floor(y * 1080 / height) + frame * 2) % period];
    },
  };
}
