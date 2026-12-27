import { describe, expect, test } from 'bun:test';
import { decodeFrame } from '../src/frame-decoder';
import { decodeScanline } from '../src/scanline-decoder';

const row = (y: number, glyphs: number, shapes: number) => [y | ((glyphs & 0x300) << 3), ((glyphs & 255) << 8) | shapes];
const resource = (id: number, color: number) => ((id & 0x300) << 6) | (color << 8) | (id & 255);
const glyph = (x: number, id: number, color: number) => [0x4000 | x, resource(id, color)];
const shape = (x: number, id: number, color: number, corners: number, w: number, h: number) => [0x8000 | x, resource(id, color), (corners << 12) | w, h];
const bitmap = (width: number, offset: number, ...ids: number[]) => Uint16Array.of((ids.length << 8) | offset, width << 8, ...ids);
const curve = (...offsets: number[]) => Uint16Array.of(offsets.length, ...offsets);
const square = curve();

// Validate the output ISA independently before decoding. In particular,
// decodeScanline alone does not detect every overlong RUN or MASK.
function decode(words: Uint32Array, width: number): number[] {
  expect(words).toBeInstanceOf(Uint32Array);
  let length = 0;
  for (const word of words) {
    switch (word >>> 30) {
      case 0:
        expect(word & 0xc0c0c0c0).toBe(0);
        length += 4;
        break;
      case 1:
        expect(word & 0x3f0000c0).toBe(0);
        length += (word >>> 8) & 65535;
        break;
      case 2:
        expect(word & 0x3fffc0c0).toBe(0);
        break;
      case 3: {
        const n = (word >>> 24) & 63;
        expect(n).toBeLessThanOrEqual(24);
        length += n;
        break;
      }
    }
  }
  expect(length).toBe(width);
  const pixels = new Uint8Array(width).fill(255);
  decodeScanline(words, pixels, new DataView(pixels.buffer));
  return [...pixels];
}

function render(program: number[], width: number, height: number, curves: Uint16Array[] = [square], glyphs: Uint16Array[] = [], masks: number[] = []): number[][] {
  const rows: number[][] = [];
  for (const words of decodeFrame(Uint16Array.from(program), curves, glyphs, Uint32Array.from(masks), width, height)) {
    expect(rows.length).toBeLessThan(height);
    rows.push(decode(words, width));
  }
  expect(rows.length).toBe(height);
  return rows;
}

const pixels = (s: string) => [...s].map(Number);

describe('1. Simple rectangles', () => {
  test('empty scene emits exactly one blank program per scanline', () => {
    expect(render([], 7, 3)).toEqual(Array.from({length: 3}, () => pixels('0000000')));
  });

  test('solid 1080p background is compact', () => {
    const iterator = decodeFrame(Uint16Array.of(...row(0,0,1), ...shape(0,0,63,0,1920,1080)), [square], [], new Uint32Array(), 1920,1080);
    let count = 0;
    for (const words of iterator) {
      expect(count++).toBeLessThan(1080);
      expect(words.length).toBe(1);
      expect(decode(words,1920)).toEqual(Array(1920).fill(63));
    }
    expect(count).toBe(1080);
  });

  test('raw wire words: sparse activation, rectangle extent and expiration', () => {
    expect(render([0x0001,0x0001,0x8002,0x0500,0x0003,0x0002],7,5)).toEqual([
      '0000000','0055500','0055500','0000000','0000000',
    ].map(pixels));
  });

  test('repeated ROW coordinates and overlapping shapes use maximum palette index', () => {
    expect(render([...row(0,0,1),...shape(1,0,7,0,4,3),...row(0,0,2),...shape(3,0,2,0,4,2),...shape(2,0,7,0,4,1)],8,4)).toEqual([
      '07777720','07777220','07777000','00000000',
    ].map(pixels));
  });

});

describe('2. Rounded rectangles', () => {
  test('each corner bit independently selects the correct edge and orientation', () => {
    const cases = [
      [8,['003333','033333','333333','333333']],
      [4,['333300','333330','333333','333333']],
      [2,['333333','333333','033333','003333']],
      [1,['333333','333333','333330','333300']],
      [15,['003300','033330','033330','003300']],
    ] as const;
    for (const [corners, expected] of cases) {
      expect(render([...row(0,0,1),...shape(0,0,3,corners,6,4)],6,4,[curve(2,1)])).toEqual(expected.map(pixels));
    }
  });

  test('corner regions may meet exactly without overlapping', () => {
    expect(render([...row(0,0,1),...shape(0,0,3,15,4,4)],4,4,[curve(2,1)])).toEqual(['0000','0330','0330','0000'].map(pixels));
  });

  test('overlapping top and bottom corner insets add together', () => {
    const cases = [
      [10, ['003333','003333','003333']],
      [5, ['333300','333300','333300']],
      [15, ['003300','003300','003300']],
    ] as const;
    for (const [corners, expected] of cases) {
      expect(render([...row(0,0,1),...shape(0,0,3,corners,6,3)],6,3,[curve(2,1)])).toEqual(expected.map(pixels));
    }
    expect(render([...row(0,0,1),...shape(0,0,3,8,6,1)],6,1,[curve(2,1)])).toEqual([pixels('003333')]);
  });

  test('combined insets consuming or exceeding the width emit no paint', () => {
    for (const corners of [12,3]) {
      const expected = corners === 12 ? ['000','030','333','333'] : ['333','333','030','000'];
      expect(render([...row(0,0,1),...shape(0,0,3,corners,3,4)],3,4,[curve(2,1)])).toEqual(expected.map(pixels));
    }
    expect(render([...row(0,0,1),...shape(0,0,3,8,1,4)],1,4,[curve(2,1)])).toEqual(['0','0','3','3'].map(pixels));
  });

});

describe('3. Glyphs', () => {
  test('glyph wire header, unsigned vertical delay, row IDs, LSB orientation and expiration', () => {
    expect(render([0x0001,0x0100,0x4002,0x0600],8,6,[],[Uint16Array.of(0x0201,0x0400,1,0)],[0b1010,0b0101])).toEqual([
      '00000000','00000000','00606000','00060600','00000000','00000000',
    ].map(pixels));
  });

  test('glyph transparency and priority across changing shape backgrounds', () => {
    const program = [...row(0,1,2),...glyph(0,0,5),...shape(0,0,2,0,4,1),...shape(4,0,8,0,4,1)];
    expect(render(program,8,1,[square],[bitmap(8,0,0)],[0b01010101])).toEqual([pixels('52528888')]);
  });

  test('overlapping glyphs compose by priority, including equal-color union', () => {
    const program = [...row(0,3,0),...glyph(0,0,7),...glyph(1,0,3),...glyph(2,0,7)];
    expect(render(program,8,1,[],[bitmap(4,0,0)],[0b0101])).toEqual([pixels('73737000')]);
  });

  test('maximum glyph width, height and offset; shared bitmap row reused', () => {
    const g = bitmap(24,24,...Array(24).fill(0));
    const rows = render([...row(0,1,0),...glyph(0,0,9)],24,49,[],[g],[0x800001]);
    expect(rows.slice(0,24)).toEqual(Array.from({length:24},()=>Array(24).fill(0)));
    expect(rows.slice(24,48)).toEqual(Array.from({length:24},()=>[9,...Array(22).fill(0),9]));
    expect(rows[48]).toEqual(Array(24).fill(0));
  });

  test('right and bottom viewport clipping; ignore bitmap bits beyond glyph width', () => {
    expect(render([...row(1,1,1),...glyph(4,0,9),...shape(6,0,4,0,5,5)],8,3,[square],[bitmap(2,0,0,0,0)],[0xffffff])).toEqual(['00000000','00009944','00009944'].map(pixels));
  });

  test('split high resource index bits, full 16-bit bitmap IDs and 11-bit coordinates', () => {
    const glyphs = Array.from({length:1024},()=>bitmap(1,0,0));
    glyphs[1023] = bitmap(2,0,65535);
    const masks = new Uint32Array(65536);
    masks[65535] = 3;
    const curves = Array.from({length:1024},()=>square);
    curves[1023] = curve(1);
    const iterator = decodeFrame(Uint16Array.of(...row(1024,1,1),...glyph(1900,1023,63),...shape(1902,1023,62,8,4,1)),curves,glyphs,masks,1920,1025);
    let y = 0;
    for (const words of iterator) {
      expect(y).toBeLessThan(1025);
      const expected = Array(1920).fill(0);
      if (y++ === 1024) expected.splice(1900,6,63,63,0,62,62,62);
      expect(decode(words,1920)).toEqual(expected);
    }
    expect(y).toBe(1025);
  });

  test('ROW count uses both high glyph-count bits', () => {
    const program = [...row(0,769,0)];
    for (let x=0;x<769;x++) program.push(...glyph(x,0,6));
    expect(render(program,770,1,[],[bitmap(1,0,0)],[1])).toEqual([[...Array(769).fill(6),0]]);
  });

});

describe('4. Input validation', () => {
  test('malformed Y-programs reject reserved bits, wrong counts, truncated instructions and descending rows', () => {
    const invalid = [
      [0], [0x2000,0], [0xc000,0], glyph(0,0,1),
      [...row(0,1,0)], [...row(0,0,1),0x8000,0],
      [...row(0,1,0),...shape(0,0,1,0,1,1)],
      [...row(0,0,0),...glyph(0,0,1)],
      [...row(1,0,0),...row(0,0,0)],
      [...row(0,1,0),0x4800,0],
      [...row(0,0,1),0x8000,0,0x0801,1],
    ];
    for (const program of invalid) expect(() => render(program,8,3,[square],[bitmap(1,0,0)],[1])).toThrow();
  });

  test('invalid referenced resources reject missing IDs, malformed headers and row counts', () => {
    const p = [...row(0,1,0),...glyph(0,0,1)];
    for (const glyphs of [[],[bitmap(0,0,0)],[bitmap(25,0,0)],[bitmap(1,25,0)],[bitmap(1,0)],[bitmap(1,0,1)],[Uint16Array.of(0x0200,0x0100,0)],[Uint16Array.of(0x0100,0x0101,0)]]) {
      expect(() => render(p,8,3,[],glyphs,[1])).toThrow();
    }
    const s = [...row(0,0,1),...shape(0,0,1,8,4,4)];
    for (const curves of [[],[Uint16Array.of(2,1)],[Uint16Array.of(1,0x8001)]]) {
      expect(() => render(s,8,4,curves)).toThrow();
    }
  });

});
