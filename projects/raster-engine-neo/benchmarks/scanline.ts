import { decodeCompactScanline as experiment } from '../src/compact-scanline-decoder-experiment';
import { decodeCompactScanline } from '../src/compact-scanline-decoder';

type Decoder = typeof decodeCompactScanline;
const WIDTH = 1920;
const HEIGHT = 1080;
const run = (length: number, index: number) => ((length - 1) << 6) | index;
const colors = (fg: number, bg: number) => (0x40000000 | (fg << 6) | bg) >>> 0;
const mask = (length: number, bits: number) => (0x80000000 | ((length - 1) << 25) | bits) >>> 0;
const literal = (a: number, b: number, c: number, d: number, e: number) => (0xc0000000 | a | b << 6 | c << 12 | d << 18 | e << 24) >>> 0;

function workload(kind: string) {
  const programs: Uint32Array[] = [];
  const expected = new Uint8Array(WIDTH * HEIGHT);
  let seed = 0x12345678;
  const random = () => { seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5; return seed >>> 0; };
  for (let y = 0; y < HEIGHT; y++) {
    const words: number[] = [];
    let x = 0;
    const emitRun = (n: number, color: number) => {
      words.push(run(n, color));
      expected.fill(color, y * WIDTH + x, y * WIDTH + x + n);
      x += n;
    };
    const emitMask = (n: number, fg: number, bg: number) => {
      const bits = random() & 0x1ffffff;
      words.push(colors(fg, bg), mask(n, bits));
      for (let i = 0; i < n; i++) expected[y * WIDTH + x++] = bits & (1 << i) ? fg : bg;
    };
    const emitLiteral = () => {
      const a = random() % 64, b = random() % 64, c = random() % 64, d = random() % 64, e = random() % 64;
      words.push(literal(a, b, c, d, e));
      expected.set([a,b,c,d,e], y * WIDTH + x);
      x += 5;
    };
    while (x < WIDTH) {
      const remaining = WIDTH - x;
      if (kind === 'RUN') emitRun(Math.min(remaining, 64 + random() % 449), random() % 64);
      else if (kind === 'MASK') emitMask(Math.min(remaining, 8 + random() % 18), random() % 64, random() % 64);
      else if (kind === 'LITERAL') emitLiteral();
      else if (remaining < 5) emitRun(remaining, 0);
      else {
        const choice = random() % 4;
        if (choice < 2) emitRun(Math.min(remaining, 8 + random() % 121), random() % 64);
        else if (choice === 2) emitMask(Math.min(remaining, 8 + random() % 18), random() % 64, random() % 64);
        else emitLiteral();
      }
    }
    programs.push(Uint32Array.from(words));
  }
  return { programs, expected, instructions: programs.reduce((sum, row) => sum + row.length, 0) };
}

export function benchmark(samples = 15, batch = 10) {
  const results = [];
  for (const kind of ['RUN', 'MASK', 'LITERAL', 'MIXED']) {
    const { programs, expected, instructions } = workload(kind);
    const output = new Uint8Array(expected.length);
    const rows = programs.map((_, y) => output.subarray(y * WIDTH, (y + 1) * WIDTH));
    const frame = (decoder: Decoder) => {
      for (let y = 0; y < HEIGHT; y++) decoder(programs[y], rows[y]);
    };
    const verify = () => {
      for (let i = 0; i < output.length; i++) if (output[i] !== expected[i]) throw new Error(`${kind}: mismatch at ${i}`);
    };
    const variants = [decodeCompactScanline, experiment];
    for (const decoder of variants) {
      output.fill(255);
      frame(decoder);
      verify();
      for (let i = 0; i < 30; i++) frame(decoder);
    }
    const times: number[][] = [[], []];
    for (let sample = 0; sample < samples; sample++) {
      for (const v of sample % 2 ? [1, 0] : [0, 1]) {
        const start = performance.now();
        for (let i = 0; i < batch; i++) frame(variants[v]);
        times[v].push((performance.now() - start) / batch);
        verify();
      }
    }
    const stats = (values: number[]) => {
      const sorted = [...values].sort((a,b) => a-b);
      return { median: sorted[Math.floor(sorted.length / 2)], p90: sorted[Math.ceil(sorted.length * 0.9) - 1], min: sorted[0], samples: values };
    };
    const baseline = stats(times[0]), experimental = stats(times[1]);
    results.push({ workload: kind, instructions, baseline, experimental, speedup: baseline.median / experimental.median });
  }
  return results;
}
