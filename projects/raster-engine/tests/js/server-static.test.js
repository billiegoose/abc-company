import {test,expect} from 'bun:test';
import {createServer} from '../../http/server.ts';

test('static server exposes browser modules, not host implementation',async()=>{
  const server=createServer(0);
  try{
    const visited=new Set();
    const inspect=async pathname=>{
      if(visited.has(pathname))return;
      visited.add(pathname);
      const response=await fetch(new URL(pathname,server.url));
      expect(response.status).toBe(200);
      const module=await response.text();
      const imports=[...module.matchAll(/\bfrom\s+['"](\.{1,2}\/[^'"]+\.js)['"]|\bimport\s+['"](\.{1,2}\/[^'"]+\.js)['"]/g)];
      for(const match of imports)await inspect(new URL(match[1]??match[2],new URL(pathname,server.url)).pathname);
    };
    await inspect('/app.js');
    await inspect('/browser/app.js');
    expect(visited.has('/shared/scene-url.js')).toBe(true);
    for(const path of ['/http/api.js','/http/fpga-api.js','/compiler/backend.py','/firmware/fpga/rounded_top.py']){
      expect((await fetch(new URL(path,server.url))).status).toBe(404);
    }
  }finally{server.stop(true);}
});
