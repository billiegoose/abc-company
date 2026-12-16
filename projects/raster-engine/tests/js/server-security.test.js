import {test,expect} from 'bun:test';
import {createServer} from '../../http/server.ts';

test('server binds to loopback by default unless explicitly configured',()=>{
  const server=createServer(0);
  try{
    const address=server.hostname??new URL(server.url).hostname;
    expect(address).toBe(process.env.RASTER_HOST||'127.0.0.1');
  }finally{
    server.stop(true);
  }
});
