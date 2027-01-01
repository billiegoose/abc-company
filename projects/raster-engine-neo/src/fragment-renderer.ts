import {decodeFont,type Font} from '../../font/src/rfv2';
import {encodeScene,lowerScene,type Fragment} from './rect-text';
import {createWasmFrameDecoder} from './wasm-frame-decoder';
import {createWasmDecoder,supportsWasmSimd} from './wasm-decoder';
import {createFramebufferPresenter} from './presenter';
import {decodeScanline} from './scanline-decoder';

export async function loadDemoFont(){
  const response=await fetch('/editor-font.bin');
  if(!response.ok)throw Error('Unable to load font');
  return decodeFont(new Uint8Array(await response.arrayBuffer()),32);
}

export function createFragmentRenderer(canvas:HTMLCanvasElement,palette:readonly number[],fonts:readonly Font[]){
  const {width,height}=canvas;
  const presenter=createFramebufferPresenter(canvas,Uint32Array.from([...palette,...Array(64-palette.length).fill(0xfff)]));
  const decoder=createWasmFrameDecoder(width,height);
  const hasSimd=supportsWasmSimd();
  const pixels=new Uint8Array(width*height);
  let simd:ReturnType<typeof createWasmDecoder>|undefined;
  return (fragment:Fragment)=>{
    const programs=decoder.decode(lowerScene(encodeScene(width,height,palette,fonts,fragment.shapes,fragment.texts)));
    if(hasSimd){
      if(!simd)simd=createWasmDecoder(width,height,programs,true);
      else simd.updatePrograms(programs);
      simd.decode(y=>y);
      presenter.upload(simd.pixels);
    }else{
      for(let y=0;y<height;y++){
        const row=pixels.subarray(y*width,(y+1)*width);
        decodeScanline(programs[y],row,new DataView(row.buffer,row.byteOffset,row.byteLength));
      }
      presenter.upload(pixels);
    }
    presenter.draw();
  };
}
