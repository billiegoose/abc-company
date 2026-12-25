import { createWasmDecoder, supportsWasmSimd } from "../src/wasm-decoder";
import { createWebGPUBackend } from '../src/webgpu-presenter';
import { createFramebufferPresenter } from '../src/presenter';
import { createDemoPattern } from '../src/demo-pattern';
import { decodeScanline } from '../src/scanline-decoder';

export async function compareBackends(progress: (message: string) => void = () => {}) {
  const width = 1920, height = 1080;
  const palette = Uint32Array.from({length:64}, (_, i) => (i % 16) * 256 + ((i * 7) % 16) * 16 + (i * 3) % 16);
  const pattern = createDemoPattern(width, height);
  const pixels = new Uint8Array(width * height);
  const rows = Array.from({length:height}, (_, y) => pixels.subarray(y * width, (y+1)*width));
  const views = rows.map(row => new DataView(row.buffer, row.byteOffset, row.byteLength));
  const cpuCanvas = new OffscreenCanvas(width, height);
  const cpu = createFramebufferPresenter(cpuCanvas, palette);
  const gl = cpuCanvas.getContext('webgl2')!;
  const gpuCanvas = new OffscreenCanvas(width, height);
  const gpu = await createWebGPUBackend(gpuCanvas, palette, pattern.programs, true);
  const errors: string[] = [];
  gpu.device.addEventListener('uncapturederror', e => errors.push(e.error.message));
  const decode = (frame:number) => {
    for(let y=0;y<height;y++) decodeScanline(pattern.program(y,frame), rows[y], views[y]);
  };
  const wasm = createWasmDecoder(width,height,pattern.programs);
  const decodeWasm = (frame:number) => wasm.decode(y => (Math.floor(y*1080/height)+frame*2)%pattern.programs.length);
  const simd = supportsWasmSimd() ? createWasmDecoder(width,height,pattern.programs,false,true) : undefined;
  const decodeSimd = (frame:number) => simd!.decode(y => (Math.floor(y*1080/height)+frame*2)%pattern.programs.length);
  const snapshot = () => {
    const raw = new Uint8Array(width*height*4);
    gl.readPixels(0,0,width,height,gl.RGBA,gl.UNSIGNED_BYTE,raw);
    const rgba = new Uint8Array(raw.length);
    for(let y=0;y<height;y++) rgba.set(raw.subarray((height-1-y)*width*4,(height-y)*width*4),y*width*4);
    return rgba;
  };
  progress("Verifying five frames against CPU reference…");
  for(const frame of [0,1,59,119,120]) {
    pixels.fill(255);
    decode(frame);
    if (pixels.some(index => index >= 64)) throw new Error('Incomplete scanline');
    cpu.upload(pixels); cpu.draw();
    gpu.draw(frame, false);
    const a = snapshot(), b = await gpu.readRGBA();
    wasm.pixels.fill(255);decodeWasm(frame);
    for(let i=0;i<pixels.length;i++) if(wasm.pixels[i]!==pixels[i]) throw new Error(`WASM index mismatch frame ${frame} pixel ${i}`);
    cpu.upload(wasm.pixels);cpu.draw();const cRGBA=snapshot();
    let simdRGBA: Uint8Array | undefined;
    if(simd) {
      simd.pixels.fill(255);decodeSimd(frame);
      for(let i=0;i<pixels.length;i++) if(simd.pixels[i]!==pixels[i]) throw new Error(`SIMD index mismatch frame ${frame} pixel ${i}`);
      cpu.upload(simd.pixels);cpu.draw();simdRGBA=snapshot();
    }
    for(let i=0;i<pixels.length;i++) {
      const rgb = palette[pixels[i]];
      const expected = [((rgb >>> 8) & 15)*17, ((rgb >>> 4) & 15)*17, (rgb & 15)*17, 255];
      for(let c=0;c<4;c++) {
        const j=i*4+c;
        if(a[j]!==expected[c] || b[j]!==expected[c] || cRGBA[j]!==expected[c] || (simdRGBA && simdRGBA[j]!==expected[c])) {
          const incompleteRows: string[] = [];
          let missing = 0;
          for (let y=0;y<height;y++) {
            let first=-1, last=-1, count=0;
            for(let x=0;x<width;x++) if(b[(y*width+x)*4+3]!==255) {if(first<0)first=x;last=x;count++;}
            if(count) {missing+=count;incompleteRows.push(`${y}:${first}-${last} (${count})`);}
          }
          throw new Error(`RGBA mismatch frame ${frame} pixel (${i%width},${Math.floor(i/width)}) channel ${c}: WebGL ${a[j]}, WebGPU ${b[j]}, WASM ${cRGBA[j]}, SIMD ${simdRGBA?.[j]}, expected ${expected[c]}; nonopaque pixels ${missing} across ${incompleteRows.length} rows; first affected rows: ${incompleteRows.slice(0,16).join(', ')}`);
        }
      }
    }
  }
  const cpuFrame = async (frame:number) => { decode(frame);cpu.upload(pixels);cpu.draw();gl.finish(); };
  const gpuFrame = async (frame:number) => {gpu.draw(frame, false);await gpu.device.queue.onSubmittedWorkDone();};
  const wasmFrame = async (frame:number) => {decodeWasm(frame);cpu.upload(wasm.pixels);cpu.draw();gl.finish();};
  const frames = [cpuFrame,gpuFrame,wasmFrame];
  if(simd) frames.push(async frame=>{decodeSimd(frame);cpu.upload(simd.pixels);cpu.draw();gl.finish();});
  const order = (start:number) => frames.map((_,i)=>(start+i)%frames.length);
  for(let i=0;i<15;i++) for(const frame of frames) await frame(i);
  const stats=(a:number[])=>{const s=[...a].sort((a,b)=>a-b);return s.length?{median:s[Math.floor(s.length/2)],p90:s[Math.ceil(s.length*.9)-1],samples:s.length}:null;};
  const yieldUI = () => new Promise<void>(resolve => setTimeout(resolve,0));
  const times = frames.map(()=>[] as number[]);
  progress('Measuring completed-frame latency…');
  for(let i=0;i<30;i++) {
    for(const v of order(i)) {
      const start=performance.now();
      await frames[v](i);
      times[v].push(performance.now()-start);
    }
    await yieldUI();
  }
  const passResults = {} as Record<string, unknown>;
  for(const kind of ['compute','render'] as const) {
    progress(`Measuring batched GPU ${kind}…`);
    const count = kind === 'compute' ? 100 : 30;
    await gpu.benchmarkPass(kind, count);
    const completed:number[] = [], timestamps:number[] = [];
    for(let i=0;i<7;i++) {
      const result=await gpu.benchmarkPass(kind,count);
      completed.push(result.completedMs);
      if(result.timestampMs!==null)timestamps.push(result.timestampMs);
      await yieldUI();
    }
    passResults[kind]={batchSize:count,completed:stats(completed),timestamp:stats(timestamps),invalidOrUnavailableTimestamps:7-timestamps.length};
  }
  progress('Measuring uncapped batch throughput…');
  const throughput = frames.map(()=>[] as number[]);
  for(let sample=0;sample<7;sample++) {
    for(const v of order(sample)) {
      const start=performance.now();
      for(let i=0;i<30;i++) {
        if(v===0){decode(i);cpu.upload(pixels);cpu.draw();}
        else if(v===1)gpu.draw(i,false);
        else if(v===2){decodeWasm(i);cpu.upload(wasm.pixels);cpu.draw();}
        else {decodeSimd(i);cpu.upload(simd!.pixels);cpu.draw();}
      }
      if(v!==1)gl.finish();else await gpu.device.queue.onSubmittedWorkDone();
      throughput[v].push(30*1000/(performance.now()-start));
    }
    await yieldUI();
  }
  if(errors.length)throw new Error(errors.join('\n'));
  const info=gpu.adapterInfo;
  const result={variant:"byte-aligned-fused-rgba",verifiedFrames:5,adapter:{vendor:info.vendor,architecture:info.architecture,device:info.device,description:info.description},webglRenderer:gl.getParameter(gl.getExtension('WEBGL_debug_renderer_info')?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER),webglCompleted:stats(times[0]),webgpuCompleted:stats(times[1]),wasmCompleted:stats(times[2]),wasmSimdCompleted:simd?stats(times[3]):null,gpuPasses:passResults,webglBatchFPS:stats(throughput[0]),webgpuBatchFPS:stats(throughput[1]),wasmBatchFPS:stats(throughput[2]),wasmSimdBatchFPS:simd?stats(throughput[3]):null,programBytes:pattern.programs.reduce((n,p)=>n+p.byteLength,0)};
  gpu.device.destroy();return result;
}
