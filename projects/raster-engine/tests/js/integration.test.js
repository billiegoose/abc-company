import {test,expect} from 'bun:test';
import {unlink} from 'node:fs/promises';
import {JSDOM} from 'jsdom';
import {createFpgaApi} from '../../http/fpga-api.js';
import {createFpgaControls} from '../../browser/controls.js';
import {blankScene} from '../../shared/scene.js';

const scene=()=>({...blankScene(),width:1920,height:1080});
const request=(path,source=scene(),extra={})=>new Request('http://localhost:3000'+path,{
  method:'POST',headers:{'Content-Type':'application/json',Host:'localhost:3000',Origin:'http://localhost:3000',...extra},body:JSON.stringify({scene:source})
});

test('default export produces a downloadable RDC2 scene with raw Unicode',async()=>{
  const handle=createFpgaApi();
  const source=scene();
  source.texts=[{id:1,x:0,y:0,w:300,h:40,layerId:'layer-1',buffer_ptr:0}];
  source.textBuffers={'0':'AV─'};
  const response=await handle(request('/api/fpga/export',source),'/api/fpga/export');
  expect(response.status).toBe(200);
  const data=await response.json();
  try{
    expect(data.engine).toBe('rounded');
    expect(data.version).toBe(2);
    expect(data.fileName).toBe('rounded-scene.bin');
    expect(data.textObjects).toBe(1);
    const download=await handle(new Request('http://localhost:3000'+data.downloadUrl),data.downloadUrl);
    const bytes=Buffer.from(await download.arrayBuffer());
    expect(bytes.subarray(0,4).toString()).toBe('RDC2');
    expect(bytes.readUInt32LE(4)).toBe(1920|(1080<<16));
    expect(bytes.readUInt32LE(0x2500)).toBe(65);
    expect(bytes.readUInt32LE(0x2508)).toBe(0x2500);
    expect(download.headers.get('content-disposition')).toContain(data.filename);
  }finally{await unlink(data.path);}
},10000);

test('legacy formats and palette events are rejected before compilation or programming',async()=>{
  const calls=[];
  const handle=createFpgaApi({runPython:async(...args)=>{calls.push(args);return {ok:true};}});
  for(const action of ['export','program']){
    const path='/api/fpga/'+action;
    for(const engine of ['baked','scene','demand','unknown']){
      const response=await handle(new Request('http://localhost:3000'+path,{
        method:'POST',headers:{'Content-Type':'application/json',Host:'localhost:3000',Origin:'http://localhost:3000'},body:JSON.stringify({scene:scene(),engine})
      }),path);
      expect(response.status).toBe(400);
    }
    const source=scene();source.paletteEvents=[{y:10,layer:1,color:'#ff0000'}];
    expect((await handle(request(path,source),path)).status).toBe(400);
    for(const [width,height] of [[1280,720],[1920,720],[1280,1080],[1080,1920]]){
      expect((await handle(request(path,{...scene(),width,height}),path)).status).toBe(400);
    }
  }
  for(const prefix of ['x','y','d']){
    const path='/api/fpga/files/'+prefix+'-programs-test.bin';
    expect((await handle(new Request('http://localhost:3000'+path),path)).status).toBe(400);
  }
  expect(calls).toHaveLength(0);
});

test('upload failure retains a download link and unsupported scenes never invoke Python',async()=>{
  const calls=[];
  const handle=createFpgaApi({runPython:async(action,source)=>{
    calls.push({action,source});
    return {ok:false,error:'No board detected',path:'/saved.bin',filename:'c-programs-test.bin'};
  }});
  const failed=await handle(request('/api/fpga/program'),'/api/fpga/program');
  expect(failed.status).toBe(502);
  expect((await failed.json()).downloadUrl).toBe('/api/fpga/files/c-programs-test.bin');
  expect(calls).toHaveLength(1);
  expect(calls[0].action).toBe('program');
  const unsupported=await handle(request('/api/fpga/program',blankScene()),'/api/fpga/program');
  expect(unsupported.status).toBe(400);
  expect(calls).toHaveLength(1);
  const crossOrigin=await handle(request('/api/fpga/program',scene(),{origin:'http://untrusted.example'}),'/api/fpga/program');
  expect(crossOrigin.status).toBe(403);
  expect(calls).toHaveLength(1);
});

test('concurrent FPGA programming is serialized',async()=>{
  let release,started;
  const entered=new Promise(resolve=>{started=resolve;});
  const gate=new Promise(resolve=>{release=resolve;});
  const handle=createFpgaApi({runPython:async()=>{started();await gate;return {ok:true};}});
  const first=handle(request('/api/fpga/program'),'/api/fpga/program');
  await entered;
  const second=await handle(request('/api/fpga/program'),'/api/fpga/program');
  expect(second.status).toBe(409);
  release();expect((await first).status).toBe(200);
});

test('shared upload snapshots unsaved edits, reports changes and restores the button',async()=>{
  const dom=new JSDOM('<button id="fpga-program"></button><span id="fpga-status"></span><a id="fpga-download" hidden></a>');
  const previous={document:globalThis.document,fetch:globalThis.fetch};
  globalThis.document=dom.window.document;
  let current=scene(),complete,captured;
  globalThis.fetch=async(_path,options)=>{
    captured=JSON.parse(options.body);
    return new Promise(resolve=>{complete=resolve;});
  };
  try{
    const controls=createFpgaControls({getScene:()=>current});
    const button=document.getElementById('fpga-program');
    button.click();
    expect(button.disabled).toBe(true);
    expect(captured.scene.width).toBe(1920);
    current=structuredClone(current);current.shapes.push({id:123});controls.markDirty();
    expect(captured.scene.shapes).toHaveLength(0);
    complete({ok:true,json:async()=>({ok:true,engine:'rounded',nodes:1,textObjects:0,bytes:6400,downloadUrl:'/saved.bin'})});
    for(let n=0;n<20&&button.disabled;n++)await new Promise(resolve=>setTimeout(resolve,0));
    expect(button.disabled).toBe(false);
    expect(document.getElementById('fpga-status').textContent).toContain('Scene changed');
    expect(document.getElementById('fpga-download').hidden).toBe(false);
    current=blankScene();controls.markDirty();expect(button.disabled).toBe(true);
  }finally{globalThis.document=previous.document;globalThis.fetch=previous.fetch;dom.window.close();}
});

test('the sole FPGA upload control requires constant palette and snapshots rounded format',async()=>{
  const dom=new JSDOM('<button id="fpga-program"></button><span id="fpga-status"></span><a id="fpga-download" hidden></a>');
  const previous={document:globalThis.document,fetch:globalThis.fetch};
  globalThis.document=dom.window.document;
  let captured;
  globalThis.fetch=async(_path,options)=>{
    captured=JSON.parse(options.body);
    return {ok:true,json:async()=>({ok:true,engine:'rounded',nodes:3,textObjects:2,bytes:6400})};
  };
  try{
    const source=scene();source.paletteEvents=[{y:10,layer:1,color:'#ff0000'}];
    const controls=createFpgaControls({getScene:()=>source});
    const button=document.getElementById('fpga-program');
    expect(document.getElementById('fpga-engine')).toBeNull();
    expect(button.disabled).toBe(true);
    button.click();expect(captured).toBeUndefined();
    source.paletteEvents=[];controls.markDirty();expect(button.disabled).toBe(false);
    button.click();
    for(let n=0;n<20&&button.disabled;n++)await new Promise(resolve=>setTimeout(resolve,0));
    expect(captured.engine).toBe('rounded');
    expect(document.getElementById('fpga-status').textContent).toContain('3 scene nodes');
  }finally{globalThis.document=previous.document;globalThis.fetch=previous.fetch;dom.window.close();}
});

test('rounded export regenerates curves from unsaved geometry and emits an RDC2 curve section',async()=>{
  const handle=createFpgaApi();
  const source=scene();
  source.shapes=[{id:1,x:10,y:20,w:40,h:30,radius:[8,0,4,0],layerId:'layer-1'}];
  source.precomputedCurves={version:1,profiles:[{radius:3,insets:[1,0,0]}]};
  const response=await handle(new Request('http://localhost:3000/api/fpga/export',{
    method:'POST',headers:{'Content-Type':'application/json',Host:'localhost:3000',Origin:'http://localhost:3000'},
    body:JSON.stringify({scene:source,engine:'rounded'})
  }),'/api/fpga/export');
  expect(response.status).toBe(200);
  const data=await response.json();
  try{
    expect(data.fileName).toBe('rounded-scene.bin');
    const download=await handle(new Request('http://localhost:3000'+data.downloadUrl),data.downloadUrl);
    const bytes=Buffer.from(await download.arrayBuffer());
    expect(bytes.subarray(0,4).toString()).toBe('RDC2');
    expect(bytes.readUInt32LE(12)).toBe(2);
    expect(bytes.subarray(0x1500,0x1600).every(byte=>byte===0)).toBe(true);
    expect(bytes.subarray(0x1600,0x2500).some(byte=>byte>0)).toBe(true);
  }finally{await unlink(data.path);}
},10000);


test('production editor exports Paint with its original radius-42 geometry',async()=>{
  const handle=createFpgaApi();
  const source={...await Bun.file(new URL('../../testdata/qualified-scenes/paint.json',import.meta.url)).json(),width:1920,height:1080};
  const response=await handle(request('/api/fpga/export',source),'/api/fpga/export');
  expect(response.status).toBe(200);
  const data=await response.json();
  try{
    expect(data.version).toBe(2);
    const download=await handle(new Request('http://localhost:3000'+data.downloadUrl),data.downloadUrl);
    const bytes=Buffer.from(await download.arrayBuffer());
    expect(bytes.subarray(0,4).toString()).toBe('RDC2');
    expect(bytes.length).toBe(9472);
    expect(bytes.readUInt32LE(12)).toBe(92);
    expect(Math.max(...bytes.subarray(0x1500,0x2500))).toBe(5);
    expect(new Bun.CryptoHasher('sha256').update(bytes).digest('hex')).toBe('f3ca1cf4800a904d0a47aa0a8d9cb8337063a0a6889f4a0527af4b16e213ec51');
  }finally{await unlink(data.path);}
},15000);
