import {test, expect} from 'bun:test';
import {decodeFont} from '../../font/src/rfv2';
import {layoutText, scalars} from '../../font/src/text-layout';

const oracle = `import json,sys
from pathlib import Path
sys.path.insert(0,str(Path('../raster-engine').resolve()))
from fpga.font_v2 import load_font, SCENE_FONT_METRICS, DEFAULT_FONT
from fpga.demand import visual_lines,line_glyphs
out=[]
for name,metrics in SCENE_FONT_METRICS.items():
 f=load_font(DEFAULT_FONT.parent/name)
 cases=[]
 for raw in [b'',b'\\n\\n',b'AVATAR To Wa',b'A\\nB\\n',b'A\\x00B\\tC',bytes([239,187,191,65,255,194,66,240,159,152,128]),'héllo ┌─┐ 世界'.encode(),bytes(range(256))]:
  points=tuple(map(ord,raw.decode('utf-8',errors='ignore')))
  for w in [0,1,5,16,32,64,120,1920]:
   cases.append([list(raw),w,[[extent,line_glyphs(points[a:b],extent,f)] for a,b,extent in visual_lines(points,w,f)]])
 out.append(dict(name=name,lineHeight=f.line_height,spacing=f.spacing,rows=f.rows,widths=[(d>>26)&31 for d in f.metadata],mapping=list(f.mapping.items()),advances=[[f.advance(a,b,f.spacing) for b in range(len(f.metadata))] for a in range(len(f.metadata))],cases=cases))
print(json.dumps(out))`;

test('RFV2 decoding and layout agree with Python for all shipped fonts',async()=>{
 const result=Bun.spawnSync(['python3','-c',oracle]);
 expect(result.exitCode).toBe(0);
 const fonts=JSON.parse(result.stdout.toString());
 expect(fonts.length).toBe(3);
 for(const ref of fonts){
  const bytes=new Uint8Array(await Bun.file('../raster-engine/fonts/'+ref.name).arrayBuffer());
  const font=decodeFont(bytes,ref.lineHeight);
  expect(font.spacing).toBe(ref.spacing);
  expect(font.glyphCount).toBe(ref.rows.length);
  for(let i=0;i<font.glyphCount;i++){
   expect(font.rows(i)).toEqual(ref.rows[i]);
   expect(font.width(i)).toBe(ref.widths[i]);
   expect(Array.from({length:font.glyphCount},(_,j)=>font.advance(i,j))).toEqual(ref.advances[i]);
  }
  for(const [cp,id] of ref.mapping) expect(font.glyph(cp)).toBe(id);
  for(const [raw,w,expected] of ref.cases){
   const layout=layoutText(Uint8Array.from(raw),font,w);
   expect(layout.lines.map(l=>[l.width,l.glyphs.map(g=>[g.id,g.x,g.width])])).toEqual(expected);
  }
  bytes[0]^=1;
  expect(()=>decodeFont(bytes,ref.lineHeight)).toThrow();
 }
});

test('UTF-8 byte positions survive malformed input',()=>{
 expect([...scalars(Uint8Array.of(65,255,195,169,240,159,152,128,194,66))]).toEqual([
  {codepoint:65,start:0,end:1},{codepoint:233,start:2,end:4},{codepoint:128512,start:4,end:8},{codepoint:66,start:9,end:10}
 ]);
});

test('empty and trailing lines retain their height and byte ranges',async()=>{
 const font=decodeFont(new Uint8Array(await Bun.file('../raster-engine/fonts/Anana-Regular-v2.bin').arrayBuffer()));
 for(const [text,ranges] of [
  ['',[[0,0]]],
  ['\n',[[0,0],[1,1]]],
  ['\n\n',[[0,0],[1,1],[2,2]]],
  ['é\n\n',[[0,2],[3,3],[4,4]]],
  ['A\nB\n',[[0,1],[2,3],[4,4]]],
 ] as const){
  const layout=layoutText(text,font);
  expect(layout.lines.map(l=>[l.start,l.end])).toEqual(ranges.map(r=>[...r]));
  expect(layout.height).toBe(ranges.length*font.lineHeight);
  expect(layout.lines.at(-1)?.glyphs).toEqual([]);
  expect(layout.lines.at(-1)?.width).toBe(0);
 }
});
