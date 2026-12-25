import {expect,test} from 'bun:test';
import {createChristmasScene,christmasPalette} from '../src/christmas';
import {decodeScanline} from '../src/scanline-decoder';
test('Christmas frames cover every pixel and animate independently',()=>{
  expect(christmasPalette.length).toBe(64);
  for(const [width,height] of [[17,13],[480,270],[1920,1080]]){
    const scene=createChristmasScene(width,height);
    const decode=(frame:number)=>{
      const pixels=new Uint8Array(width*height).fill(255);
      scene.update(frame).forEach((program,y)=>{
        expect(program.every(w=>(w>>>30)===1)).toBe(true);
        expect(program.reduce((n,w)=>n+((w>>>8)&65535),0)).toBe(width);
        const row=pixels.subarray(y*width,(y+1)*width);
        decodeScanline(program,row,new DataView(row.buffer,row.byteOffset,row.byteLength));
      });
      expect(pixels.every(v=>v<64)).toBe(true);
      return pixels;
    };
    const first=decode(0),later=decode(90);
    const half=decode(0.5);
    expect(decode(0.5)).toEqual(half);
    expect(decode(0)).toEqual(first);
    if(width>=480)expect(later.some((v,i)=>v!==first[i])).toBe(true);
  }
});
