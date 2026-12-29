import {createSpriteFrame} from '../src/sprite-frame';
import {createChristmasFrame} from '../src/christmas-frame';
import {decodeFrame} from '../src/frame-decoder';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
import {createWasmDecoder} from '../src/wasm-decoder';
import {decodeScanline} from '../src/scanline-decoder';

export async function compareFrameDecoders(progress:(message:string)=>void=()=>{}, workload:"christmas"|"sprites"="christmas") {
  const width=1920,height=1080,warmup=30,frames=100;
  const scene=workload==="sprites"?createSpriteFrame(width,height):createChristmasFrame(width,height),wasm=createWasmFrameDecoder(width,height);
  const simd=createWasmDecoder(width,height,wasm.decode(scene.encode(0)),true);
  const pixels=new Uint8Array(width*height);
  const pixelRows=Array.from({length:height},(_,y)=>pixels.subarray(y*width,(y+1)*width));
  const views=pixelRows.map(row=>new DataView(row.buffer,row.byteOffset,row.byteLength));
  const identity=(y:number)=>y;
  const samples=()=>({frame:[] as number[],scanline:[] as number[],combined:[] as number[],includingEncode:[] as number[]});
  const times=[samples(),samples()];
  const encodeTimes:number[]=[];
  let words=0,verifiedPixels=0;
  for(let i=0;i<warmup+frames;i++) {
    if(i%5===0){progress(`Combined decoder benchmark: ${i}/${warmup+frames}`);await new Promise<void>(resolve=>setTimeout(resolve,0));}
    const start=performance.now(),f=scene.encode(i),encodeMs=performance.now()-start;
    if(i>=warmup)encodeTimes.push(encodeMs);
    const rows:Uint32Array[][]=[];
    for(let k=0;k<2;k++){
      const j=(i+k)%2,t=performance.now();
      rows[j]=j?wasm.decode(f):Array.from(decodeFrame(f.program,f.curves,f.glyphs,f.bitmapRowIds,f.bitmapRows,width,height));
      const mid=performance.now();
      if(j){simd.updatePrograms(rows[j]);simd.decode(identity);}
      else for(let y=0;y<height;y++)decodeScanline(rows[j][y],pixelRows[y],views[y]);
      const end=performance.now();
      if(i>=warmup){times[j].frame.push(mid-t);times[j].scanline.push(end-mid);times[j].combined.push(end-t);times[j].includingEncode.push(encodeMs+end-t);}
    }
    for(let y=0;y<height;y++){
      const a=rows[0][y],b=rows[1][y];
      if(a.length!==b.length)throw Error(`Length mismatch: frame ${i}, row ${y}`);
      for(let j=0;j<a.length;j++)if(a[j]!==b[j])throw Error(`Word mismatch: frame ${i}, row ${y}, word ${j}`);
      words+=a.length;
    }
    for(let p=0;p<pixels.length;p++)if(pixels[p]!==simd.pixels[p])throw Error(`Pixel mismatch: frame ${i}, pixel ${p}`);
    verifiedPixels+=pixels.length;
  }
  const stats=(samples:number[])=>{samples.sort((a,b)=>a-b);const medianMs=(samples[49]+samples[50])/2,meanMs=samples.reduce((a,b)=>a+b,0)/samples.length;return {meanMs,medianMs,p90Ms:samples[89],decoderFPS:1000/medianMs,meanThroughputFPS:1000/meanMs};};
  const summarize=(t:ReturnType<typeof samples>)=>({frame:stats(t.frame),scanline:stats(t.scanline),combined:stats(t.combined),includingEncode:stats(t.includingEncode)});
  const javascript=summarize(times[0]),webassembly=summarize(times[1]);
  return {benchmark:workload==='sprites'?'Sprites Y-to-indexed-pixel decoding':'Christmas Y-to-indexed-pixel decoding',width,height,warmup,frames,userAgent:navigator.userAgent,hardwareConcurrency:navigator.hardwareConcurrency,verifiedFrames:warmup+frames,verifiedWords:words,verifiedPixels,encode:stats(encodeTimes),javascript,webassembly,medianSpeedup:javascript.combined.medianMs/webassembly.combined.medianMs};
}
