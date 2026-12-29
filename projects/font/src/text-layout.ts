import type { Font } from './rfv2';

export type Glyph = Readonly<{ id: number; x: number; width: number; start: number; end: number }>;
export type Line = Readonly<{ start: number; end: number; width: number; glyphs: readonly Glyph[] }>;
export type TextLayout = Readonly<{ width: number; height: number; lineHeight: number; lines: readonly Line[] }>;

/** Decode valid UTF-8 scalars, preserving byte offsets and skipping malformed bytes. */
export function* scalars(bytes: Uint8Array) {
  for (let i=0; i<bytes.length;) {
    const start=i, a=bytes[i++];
    if (a<128) { yield {codepoint:a,start,end:i}; continue; }
    const n=a>=0xc2&&a<=0xdf?2:a>=0xe0&&a<=0xef?3:a>=0xf0&&a<=0xf4?4:0;
    if (!n || start+n>bytes.length) continue;
    let cp=a&((1<<(7-n))-1), valid=true;
    for(let j=1;j<n;j++) { const b=bytes[start+j]; if ((b&192)!==128) {valid=false;break;} cp=(cp<<6)|(b&63); }
    if (!valid || cp<[0,0,128,2048,65536][n] || (cp>=0xd800&&cp<=0xdfff) || cp>0x10ffff) continue;
    i=start+n; yield {codepoint:cp,start,end:i};
  }
}

/** RFV2 whole-glyph wrapping, two-glyph kerning history, byte-based ranges. */
export function layoutText(text: string | Uint8Array, font: Font, maxWidth = Infinity): TextLayout {
  if (!(maxWidth>=0) || (maxWidth!==Infinity&&!Number.isInteger(maxWidth))) throw new RangeError('Invalid text width');
  const bytes=typeof text==='string'?new TextEncoder().encode(text):text;
  const lines: Line[]=[];
  let first=0, right=0, glyphs: Glyph[]=[];
  const emit=(end:number,width=right) => {
    lines.push(Object.freeze({start:first,end,width,glyphs:Object.freeze(glyphs.filter(g=>g.x<width))}));
    glyphs=[]; right=0;
  };
  for(const {codepoint,start,end} of scalars(bytes)) {
    if(codepoint===10) {emit(start);first=end;continue;}
    if(codepoint<32) continue;
    const id=font.glyph(codepoint), width=font.width(id);
    let x=glyphs.length?Math.max(...glyphs.slice(-2).map(g=>g.x+font.advance(g.id,id))):0;
    if(x+width>maxWidth) {
      if(glyphs.length) {emit(start);first=start;}
      if(width>maxWidth) {emit(start,0);first=end;continue;}
      x=0;
    }
    if(x<0) throw new Error('RFV2 placement moves before the visual line origin');
    glyphs.push(Object.freeze({id,x,width,start,end})); right=Math.max(right,x+width);
  }
  // Even an empty document or a trailing LF has a caret-bearing line.
  emit(bytes.length);
  return Object.freeze({width:lines.reduce((w,l)=>Math.max(w,l.width),0),height:lines.length*font.lineHeight,lineHeight:font.lineHeight,lines:Object.freeze(lines)});
}

export function measureText(text: string | Uint8Array,font: Font,maxWidth=Infinity) {
  const {width,height}=layoutText(text,font,maxWidth);
  return Object.freeze({width,height});
}
