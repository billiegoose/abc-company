import { createWasmDecoder, supportsWasmSimd } from "../src/wasm-decoder";
import { decodeScanline } from '../src/scanline-decoder';

const WIDTH = 1920;
const HEIGHT = 1080;
const run = (length: number, index: number) => 0x40000000 | (length << 8) | index;
const colors = (fg: number, bg: number) => (0x80000000 | (fg << 8) | bg) >>> 0;
const mask = (length: number, bits: number) => (0xc0000000 | (length << 24) | bits) >>> 0;
const literal = (a: number, b: number, c: number, d: number) => (a | b << 8 | c << 16 | d << 24) >>> 0;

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
      const bits = random() & 0xffffff;
      words.push(colors(fg, bg), mask(n, bits));
      for (let i = 0; i < n; i++) expected[y * WIDTH + x++] = bits & (1 << i) ? fg : bg;
    };
    const emitLiteralWord = () => {
      const a = random() % 64, b = random() % 64, c = random() % 64, d = random() % 64;
      words.push(literal(a, b, c, d));
      expected.set([a,b,c,d], y * WIDTH + x);
      x += 4;
    };
    const emitLiteral = () => {
      for (let i = 0; i < 5; i++) emitLiteralWord();
    };
    if (kind === 'PREDICTABLE' || kind === 'RANDOMIZED') {
      // 120 groups of 16 pixels: identical instruction histogram, lengths,
      // and output pixels. Only the ordering of equivalent groups changes.
      const groups = Array.from({length:120}, (_,i)=>i%3);
      if(kind === 'RANDOMIZED') {
        for(let i=groups.length-1;i>0;i--) {const j=random()%(i+1);[groups[i],groups[j]]=[groups[j],groups[i]];}
      }
      for(const op of groups) {
        if(op===0) emitRun(16,7);
        else if(op===1) {words.push(colors(7,7),mask(16,0xaaaa));expected.fill(7,y*WIDTH+x,y*WIDTH+x+16);x+=16;}
        else {for(let j=0;j<4;j++)words.push(literal(7,7,7,7));expected.fill(7,y*WIDTH+x,y*WIDTH+x+16);x+=16;}
      }
    }
    while (x < WIDTH) {
      const remaining = WIDTH - x;
      if (kind === 'RUN') emitRun(Math.min(remaining, 64 + random() % 449), random() % 64);
      else if (kind === 'MASK') emitMask(Math.min(remaining, 8 + random() % 17), random() % 64, random() % 64);
      else if (kind === 'LITERAL') emitLiteral();
      else if (remaining < 20) emitRun(remaining, 0);
      else {
        const choice = random() % 4;
        if (choice < 2) emitRun(Math.min(remaining, 8 + random() % 121), random() % 64);
        else if (choice === 2) emitMask(Math.min(remaining, 8 + random() % 17), random() % 64, random() % 64);
        else emitLiteral();
      }
    }
    programs.push(Uint32Array.from(words));
  }
  return { programs, expected, instructions: programs.reduce((sum, row) => sum + row.length, 0) };
}

export function benchmark(samples = 15, batch = 10) {
  const results = [];
  for (const kind of ['RUN', 'MASK', 'LITERAL', 'MIXED', 'PREDICTABLE', 'RANDOMIZED']) {
    const { programs, expected } = workload(kind);
    const output = new Uint8Array(expected.length);
    const rows = programs.map((_, y) => output.subarray(y * WIDTH, (y + 1) * WIDTH));
    const views = rows.map(row => new DataView(row.buffer, row.byteOffset, row.byteLength));
    const frame = () => {
      for (let y = 0; y < HEIGHT; y++) decodeScanline(programs[y], rows[y], views[y]);
    };
    const wasm = createWasmDecoder(WIDTH,HEIGHT,programs);
    const wasmFrame = () => wasm.decode(y=>y);
    const variants: [string,()=>void,Uint8Array][] = [["js",frame,output],["wasm",wasmFrame,wasm.pixels]];
    if (supportsWasmSimd()) {
      const simd = createWasmDecoder(WIDTH,HEIGHT,programs,false,true);
      variants.push(["wasm-simd",()=>simd.decode(y=>y),simd.pixels]);

    }
    const verify = (target:Uint8Array) => {
      for (let i = 0; i < target.length; i++) if (target[i] !== expected[i]) throw new Error(`${kind}: mismatch at ${i}`);
    };
    for(const [,render,target] of variants) {target.fill(255);render();verify(target);}
    for(let i=0;i<30;i++) for(const [,render] of variants) render();
    const timings=variants.map(()=>[] as number[]);
    for(let sample=0;sample<samples;sample++) {
      for(let k=0;k<variants.length;k++) {
        const v=(sample+k)%variants.length;
        const [,render,target]=variants[v];
        target.fill(255);
        const start=performance.now();
        for(let i=0;i<batch;i++)render();
        timings[v].push((performance.now()-start)/batch);
        verify(target);
      }
    }
    for(let v=0;v<variants.length;v++) {
    const [backend]=variants[v];
    const times=timings[v];
    const sorted = [...times].sort((a,b) => a-b);
    const instructions = programs.reduce((sum, row) => sum + row.length, 0);
    const median = sorted[Math.floor(sorted.length / 2)];
    results.push({ backend, workload: kind, instructions, bytes: instructions * 4, fps: 1000 / median, median, p90: sorted[Math.ceil(sorted.length * 0.9) - 1], min: sorted[0], samples: times });
    }
  }
  return results;
}
