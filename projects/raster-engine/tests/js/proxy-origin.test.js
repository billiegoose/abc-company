import {test,expect} from 'bun:test';
import {createFpgaApi} from '../../http/fpga-api.js';
import {blankScene} from '../../shared/scene.js';

const trusted='https://goosemac.platypus-skink.ts.net';
const port=31873;
const local=`127.0.0.1:${port}`;
const source={...blankScene(),width:1920,height:1080};

test('real listener rejects rebinding, missing origins and foreign origins before programming',async()=>{
  const calls=[];
  let handle;
  const server=Bun.serve({hostname:'127.0.0.1',port:0,fetch:req=>handle(req,new URL(req.url).pathname)});
  const address=`127.0.0.1:${server.port}`;
  handle=createFpgaApi({port:server.port,hostname:'127.0.0.1',publicOrigin:trusted,runPython:async(action,scene,cold)=>{
    calls.push({action,cold});return {ok:true};
  }});
  const send=async(host,origin,extra={})=>{
    const headers={'Content-Type':'application/json',Host:host,...extra};
    if(origin!==null)headers.Origin=origin;
    return (await fetch(`http://${address}/api/fpga/program`,{method:'POST',headers,
      body:JSON.stringify({scene:source,allowColdRestart:true})})).status;
  };
  try{
    for(const [host,origin] of [[`untrusted.example:${server.port}`,`http://untrusted.example:${server.port}`],
      [`untrusted.example:${server.port}`,trusted],[address,null],[address,'null'],[address,'https://foreign.example'],
      [`localhost:${server.port+1}`,`http://localhost:${server.port+1}`],[address,`${trusted}.evil.example`]]){
      expect(await send(host,origin)).toBe(403);
    }
    expect(await send(address,'https://foreign.example',{'X-Forwarded-Host':new URL(trusted).host,'X-Forwarded-Proto':'https'})).toBe(403);
    expect(await send(address,`http://${address}`,{'Content-Type':'text/plain'})).toBe(415);
    expect(calls).toEqual([]);
    expect(await send(address,`http://${address}`)).toBe(200);
    expect(await send(`localhost:${server.port}`,`http://localhost:${server.port}`)).toBe(200);
    expect(await send(address,trusted)).toBe(200);
    expect(await send(new URL(trusted).host,trusted)).toBe(200);
    expect(calls).toEqual(Array(4).fill({action:'program',cold:true}));
  }finally{server.stop(true);}
});

test('software export accepts trusted proxy and local non-browser requests',async()=>{
  const calls=[];
  const handle=createFpgaApi({port,publicOrigin:trusted,runPython:async(action)=>{calls.push(action);return {ok:true};}});
  const send=origin=>handle(new Request(`http://${local}/api/fpga/export`,{
    method:'POST',headers:{'Content-Type':'application/json',Host:local,...(origin===null?{}:{Origin:origin})},
    body:JSON.stringify({scene:source})
  }),'/api/fpga/export');
  expect((await send(trusted)).status).toBe(200);
  expect((await send(null)).status).toBe(200);
  expect((await send('https://foreign.example')).status).toBe(403);
  expect(calls).toEqual(['export','export']);
});

test('invalid proxy configuration fails closed',()=>{
  for(const publicOrigin of ['https://example.org/path','https://user@example.org','file:///','https://example.org?x=1'])
    expect(()=>createFpgaApi({port,publicOrigin})).toThrow();
});
