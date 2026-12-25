import { decoderBytes } from './wasm-binary';
import { decoderBytes as simdBytes } from './wasm-simd-binary';
export const supportsWasmSimd = () => WebAssembly.validate(simdBytes);

type DecoderExports = { memory: WebAssembly.Memory; __heap_base: WebAssembly.Global; decode_frame: (words:number, offsets:number, rows:number, pixels:number, width:number, height:number)=>void };
const modules = new Map<boolean, WebAssembly.Module>();

/** Valid complete scanlines only, matching the JS decoder contract. */
export function createWasmDecoder(width:number, height:number, programs:readonly Uint32Array[], dynamic = false, simd = false) {
  let module = modules.get(simd);
  if (!module) { module = new WebAssembly.Module(simd ? simdBytes : decoderBytes); modules.set(simd,module); }
  const exports = new WebAssembly.Instance(module).exports as unknown as DecoderExports;
  const {memory, decode_frame} = exports;
  const capacity = dynamic ? Math.max(width*height, programs.reduce((n,p)=>n+p.length,0)) : programs.reduce((n,p)=>n+p.length,0);
  const rowCapacity = dynamic ? height : programs.length;
  const wordsPtr = (Number(exports.__heap_base.value)+3)&~3;
  const offsetsPtr = wordsPtr+capacity*4;
  const rowsPtr = offsetsPtr+(rowCapacity+1)*4;
  const pixelsPtr = rowsPtr+height*4;
  const end = pixelsPtr+width*height;
  if(end>memory.buffer.byteLength) memory.grow(Math.ceil((end-memory.buffer.byteLength)/65536));
  const words = new Uint32Array(memory.buffer,wordsPtr,capacity);
  const offsets = new Uint32Array(memory.buffer,offsetsPtr,rowCapacity+1);
  const rows = new Uint32Array(memory.buffer,rowsPtr,height);
  const pixels = new Uint8Array(memory.buffer,pixelsPtr,width*height);
  let programCount = 0;
  function updatePrograms(next:readonly Uint32Array[]) {
    if(next.length>rowCapacity || next.length===0 || next.reduce((n,p)=>n+p.length,0)>capacity) throw new Error('WASM program capacity exceeded');
    let at=0;
    for(let i=0;i<next.length;i++) {offsets[i]=at;words.set(next[i],at);at+=next[i].length;}
    offsets[next.length]=at;programCount=next.length;
  }
  updatePrograms(programs);
  return {pixels, updatePrograms, decode(rowId:(y:number)=>number) {
    for(let y=0;y<height;y++) {const id=rowId(y);if(!Number.isInteger(id)||id<0||id>=programCount)throw new Error('Invalid WASM row ID');rows[y]=id;}
    decode_frame(wordsPtr,offsetsPtr,rowsPtr,pixelsPtr,width,height);
  }};
}
