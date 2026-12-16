import {test,expect} from 'bun:test';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';
import {blankScene} from '../../shared/scene.js';

let moduleInstance=0;
async function appHarness(url,{scenes=['first','second','My Scene'],failLoad=null}={}){
  const dom=new JSDOM(readFileSync(new URL('../../browser/index.html',import.meta.url),'utf8'),{url});
  const originals=Object.fromEntries(['window','document','Option','fetch'].map(key=>[key,globalThis[key]]));
  const requests=[],runs=[],uploads=[];
  let scrollCalls=0;
  const store=new Map(scenes.map(name=>[name,blankScene()]));
  const $=id=>dom.window.document.getElementById(id);
  dom.window.HTMLCanvasElement.prototype.getContext=()=>({
    createImageData:(w,h)=>({data:new Uint8ClampedArray(w*h*4)}),
    getImageData:()=>({}),putImageData(){},fillRect(){},clearRect(){}
  });
  dom.window.Element.prototype.scrollIntoView=()=>{scrollCalls++;};
  $('scene-save-as-dialog').showModal=function(){this.setAttribute('open','');};
  $('scene-save-as-dialog').close=function(){this.removeAttribute('open');};
  globalThis.window=dom.window;
  globalThis.document=dom.window.document;
  globalThis.Option=dom.window.Option;
  globalThis.fetch=async (path,options={})=>{
    requests.push({path,method:options.method??'GET'});
    const json=(data,status=200)=>({ok:status<400,status,json:async()=>data});
    if(path==='/api/fpga/program'){
      uploads.push(JSON.parse(options.body));
      return json({ok:true,engine:'rounded',nodes:1,textObjects:0,bytes:1234,downloadUrl:'/api/fpga/download/test.bin'});
    }
    if(path==='/api/run'){
      runs.push(JSON.parse(options.body));
      return json({backend:'python',width:4,height:4,program:[{op:'WAIT_Y',y:0},{op:'HALT'}],
        scanlines:Array.from({length:4},(_,y)=>({y,row:[0,0,0,0],palette:Array(64).fill('#000000'),
          edges:[],events:0,edits:0,pc:0})),totalEvents:0,totalEdits:0});
    }
    if(path==='/api/scenes')return json({scenes:[...store.keys()]});
    if(path.startsWith('/api/scenes/')){
      const name=decodeURIComponent(path.slice('/api/scenes/'.length));
      if(options.method==='PUT'){
        const canonical=name.replace(/\.json$/i,'');
        store.set(canonical,JSON.parse(options.body));
        return json({name:canonical});
      }
      if(name===failLoad||!store.has(name))return json({error:'Scene not found'},404);
      return json({name,scene:store.get(name)});
    }
    throw Error('Unexpected fetch '+path);
  };
  try{await import(`../../browser/app.js?url-integration-test=${++moduleInstance}`);}
  catch(error){
    for(const [key,value] of Object.entries(originals))globalThis[key]=value;
    dom.window.close();throw error;
  }
  const waitFor=async predicate=>{
    for(let i=0;i<70;i++){
      if(predicate())return;
      await new Promise(resolve=>setTimeout(resolve,0));
    }
    throw Error('Timed out waiting for app to update: '+$('scene-file-status').textContent);
  };
  return {dom,$,requests,runs,uploads,store,waitFor,scrollCalls:()=>scrollCalls,
    cleanup(){for(const [key,value] of Object.entries(originals))globalThis[key]=value;dom.window.close();}
  };
}

test('startup loads saved scene from URL, selector changes update URL, New clears it',async()=>{
  const h=await appHarness('http://localhost/?other=keep&scene=second.json#section');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='second');
    expect(h.requests.filter(x=>x.path.startsWith('/api/scenes')).map(x=>x.path)).toEqual(['/api/scenes','/api/scenes/second']);
    expect(h.$('scene-file-status').textContent).toContain('Opened second.json');
    expect(h.dom.window.location.href).toBe('http://localhost/?other=keep&scene=second.json#section');
    const picker=h.$('saved-scenes');
    picker.value='My Scene';
    picker.dispatchEvent(new h.dom.window.Event('change',{bubbles:true}));
    await h.waitFor(()=>h.$('scene-file-status').textContent.includes('Opened My Scene.json'));
    expect(h.dom.window.location.href).toBe('http://localhost/?other=keep&scene=My+Scene.json#section');
    h.$('scene-new').click();
    expect(h.$('saved-scenes').value).toBe('');
    expect(h.dom.window.location.href).toBe('http://localhost/?other=keep#section');
  }finally{h.cleanup();}
});

test('Save As assigns scene filename to URL and reload restores it',async()=>{
  const h=await appHarness('http://localhost/?other=keep');
  try{
    await h.waitFor(()=>h.$('saved-scenes').options.length===4);
    h.$('scene-save-as').click();
    expect(h.$('scene-save-as-dialog').open).toBe(true);
    h.$('scene-save-as-name').value='new file';
    h.$('scene-save-as-form').dispatchEvent(new h.dom.window.Event('submit',{cancelable:true,bubbles:true}));
    await h.waitFor(()=>h.$('saved-scenes').value==='new file');
    expect(h.dom.window.location.href).toBe('http://localhost/?other=keep&scene=new+file.json');
    expect(h.requests).toContainEqual({path:'/api/scenes/new%20file',method:'PUT'});
  }finally{h.cleanup();}
});

test('invalid scene parameter is rejected without fetching a scene',async()=>{
  const h=await appHarness('http://localhost/?scene=..%2Fprivate');
  try{
    await h.waitFor(()=>h.$('scene-file-status').textContent.includes('Invalid scene filename'));
    expect(h.requests.filter(x=>x.path.startsWith('/api/scenes')).map(x=>x.path)).toEqual(['/api/scenes']);
    expect(h.$('saved-scenes').value).toBe('');
  }finally{h.cleanup();}
});

test('missing startup scene reports the server failure without changing URL',async()=>{
  const h=await appHarness('http://localhost/?scene=missing.json');
  try{
    await h.waitFor(()=>h.$('scene-file-status').textContent.includes('Open failed:'));
    expect(h.$('saved-scenes').value).toBe('');
    expect(h.dom.window.location.search).toBe('?scene=missing.json');
  }finally{h.cleanup();}
});


test('scene dropdown tracks unsaved edits, undo, and saving without a status banner',async()=>{
  const h=await appHarness('http://localhost/?scene=first.json');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='first');
    const selected=()=>h.$('saved-scenes').selectedOptions[0].textContent;
    expect(selected()).toBe('first.json');
    h.$('add-rect').click();
    expect(selected()).toBe('first.json (Unsaved changes)');
    expect(h.$('saved-scenes').value).toBe('first');
    expect(h.$('scene-file-status').hidden).toBe(true);
    h.$('undo-edit').click();
    expect(selected()).toBe('first.json');
    h.$('redo-edit').click();
    expect(selected()).toBe('first.json (Unsaved changes)');
    h.$('scene-save').click();
    await h.waitFor(()=>!h.$('scene-save').disabled);
    expect(selected()).toBe('first.json');
    expect(h.store.get('first').shapes).toHaveLength(1);
  }finally{h.cleanup();}
});

test('Simulate runs the selected demand reference automatically at row zero and inspects without scrolling',async()=>{
  const h=await appHarness('http://localhost/?scene=first.json');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='first');
    h.$('run-simulator').click();
    await h.waitFor(()=>h.$('screen').width===4);
    expect(h.runs).toHaveLength(1);
    expect(h.runs[0].backend).toBe('python');
    expect(h.requests.some(r=>r.path==='/api/backends')).toBe(false);
    expect(h.$('yvalue').textContent).toBe('0');
    expect(h.$('stats').hidden).toBe(true);
    h.$('next').click();
    expect(h.$('yvalue').textContent).toBe('1');
    expect(h.scrollCalls()).toBe(0);
    h.$('back-to-editor').click();
    h.$('add-rect').click();
    h.$('run-simulator').click();
    await h.waitFor(()=>h.runs.length===2&&h.$('stats').hidden);
    expect(h.runs).toHaveLength(2);
    expect(h.runs[1].scene.shapes).toHaveLength(1);
  }finally{h.cleanup();}
});


test('Edit uploads the current unsaved scene without running simulation; controls are shared across views',async()=>{
  const h=await appHarness('http://localhost/?scene=first.json');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='first');
    const button=h.$('fpga-program');
    expect(button.closest('[hidden]')).toBeNull();
    expect(h.$('fpga-engine')).toBeNull();
    h.$('scene-resolution').value='1920x1080';
    h.$('scene-resolution').dispatchEvent(new h.dom.window.Event('change'));
    h.$('add-rect').click();
    expect(button.disabled).toBe(false);
    button.click();
    await h.waitFor(()=>h.$('fpga-status').textContent.startsWith('Uploaded'));
    expect(h.uploads).toHaveLength(1);
    expect(h.uploads[0].engine).toBe('rounded');
    expect(h.uploads[0].scene.shapes).toHaveLength(1);
    expect(h.runs).toHaveLength(0);
    expect(h.$('editor-view').hidden).toBe(false);
    expect(h.$('simulator-view').hidden).toBe(true);
    expect(h.$('fpga-download').hidden).toBe(false);
    h.$('run-simulator').click();
    await h.waitFor(()=>h.runs.length===1&&h.$('stats').hidden);
    expect(h.$('fpga-program')).toBe(button);
    expect(button.closest('[hidden]')).toBeNull();
    expect(h.runs[0].backend).toBe('python');
    h.$('back-to-editor').click();
    expect(h.$('fpga-engine')).toBeNull();
    expect(button.closest('[hidden]')).toBeNull();
  }finally{h.cleanup();}
});

test('FPGA upload follows the open scene resolution and resolution edits',async()=>{
  const h=await appHarness('http://localhost/?scene=first.json');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='first');
    const button=h.$('fpga-program');
    expect(button.disabled).toBe(true);
    expect(button.title).toContain('1920 × 1080');
    h.store.set('second',{...blankScene(),width:1920,height:1080});
    const picker=h.$('saved-scenes');
    picker.value='second';
    picker.dispatchEvent(new h.dom.window.Event('change'));
    await h.waitFor(()=>h.$('scene-file-status').textContent.includes('Opened second.json'));
    expect(button.disabled).toBe(false);
    const resolution=h.$('scene-resolution');
    resolution.value='1280x720';
    resolution.dispatchEvent(new h.dom.window.Event('change'));
    expect(button.disabled).toBe(true);
    button.click();expect(h.uploads).toHaveLength(0);
    resolution.value='1920x1080';
    resolution.dispatchEvent(new h.dom.window.Event('change'));
    expect(button.disabled).toBe(false);
  }finally{h.cleanup();}
});

test('scene font selection participates in history, save and upload snapshots',async()=>{
  const h=await appHarness('http://localhost/?scene=first.json');
  try{
    await h.waitFor(()=>h.$('saved-scenes').value==='first');
    const resolution=h.$('scene-resolution');
    resolution.value='1920x1080';
    resolution.dispatchEvent(new h.dom.window.Event('change'));
    const picker=h.$('scene-font');
    expect(picker.value).toBe('Anana-Regular-v2.bin');
    picker.value='ChiKareGo2-RFV2-v2.bin';
    picker.dispatchEvent(new h.dom.window.Event('change'));
    expect(picker.value).toBe('ChiKareGo2-RFV2-v2.bin');
    h.$('undo-edit').click();
    expect(picker.value).toBe('Anana-Regular-v2.bin');
    h.$('redo-edit').click();
    expect(picker.value).toBe('ChiKareGo2-RFV2-v2.bin');
    h.$('scene-save').click();
    await h.waitFor(()=>h.$('scene-file-status').textContent.includes('Saved first.json'));
    expect(h.store.get('first').font).toBe('ChiKareGo2-RFV2-v2.bin');
    h.$('fpga-program').click();
    await h.waitFor(()=>h.$('fpga-status').textContent.includes('Uploaded'));
    expect(h.uploads[0].scene.font).toBe('ChiKareGo2-RFV2-v2.bin');
  }finally{h.cleanup();}
});
