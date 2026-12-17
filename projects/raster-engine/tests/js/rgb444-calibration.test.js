import {test,expect} from 'bun:test';
import {mkdtemp,rm,unlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createSceneStore} from '../../http/scene-store.js';
import {editableScene,compileScene,setLayerColor} from '../../shared/scene-model.js';
import {createFpgaApi} from '../../http/fpga-api.js';
import manifest from '../../testdata/rgb444-calibration/manifest.json';

test('calibration pages load, edit, save and export through normal production paths',async()=>{
  const store=createSceneStore();
  const temp=await mkdtemp(join(tmpdir(),'raster-calibration-'));
  const copy=createSceneStore(temp);
  const api=createFpgaApi();
  try{
    const names=await store.list();
    for(const page of manifest.pages){
      expect(names).toContain(page.id);
      const scene=editableScene(await store.load(page.id));
      expect(scene.layers.length).toBeLessThanOrEqual(64);
      const edited=structuredClone(scene);
      expect(setLayerColor(edited,edited.layers.at(-1).id,'#123456')).toBe(true);
      await copy.save(page.id,edited);
      expect(compileScene(await copy.load(page.id))).toEqual(compileScene(edited));
      const response=await api(new Request('http://localhost:3000/api/fpga/export',{
        method:'POST',headers:{Host:'localhost:3000','Content-Type':'application/json'},
        body:JSON.stringify({scene})
      }),'/api/fpga/export');
      const result=await response.json();
      try{
        expect(response.status).toBe(200);
        expect(result.version).toBe(2);
        expect((await Bun.file(result.path).text()).slice(0,4)).toBe('RDC2');
      }finally{if(result.path)await unlink(result.path);}
    }
  }finally{await rm(temp,{recursive:true,force:true});}
},30000);
