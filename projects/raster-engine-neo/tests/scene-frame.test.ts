import {test, expect} from 'bun:test';
import {loadSceneFrame} from '../src/scene-frame';
import {decodeFrame} from '../src/frame-decoder';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
import {decodeScanline} from '../src/scanline-decoder';
import {readdirSync} from 'node:fs';
import {join} from 'node:path';
const root=join(import.meta.dir,'..');
const scenes=join(root,'../raster-engine/scenes');
function python(tool:string,path:string){
  const result=Bun.spawnSync(['python3',join(root,'tools',tool),path]);
  if(result.exitCode!==0)throw Error(result.stderr.toString());
  return result.stdout;
}
for(const name of readdirSync(scenes).filter(n=>n.endsWith('.json'))){
  test(`translate ${name} against reference pixels`,()=>{
    const path=join(scenes,name);
    const f=loadSceneFrame(JSON.parse(python('translate_scene.py',path).toString()));
    const reference=python('scene_reference.py',path);
    const {width,height}=f;
    const js=decodeFrame(f.program,f.curves,f.glyphs,f.bitmapRowIds,f.bitmapRows,width,height);
    const wasm=createWasmFrameDecoder(width,height).decode(f);
    const pixels=new Uint8Array(width),view=new DataView(pixels.buffer);
    expect(reference.length).toBe(width*height);
    let y=0;
    for(const row of js){
      expect(wasm[y]).toEqual(row);
      decodeScanline(row,pixels,view);
      if(!Buffer.from(pixels).equals(reference.subarray(y*width,(y+1)*width)))throw Error(`${name}: pixel mismatch at row ${y}`);
      y++;
    }
    expect(y).toBe(height);
  },30000);
}
