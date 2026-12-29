import {loadSceneFrame} from '../../raster-engine-neo/src/scene-frame.ts';
import {createWasmFrameDecoder} from '../../raster-engine-neo/src/wasm-frame-decoder.ts';
import {createWasmDecoder,supportsWasmSimd} from '../../raster-engine-neo/src/wasm-decoder.ts';
import {decodeScanline} from '../../raster-engine-neo/src/scanline-decoder.ts';
export const hex=(word,digits)=>word.toString(16).padStart(digits,'0').toUpperCase();
export function inspectY(program){
  const instructions=[];let y=0;
  for(let pc=0;pc<program.length;){
    const a=program[pc],b=program[pc+1],op=a>>>14;
    const id=((b>>>14)<<8)|(b&255),color=(b>>>8)&63;
    let name,detail,size=2;
    if(op===0){y=a&2047;name='ROW';detail=`y=${y} · ${((a>>>3)&768)|(b>>>8)} glyphs · ${b&255} shapes`;}
    else if(op===1){name='GLYPH';detail=`x=${a&2047} · glyph ${id} · layer ${color}`;}
    else if(op===2){size=4;name='SHAPE';const c=program[pc+2];detail=`x=${a&2047} · ${c&2047} × ${program[pc+3]&2047} · curve ${id} · corners ${['TL','TR','BL','BR'].filter((_,i)=>c&(0x8000>>>i)).join('/')||'none'} · layer ${color}`;}
    else throw Error('Reserved Y opcode');
    instructions.push({pc,y,op:name,detail,raw:Array.from(program.subarray(pc,pc+size),v=>hex(v,4)).join(' ')});pc+=size;
  }
  return instructions;
}
export function inspectX(program){
  let x=0,fg=0,bg=0;
  return Array.from(program,(word,pc)=>{
    const opcode=word>>>30;let op,detail,length=0,layers=[];
    if(opcode===0){op='LITERAL';length=4;layers=[0,8,16,24].map(shift=>(word>>>shift)&255);detail=layers.join(', ');}
    else if(opcode===1){op='RUN';length=(word>>>8)&65535;layers=[word&255];detail=`${length} pixels · layer ${layers[0]}`;}
    else if(opcode===2){op='SET_COLORS';fg=(word>>>8)&255;bg=word&255;layers=[fg,bg];detail=`foreground ${fg} · background ${bg}`;}
    else {op='MASK';length=(word>>>24)&63;layers=[fg,bg];detail=`${length} pixels · ${Array.from({length},(_,i)=>(word>>>i)&1).join('')}`;}
    const result={pc,x,op,detail,length,layers,raw:hex(word,8)};x+=length;return result;
  });
}
export function renderNeo(data){
  const frame=loadSceneFrame(data),{width,height}=frame;
  const programs=createWasmFrameDecoder(width,height).decode(frame);
  let pixels;
  if(supportsWasmSimd()){
    const decoder=createWasmDecoder(width,height,programs);decoder.decode(y=>y);pixels=decoder.pixels;
  }else{
    pixels=new Uint8Array(width*height);
    programs.forEach((p,y)=>decodeScanline(p,pixels.subarray(y*width,(y+1)*width),new DataView(pixels.buffer,y*width,width)));
  }
  const palette=Array.from(frame.palette,v=>'#'+hex(((v>>>8)&15)*17,2)+hex(((v>>>4)&15)*17,2)+hex((v&15)*17,2));
  const program=inspectY(frame.program),edits=new Uint32Array(height);
  for(const ins of program)edits[ins.y]++;
  return {width,height,frame,program,programs,pixels,palette,edits};
}
