import { frameDecoderBytes } from './wasm-frame-binary';

type Frame = {program:Uint16Array;curves:readonly Uint16Array[];glyphs:Uint32Array;bitmapRowIds:Uint16Array;bitmapRows:Uint32Array};
type Exports = {memory:WebAssembly.Memory;decode:(...args:number[])=>number};
let module:WebAssembly.Module|undefined;
export function createWasmFrameDecoder(width:number,height:number) {
  if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||width>2047||height>2048)throw Error('Unsupported frame dimensions');
  module ??= new WebAssembly.Module(frameDecoderBytes);
  const {memory,decode}=new WebAssembly.Instance(module).exports as unknown as Exports;
  return {decode(frame:Frame):Uint32Array[] {
    let at=16;
    const alloc=(bytes:number)=>{const p=at;at=(at+bytes+3)&~3;return p;};
    const program=alloc(frame.program.byteLength),curves=alloc(frame.curves.length*4);
    const curvePtrs=frame.curves.map(c=>alloc(c.byteLength));
    const glyphs=alloc(frame.glyphs.byteLength),ids=alloc(frame.bitmapRowIds.byteLength),dict=alloc(frame.bitmapRows.byteLength);
    const capacity=Math.ceil(frame.program.length/2);
    const scratch=alloc(25088+capacity*4),records=alloc(capacity*80),offsets=alloc((height+1)*4);
    const aggregatePool=alloc(capacity*40);
    const output=alloc(width*height*8);
    if(at>memory.buffer.byteLength)memory.grow(Math.ceil((at-memory.buffer.byteLength)/65536));
    const buffer=memory.buffer;
    new Uint16Array(buffer,program,frame.program.length).set(frame.program);
    new Uint32Array(buffer,curves,curvePtrs.length).set(curvePtrs);
    frame.curves.forEach((c,i)=>new Uint16Array(buffer,curvePtrs[i],c.length).set(c));
    new Uint32Array(buffer,glyphs,frame.glyphs.length).set(frame.glyphs);
    new Uint16Array(buffer,ids,frame.bitmapRowIds.length).set(frame.bitmapRowIds);
    new Uint32Array(buffer,dict,frame.bitmapRows.length).set(frame.bitmapRows);
    decode(program,program+frame.program.byteLength,curves,glyphs,ids,dict,width,height,scratch,records,output,at,offsets,aggregatePool);
    const directory=new Uint32Array(buffer,offsets,height+1);
    // Borrowed views remain valid until the next decode on this instance.
    return Array.from({length:height},(_,y)=>new Uint32Array(buffer,output+directory[y]*4,directory[y+1]-directory[y]));
  }};
}
