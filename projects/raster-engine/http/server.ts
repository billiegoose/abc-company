import {fileURLToPath} from 'node:url';
import {handleApiRequest} from './api.js';
import {createFpgaApi} from './fpga-api.js';
import {watch} from 'node:fs';
const root = fileURLToPath(new URL('../',import.meta.url)).replace(/\/$/,'');
const types: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.woff2': 'font/woff2', '.ttf': 'font/ttf' };
// Compile browser modules into one cached response, rather than making Chrome
// discover and fetch the ESM dependency graph one module at a time.
let sourceVersion = 0;
let compiled: {version:number; body:ArrayBuffer}|null = null;
let compiling: Promise<ArrayBuffer>|null = null;
watch(root, {persistent:false,recursive:true}, (_event,filename) => {
  if(filename && /\.(?:js|ts|json)$/.test(String(filename))) sourceVersion++;
});
watch(root+'/../raster-engine-neo/src', {persistent:false,recursive:true}, () => {sourceVersion++;});
async function browserBundle():Promise<ArrayBuffer> {
  if(compiled?.version === sourceVersion)return compiled.body;
  if(compiling)return compiling;
  const version=sourceVersion;
  compiling=(async()=>{
    const result=await Bun.build({entrypoints:[root+'/browser/app.js'],target:'browser'});
    if(!result.success)throw new Error('Browser bundle failed: '+result.logs.map(String).join('; '));
    const body=await result.outputs[0].arrayBuffer();
    if(sourceVersion===version)compiled={version,body};
    return body;
  })().finally(()=>{compiling=null;});
  return compiling;
}

export function createServer(port=Number(process.env.PORT||3000)){
  const hostname=process.env.RASTER_HOST || '127.0.0.1';
  const publicOrigin=process.env.RASTER_PUBLIC_ORIGIN;
  let fpgaHandler: ReturnType<typeof createFpgaApi>;
  const server=Bun.serve({
    port,
    // Programming is unauthenticated: expose the editor only by explicit opt-in.
    hostname,
    idleTimeout:255, // Keep export/program responses alive through the 180s programmer timeout.
  async fetch(request) {
    const url = new URL(request.url);
    const pathname = url.pathname === '/' ? '/index.html' : url.pathname;
    if(pathname === '/app.bundle.js'){
      try{return new Response(await browserBundle(),{headers:{'Content-Type':'text/javascript; charset=utf-8','Cache-Control':'no-cache'}});}
      catch(error){console.error('Browser bundle:',error);return new Response('Browser bundle failed',{status:500});}
    }
    const apiResponse = await handleApiRequest(request, pathname, undefined, fpgaHandler);
    if (apiResponse) return apiResponse;
    const publicFiles: Record<string,string> = {
  "/index.html": "/browser/index.html",
  "/app.js": "/browser/app.js",
  "/scene-url.js": "/shared/scene-url.js",
  "/scene.js": "/shared/scene.js",
  "/scene-model.js": "/shared/scene-model.js",
  "/scene-curves.js": "/shared/scene-curves.js",
  "/engine.js": "/shared/engine.js",
  "/scene-editor.js": "/browser/scene-editor.js",
  "/scene-history.js": "/browser/scene-history.js",
  "/raster-simulator.js": "/browser/raster-simulator.js",
  "/fpga/controls.js": "/browser/controls.js",
  "/controls.js": "/browser/controls.js",
  "/palette-view.js": "/browser/palette-view.js",
  "/style.css": "/browser/style.css",
  "/fonts/anana-regular.css": "/fonts/anana-regular.css",
  "/fonts/Anana-Regular.woff2": "/fonts/Anana-Regular.woff2",
  "/fonts/Anana-Regular.ttf": "/fonts/Anana-Regular.ttf",
  "/fonts/supported-characters.txt": "/fonts/supported-characters.txt",
  "/scene-font-metrics.json": "/scene-font-metrics.json",
  "/fonts/anana-regular-small.css": "/fonts/anana-regular-small.css",
  "/fonts/Anana-Regular-Small.woff2": "/fonts/Anana-Regular-Small.woff2",
  "/fonts/Anana-Regular-Small.ttf": "/fonts/Anana-Regular-Small.ttf",
  "/fonts/anana-regular-small-supported-characters.txt": "/fonts/anana-regular-small-supported-characters.txt",
  "/fonts/chikarego2-rfv2.css": "/fonts/chikarego2-rfv2.css",
  "/fonts/ChiKareGo2-RFV2.woff2": "/fonts/ChiKareGo2-RFV2.woff2",
  "/fonts/ChiKareGo2-RFV2.ttf": "/fonts/ChiKareGo2-RFV2.ttf",
  "/fonts/chikarego2-supported-characters.txt": "/fonts/chikarego2-supported-characters.txt",
  "/scene-fonts.js": "/shared/scene-fonts.js",
  "/anana-text.js": "/shared/anana-text.js",
  "/anana-supported-characters.js": "/shared/anana-supported-characters.js",
  "/browser/index.html": "/browser/index.html",
  "/browser/app.js": "/browser/app.js",
  "/shared/scene-url.js": "/shared/scene-url.js",
  "/shared/scene.js": "/shared/scene.js",
  "/shared/scene-model.js": "/shared/scene-model.js",
  "/shared/scene-curves.js": "/shared/scene-curves.js",
  "/shared/engine.js": "/shared/engine.js",
  "/browser/scene-editor.js": "/browser/scene-editor.js",
  "/browser/scene-history.js": "/browser/scene-history.js",
  "/browser/raster-simulator.js": "/browser/raster-simulator.js",
  "/browser/controls.js": "/browser/controls.js",
  "/browser/palette-view.js": "/browser/palette-view.js",
  "/browser/style.css": "/browser/style.css",
  "/shared/scene-fonts.js": "/shared/scene-fonts.js",
  "/shared/anana-text.js": "/shared/anana-text.js",
  "/shared/anana-supported-characters.js": "/shared/anana-supported-characters.js"
};
    if (!Object.hasOwn(publicFiles,pathname)) return new Response('Not found', {status:404});
    const file = Bun.file(root + publicFiles[pathname]);
    if (!(await file.exists())) return new Response('Not found', { status: 404 });
    return new Response(file, { headers: { 'Content-Type': types[pathname.slice(pathname.lastIndexOf('.'))] || 'application/octet-stream' } });
  }
  });
  // The actual bound port matters for ephemeral test listeners and proxies.
  try{fpgaHandler=createFpgaApi({port:server.port,hostname,publicOrigin});}
  catch(error){server.stop(true);throw error;}
  return server;
}
if(import.meta.main){
  const server=createServer();
  console.log(`Raster engine: http://localhost:${server.port}`);
}
