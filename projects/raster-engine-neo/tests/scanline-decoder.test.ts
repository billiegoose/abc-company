import { expect, test } from 'bun:test';
import { decodeScanline } from '../src/scanline-decoder';

const run = (n: number, color: number) => 0x40000000 | (n << 8) | color;
const mask = (n: number, bits: number) => 0xc0000000 | (n << 24) | bits;

test('raw byte-aligned wire words, zero lengths, and persistent colors', () => {
  const output = new Uint8Array(11).fill(255);
  decode(Uint32Array.of(0x80000902, 0x4000003f, 0xc0000000, 0xc3000005, 0x4000023f, 0x3f201100, 0xc2000002), output);
  expect(Array.from(output)).toEqual([9,2,9,63,63,0,17,32,63,2,9]);
});

test('maximum RUN length and every palette index', () => {
  const output = new Uint8Array(65535 + 64).fill(255);
  decode(Uint32Array.of(0x40ffff3f, ...Array.from({length:64}, (_, i) => run(1,i))), output);
  expect(output.subarray(0,65535)).toEqual(new Uint8Array(65535).fill(63));
  expect(Array.from(output.subarray(65535))).toEqual(Array.from({length:64}, (_, i) => i));
});

test('unaligned LITERAL stores respect subarray boundaries and input is unchanged', () => {
  for (let offset = 1; offset <= 4; offset++) {
    const backing = new Uint8Array(offset + 7).fill(255);
    const words = Uint32Array.of(0xffffffff, run(1,7), 0x3f201100, 0xffffffff);
    decode(words.subarray(1,3), backing.subarray(offset,offset+5));
    expect(Array.from(backing)).toEqual([...Array(offset).fill(255),7,0,17,32,63,255,255]);
    expect(words).toEqual(Uint32Array.of(0xffffffff, run(1,7), 0x3f201100, 0xffffffff));
  }
});

test('every MASK length and bit position including zero length', () => {
  for (let n = 0; n <= 24; n++) for (let bit = 0; bit < 24; bit++) {
    const backing = new Uint8Array(n+4).fill(255);
    decode(Uint32Array.of(run(1,7),0x80003f11,mask(n,1<<bit),run(1,9)), backing.subarray(1,n+3));
    expect(Array.from(backing)).toEqual([255,7,...Array.from({length:n},(_,i)=>i===bit?63:17),9,255]);
  }
});

function decode(program: Uint32Array, output: Uint8Array): void {
  decodeScanline(program, output, new DataView(output.buffer, output.byteOffset, output.byteLength));
}

test("reuses the same DataView across frames", () => {
  const output = new Uint8Array(4);
  const view = new DataView(output.buffer);
  decodeScanline(Uint32Array.of(0x04030201), output, view);
  expect([...output]).toEqual([1, 2, 3, 4]);
  decodeScanline(Uint32Array.of(0x08070605), output, view);
  expect([...output]).toEqual([5, 6, 7, 8]);
});

test('full literal scanline covers all palette indices', () => {
  const expected = Uint8Array.from({length:1920}, (_, i) => (i * 37 + 11) % 64);
  const words = new Uint32Array(480);
  const source = new DataView(expected.buffer);
  for (let i=0;i<words.length;i++) words[i]=source.getUint32(i*4,true);
  const output = new Uint8Array(1920).fill(255);
  decode(words,output);
  expect(output).toEqual(expected);
});
test('split glyph mask preserves pixel positions across background changes', () => {
  const glyph = '101100110010110011001';
  const bits = (s:string) => parseInt([...s].reverse().join(''),2);
  const output = new Uint8Array(glyph.length).fill(255);
  decode(Uint32Array.of(0x80000c01,mask(8,bits(glyph.slice(0,8))),0x80000c02,mask(13,bits(glyph.slice(8)))),output);
  expect([...output]).toEqual([...glyph].map((bit,x)=>bit==='1'?12:x<8?1:2));
});
