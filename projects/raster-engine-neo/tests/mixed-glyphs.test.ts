import {test,expect} from 'bun:test';
import {decodeFrame} from '../src/frame-decoder';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
import {decodeScanline} from '../src/scanline-decoder';
import {createWasmDecoder} from '../src/wasm-decoder';

test('mixed glyph priorities, transparency, clipping and expiration match independent pixel oracle',()=>{
  const width=67,height=12,wasm=createWasmFrameDecoder(width,height);
  let seed=123456789;
  const random=(n:number)=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n;};
  for(let trial=0;trial<150;trial++){
    const program:number[]=[],glyphs:number[]=[],ids:number[]=[],dict:number[]=[];
    const expected=new Uint8Array(width*height);
    const paint=(x:number,y:number,c:number)=>{if(x<width&&y<height){const p=y*width+x;expected[p]=Math.max(expected[p],c);}};
    for(let y=0;y<height;y++){
      const g=trial===0?3:random(9),s=random(5);
      program.push(y,(g<<8)|s);
      for(let j=0;j<g;j++){
        const x=trial===0?j:random(width+4),w=trial===0?32:1+random(32),h=1+random(6),c=trial===0?j*30+1:random(64),id=glyphs.length;
        glyphs.push(((h&31)<<24)|((w&31)<<16)|ids.length);
        program.push(0x4000|x,((id&768)<<6)|(c<<8)|(id&255));
        for(let r=0;r<h;r++){
          const bits=random(0x100000000);ids.push(dict.length*2);dict.push(bits);
          for(let p=0;p<w;p++)if((bits>>>p)&1)paint(x+p,y+r,c);
        }
      }
      for(let j=0;j<s;j++){
        const x=random(width+4),w=1+random(40),h=1+random(6),c=random(64);
        program.push(0x8000|x,c<<8,w,h);
        for(let r=0;r<h;r++)for(let p=0;p<w;p++)paint(x+p,y+r,c);
      }
    }
    const f={program:Uint16Array.from(program),curves:[Uint16Array.of(0)],glyphs:Uint32Array.from(glyphs),bitmapRowIds:Uint16Array.from(ids),bitmapRows:Uint32Array.from(dict)};
    const js=Array.from(decodeFrame(f.program,f.curves,f.glyphs,f.bitmapRowIds,f.bitmapRows,width,height)),ws=wasm.decode(f);
    for(let y=0;y<height;y++){
      expect(ws[y]).toEqual(js[y]);
      let length=0;for(const word of ws[y]){const op=word>>>30;length+=op===0?4:op===1?(word>>>8)&65535:op===3?(word>>>24)&63:0;}
      expect(length).toBe(width);
      const pixels=new Uint8Array(width).fill(255);decodeScanline(js[y],pixels,new DataView(pixels.buffer));
      expect(pixels).toEqual(expected.subarray(y*width,(y+1)*width));
    }
    const simd=createWasmDecoder(width,height,ws);simd.decode(y=>y);expect(simd.pixels).toEqual(expected);
  }
});
