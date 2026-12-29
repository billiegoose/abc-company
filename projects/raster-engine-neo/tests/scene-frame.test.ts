import {encodeScene,lowerScene} from '../src/rect-text';
import {decodeFont} from '../../font/src/rfv2';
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
  test(`translate ${name} against reference pixels`,async()=>{
    const path=join(scenes,name);
    const f=loadSceneFrame(JSON.parse(python('translate_scene.py',path).toString()));
    const scene=JSON.parse(await Bun.file(path).text());
    const names=[...new Set<string>(scene.texts?.map((t:any)=>t.font??scene.font??'Anana-Regular-v2.bin')??[])];
    const fonts=await Promise.all(names.map(async name=>decodeFont(new Uint8Array(await Bun.file(join(root,'../raster-engine/fonts',name)).arrayBuffer()),name.includes('Small')?21:name.includes('ChiKare')?16:32)));
    const layer=(r:any)=>r.layerId===undefined?r.layer:scene.layers.findIndex((l:any)=>l.id===r.layerId);
    const colors=(scene.layers?.map((l:any)=>l.color)??scene.palette).map((c:string)=>parseInt(c[1]+c[3]+c[5],16));
    const shapes=(scene.shapes??[]).map((r:any)=>({...r,layer:layer(r),x:Math.round(r.x),y:Math.round(r.y),w:Math.max(0,Math.round(r.w)),h:Math.max(0,Math.round(r.h))}));
    const texts=(scene.texts??[]).map((r:any)=>{const raw=scene.textBuffers[String(r.buffer_ptr)],bytes=typeof raw==='string'?new TextEncoder().encode(raw):Uint8Array.from(raw);return {...r,layer:layer(r),font:names.indexOf(r.font??scene.font??'Anana-Regular-v2.bin'),text:bytes.slice(0,r.buffer_length??bytes.length)};});
    const local=lowerScene(encodeScene(f.width,f.height,colors,fonts,shapes,texts));
    expect(local).toEqual(f);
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
