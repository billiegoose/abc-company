import {test,expect} from 'bun:test';
import {createFpgaApi} from './api.js';
import {blankScene} from '../scene.js';

test('exact configured Tailscale origin is allowed; foreign origin is denied',async()=>{
  const previous=process.env.RASTER_PUBLIC_ORIGIN;
  const trusted='https://goosemac.platypus-skink.ts.net';
  const calls=[];
  const handle=createFpgaApi({runPython:async(action,scene)=>{
    calls.push({action});
    return {ok:true,engine:'rounded',version:2,nodes:0,textObjects:0,bytes:9472};
  }});
  const source={...blankScene(),width:1920,height:1080};
  const send=origin=>handle(new Request('http://127.0.0.1:31873/api/fpga/export',{
    method:'POST',headers:{'Content-Type':'application/json','Origin':origin},
    body:JSON.stringify({scene:source,engine:'rounded'})
  }),'/api/fpga/export');
  try{
    process.env.RASTER_PUBLIC_ORIGIN=trusted;
    expect((await send(trusted)).status).toBe(200);
    expect((await send('https://untrusted.example')).status).toBe(403);
    expect(calls).toEqual([{action:'export'}]);
  }finally{
    if(previous===undefined)delete process.env.RASTER_PUBLIC_ORIGIN;
    else process.env.RASTER_PUBLIC_ORIGIN=previous;
  }
});
