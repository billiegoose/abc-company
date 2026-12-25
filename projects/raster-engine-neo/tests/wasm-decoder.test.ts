import { test, expect } from 'bun:test';
import { createWasmDecoder } from '../src/wasm-decoder';
import { decodeScanline } from '../src/scanline-decoder';
import { createChristmasScene } from '../src/christmas';

for (const simd of [false,true]) {
test(`${simd ? "SIMD" : "Scalar"} WASM decodes all MASK lengths, unaligned literals, persistent colors and maximum RUN`, () => {
  for(let n=0;n<=24;n++) {
    const program=Uint32Array.of(0x40000103,0x03020100,0x80003f02,0xc0000000|(n<<24)|0xaaaaaa,0x40ffff09,0x40000000);
    const width=1+4+n+65535;
    const expected=new Uint8Array(width);
    decodeScanline(program,expected,new DataView(expected.buffer));
    const wasm=createWasmDecoder(width,2,[program],false,simd);
    wasm.pixels.fill(255);wasm.decode(()=>0);
    expect(wasm.pixels.subarray(0,width)).toEqual(expected);
    expect(wasm.pixels.subarray(width)).toEqual(expected);
  }
});
test(`${simd ? "SIMD" : "Scalar"} WASM dynamic programs and row directory update without stale pixels`,()=>{
  const width=480,height=270;
  const scene=createChristmasScene(width,height);
  const wasm=createWasmDecoder(width,height,scene.update(0),true,simd);
  const expected=new Uint8Array(width*height);
  for(const frame of [0,90,1]) {
    const programs=scene.update(frame);wasm.updatePrograms(programs);wasm.pixels.fill(255);wasm.decode(y=>height-1-y);
    for(let y=0;y<height;y++){const row=expected.subarray(y*width,(y+1)*width);decodeScanline(programs[height-1-y],row,new DataView(row.buffer,row.byteOffset,row.byteLength));}
    expect(wasm.pixels).toEqual(expected);
  }
});

}
