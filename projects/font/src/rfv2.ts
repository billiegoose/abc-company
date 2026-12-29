/** Immutable RFV2 bitmap font, decoded independently of the rendering backend. */
export type Font = Readonly<{
  lineHeight: number;
  spacing: number;
  glyphCount: number;
  glyph(codepoint: number): number;
  width(glyph: number): number;
  rows(glyph: number): readonly number[];
  advance(left: number, right: number): number;
}>;

export function decodeFont(bytes: Uint8Array, lineHeight = 32): Font {
  const check = (ok: unknown) => { if (!ok) throw new Error('Invalid RFV2 font'); };
  check(bytes.length === 4256 && Number.isInteger(lineHeight) && lineHeight >= 1 && lineHeight <= 32);
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const words = Array.from({ length: 1064 }, (_, i) => view.getUint32(i * 4, true));
  check(words[0] === 0x32564652 && words[1] === 2 && words[2] === 160 && words[3] === 1024 && (words.reduce((a,b) => a+b,0) >>> 0) === 0);
  const [used, meta, crop, rows, kern, patterns, glyphs, crops, rowBytes, patternCount, spacing, pages] = words.slice(4,16);
  const limit = used / 4;
  check(used >= 512 && used <= 4096 && used % 4 === 0 && glyphs >= 1 && glyphs <= 256 && meta + glyphs <= limit && crops >= 1 && crops <= 32 && crop + Math.ceil(crops/2) <= limit && rowBytes <= 2048 && rows < limit && rows + Math.ceil(rowBytes/4) <= limit && kern + 128 <= limit && patternCount >= 1 && patternCount <= 512 && patterns + patternCount <= limit && spacing <= 31 && pages >= 1 && pages <= 8 && words.slice(17,24).every(x => x === 0));
  const payload = words.slice(40), descriptors = payload.slice(meta,meta+glyphs);
  const bitmaps = descriptors.map(d => {
    const ci = (d >>> 11) & 31;
    check(ci < crops && ((d >>> 26) & 31) <= 21);
    const c = (payload[crop + (ci >>> 1)] >>> (16 * (ci & 1))) & 65535;
    const top = c & 31, height = (c >>> 5) & 63, mirror = !!(c & 2048), base = d & 2047;
    check(!(c >>> 12) && top+height <= 32 && base+(mirror ? Math.ceil(height/2) : height) <= rowBytes);
    const bitmap = Array<number>(32).fill(0);
    for (let y=0; y<height; y++) {
      const offset = base+(mirror ? Math.min(y,height-1-y) : y);
      const id = ((payload[rows+(offset>>>2)] >>> (8*(offset&3))) & 255) + (d>>>31)*256;
      check(id < patternCount);
      bitmap[top+y] = payload[patterns+id] & 0x1fffff;
    }
    check(bitmap.slice(lineHeight).every(x => x === 0));
    return Object.freeze(bitmap);
  });
  const mapping = new Map<number,number>(), prefixes = new Set<number>();
  for (let page=0; page<8; page++) {
    const a=words[24+2*page], b=words[25+2*page];
    if (page>=pages) { check(!(a||b)); continue; }
    const prefix=a&65535, base=(a>>>16)&1023, overlay=(a>>>26)&1, first=b&255, count=(b>>>8)&511;
    check(!(a>>>27) && prefix<=0x10ff && !prefixes.has(prefix) && base+(overlay?256:64)<=limit && !(b>>>17) && first>0 && count>=1 && count<=255 && first+count<=glyphs);
    prefixes.add(prefix);
    for (let low=0; low<256; low++) {
      const local=(overlay ? payload[base+low]>>>21 : payload[base+(low>>>2)]>>>(8*(low&3)))&255;
      if (local<count) mapping.set(prefix*256+low,first+local);
    }
  }
  return Object.freeze({lineHeight, spacing, glyphCount:glyphs,
    glyph: (cp:number) => mapping.get(cp) ?? 0,
    width: (id:number) => (descriptors[id]>>>26)&31,
    rows: (id:number) => bitmaps[id],
    advance: (left:number,right:number) => {
      const a=descriptors[left], b=descriptors[right], i=((a>>>16)&31)*32+((b>>>21)&31);
      return ((a>>>26)&31)+spacing-((payload[kern+(i>>>3)]>>>(4*(i&7)))&15);
    }
  });
}
