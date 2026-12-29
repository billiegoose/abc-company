import {createChristmasFrame} from '../src/christmas-frame';
import {decodeFrame} from '../src/frame-decoder';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';

export async function compareFrameDecoders(progress:(message:string)=>void=()=>{}) {
  const width=1920,height=1080,warmup=30,frames=100;
  const scene=createChristmasFrame(width,height),wasm=createWasmFrameDecoder(width,height);
  const times=[[],[]] as number[][];
  const encodeTimes:number[]=[];
  let words=0;
  for(let i=0;i<warmup+frames;i++) {
    if(i%5===0){progress(`Frame decoder benchmark: ${i}/${warmup+frames}`);await new Promise<void>(resolve=>setTimeout(resolve,0));}
    const start=performance.now(),f=scene.encode(i);
    if(i>=warmup)encodeTimes.push(performance.now()-start);
    const rows:Uint32Array[][]=[];
    for(let k=0;k<2;k++){
      const j=(i+k)%2,t=performance.now();
      rows[j]=j?wasm.decode(f):Array.from(decodeFrame(f.program,f.curves,f.glyphs,f.bitmapRowIds,f.bitmapRows,width,height));
      if(i>=warmup)times[j].push(performance.now()-t);
    }
    for(let y=0;y<height;y++){
      const a=rows[0][y],b=rows[1][y];
      if(a.length!==b.length)throw Error(`Length mismatch: frame ${i}, row ${y}`);
      for(let j=0;j<a.length;j++)if(a[j]!==b[j])throw Error(`Word mismatch: frame ${i}, row ${y}, word ${j}`);
      words+=a.length;
    }
  }
  const stats=(samples:number[])=>{samples.sort((a,b)=>a-b);const medianMs=(samples[49]+samples[50])/2;return {meanMs:samples.reduce((a,b)=>a+b,0)/samples.length,medianMs,p90Ms:samples[89],decoderFPS:1000/medianMs};};
  const javascript=stats(times[0]),webassembly=stats(times[1]);
  return {benchmark:'Christmas Y-to-X frame decoding',width,height,warmup,frames,userAgent:navigator.userAgent,hardwareConcurrency:navigator.hardwareConcurrency,verifiedFrames:warmup+frames,verifiedWords:words,encode:stats(encodeTimes),javascript,webassembly,medianSpeedup:javascript.medianMs/webassembly.medianMs};
}
