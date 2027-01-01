import {expect,test} from 'bun:test';
import {validateFrame,type Frame} from '../src/frame-validator';
import {decodeFrame} from '../src/frame-decoder';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';

const empty:Frame={program:new Uint16Array(),curves:[],glyphs:new Uint32Array(),bitmapRowIds:new Uint16Array(),bitmapRows:new Uint32Array()};
const wasm=createWasmFrameDecoder(8,3);
function reject(frame:Frame){
  expect(()=>validateFrame(frame,8,3)).toThrow();
  expect(()=>Array.from(decodeFrame(frame.program,frame.curves,frame.glyphs,frame.bitmapRowIds,frame.bitmapRows,8,3))).toThrow();
  expect(()=>wasm.decode(frame)).toThrow();
}
test('both decoders reject malformed instructions even outside the viewport',()=>{
  for(const words of [[10,1],[10,0,0xc000],[10,0,9,0],[0,1,0x8000,0,1,0xf801],[0,1,0x8000,0,0x0801,1]]){
    reject({...empty,curves:[Uint16Array.of(0)],program:Uint16Array.from(words)});
  }
});
test('all resource tables enforce their wire-format capacities',()=>{
  reject({...empty,curves:Array.from({length:1025},()=>Uint16Array.of(0))});
  reject({...empty,glyphs:new Uint32Array(1025)});
  reject({...empty,bitmapRowIds:new Uint16Array(65537)});
  reject({...empty,bitmapRows:new Uint32Array(32769)});
});
test('malformed unused resources are rejected before decoding',()=>{
  reject({...empty,curves:[Uint16Array.of(1)]});
  reject({...empty,glyphs:Uint32Array.of(0x81010000)});
  reject({...empty,bitmapRowIds:Uint16Array.of(2),bitmapRows:Uint32Array.of(1)});
  reject({...empty,glyphs:Uint32Array.of(0x01110000),bitmapRowIds:Uint16Array.of(1),bitmapRows:Uint32Array.of(1)});
});
test('valid repeated rows, mixed primitive order and offscreen geometry remain legal',()=>{
  const frame:Frame={...empty,curves:[Uint16Array.of(0)],glyphs:Uint32Array.of(0x01010000),bitmapRowIds:Uint16Array.of(0),bitmapRows:Uint32Array.of(1),program:Uint16Array.of(0,0x0101,0x8000,0x0100,8,3,0x4002,0x0200,0,0,10,1,0x8000,0x0100,1,1)};
  expect(()=>validateFrame(frame,8,3)).not.toThrow();
  const js=Array.from(decodeFrame(frame.program,frame.curves,frame.glyphs,frame.bitmapRowIds,frame.bitmapRows,8,3));
  expect(wasm.decode(frame)).toEqual(js);
});
test('invalid dimensions are rejected consistently',()=>{
  for(const [w,h] of [[0,3],[8,0],[2048,3],[8,2049],[1.5,3],[8,NaN]]){
    expect(()=>validateFrame(empty,w,h)).toThrow();
    expect(()=>createWasmFrameDecoder(w,h)).toThrow();
    expect(()=>Array.from(decodeFrame(empty.program,empty.curves,empty.glyphs,empty.bitmapRowIds,empty.bitmapRows,w,h))).toThrow();
  }
});
