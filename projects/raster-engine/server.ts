import {createServer} from './http/server.ts';
export {createServer};
if(import.meta.main){
  const server=createServer();
  console.log(`Raster engine: http://localhost:${server.port}`);
}
