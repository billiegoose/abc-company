/* Local HTTP bridge to the Python RDC2 compiler and host fpgatool command. */
import {fileURLToPath} from 'node:url';
import {compileScene} from '../shared/scene-model.js';
import {withPrecomputedCurves} from '../shared/scene-curves.js';

const output=fileURLToPath(new URL('../fpga/build/',import.meta.url));
const json=(data,status=200)=>new Response(JSON.stringify(data),{
  status,headers:{'Content-Type':'application/json','Cache-Control':'no-store'}
});
async function python(action,scene,allowColdRestart=false){
  const child=Bun.spawn([process.env.RASTER_PYTHON||'python3','compiler/backend.py',action],{
    cwd:fileURLToPath(new URL('../',import.meta.url)),
    // The server chooses the application identity; no browser input is a credential.
    env:action==='program'?{...process.env,ANANA_LAB_APPLICATION:'raster-engine'}:process.env,
    stdin:Buffer.from(JSON.stringify({scene,allowColdRestart})),stdout:'pipe',stderr:'pipe'
  });
  const [stdout,,code]=await Promise.all([
    new Response(child.stdout).text(),new Response(child.stderr).text(),child.exited
  ]);
  try{return JSON.parse(stdout);}
  catch{throw Error(`Python RDC2 compiler exited with status ${code}`);}
}

// Build the trust boundary from listener configuration, never Host, URL or
// forwarded headers supplied by a request. A configured reverse proxy can
// preserve its public Host or rewrite it to a trusted local Host.
function requestPolicy(port,hostname,publicOrigin){
  const local=new Map();
  for(const name of new Set(['localhost','127.0.0.1','[::1]',hostname])){
    if(!name||['0.0.0.0','::','[::]','*'].includes(name))continue;
    const host=name.includes(':')&&!name.startsWith('[')?`[${name}]`:name;
    const url=new URL(`http://${host}:${port}`);
    if(url.username||url.password||url.pathname!=='/'||url.search||url.hash)
      throw Error('Invalid Raster listener hostname');
    local.set(url.host,url.origin);
  }
  let proxy=null;
  if(publicOrigin){
    proxy=new URL(publicOrigin);
    if(!['http:','https:'].includes(proxy.protocol)||proxy.username||proxy.password||
       proxy.pathname!=='/'||proxy.search||proxy.hash||
       ![proxy.origin,proxy.origin+'/'].includes(publicOrigin))
      throw Error('RASTER_PUBLIC_ORIGIN must be an exact HTTP(S) origin');
  }
  return (request,action)=>{
    const host=request.headers.get('host');
    const origin=request.headers.get('origin');
    if(!local.has(host)&&host!==proxy?.host)return false;
    if(origin===null)return action==='export'; // Hardware is browser POST only.
    return (local.has(host)&&origin===local.get(host))||
      (proxy!==null&&origin===proxy.origin&&(local.has(host)||host===proxy.host));
  };
}

export function createFpgaApi({runPython=python,port=Number(process.env.PORT||3000),
  hostname=process.env.RASTER_HOST||'127.0.0.1',publicOrigin=process.env.RASTER_PUBLIC_ORIGIN}={}){
  const allowed=requestPolicy(port,hostname,publicOrigin);
  let programming=false;
  return async function handle(request,pathname){
    if(!pathname.startsWith('/api/fpga/'))return null;
    if(pathname.startsWith('/api/fpga/files/')){
      if(request.method!=='GET')return json({error:'Method not allowed'},405);
      const name=pathname.slice('/api/fpga/files/'.length);
      if(!/^c-programs-[A-Za-z0-9_-]+\.bin$/.test(name))return json({error:'Invalid program filename'},400);
      const file=Bun.file(output+name);
      if(!await file.exists())return json({error:'Scene file not found'},404);
      return new Response(file,{headers:{'Content-Type':'application/octet-stream',
        'Content-Disposition':`attachment; filename="${name}"`,'Cache-Control':'no-store'}});
    }
    if(!['/api/fpga/export','/api/fpga/program'].includes(pathname))return json({error:'Not found'},404);
    if(request.method!=='POST')return json({error:'Method not allowed'},405);
    const action=pathname.endsWith('/program')?'program':'export';
    if(!allowed(request,action))return json({error:'Untrusted Host or Origin for FPGA request'},403);
    if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')
      return json({error:'Expected application/json'},415);
    if(action==='program'&&programming)return json({error:'An FPGA upload is already running'},409);
    let locked=false;
    try{
      if(Number(request.headers.get('content-length'))>1024*1024)return json({error:'Scene too large'},413);
      const body=await request.text();
      if(Buffer.byteLength(body)>1024*1024)return json({error:'Scene too large'},413);
      const {scene,engine='rounded',allowColdRestart=false}=JSON.parse(body);
      if(typeof allowColdRestart!=='boolean')return json({error:'Invalid cold restart authorization'},400);
      if(engine!=='rounded')return json({error:'Only RDC2 rounded scenes are supported'},400);
      if(!scene||!Array.isArray(scene.shapes)||(!Array.isArray(scene.layers)&&!Array.isArray(scene.palette)))
        return json({error:'Expected a scene with shapes and palette/layers'},400);
      const compiled=compileScene(withPrecomputedCurves(scene));
      if(compiled.width!==1920||compiled.height!==1080)return json({error:'FPGA requires a 1920 × 1080 scene'},400);
      if(compiled.paletteEvents?.length)return json({error:'RDC2 requires a constant palette'},400);
      // Recheck after reading the body: two uploads may arrive concurrently.
      if(action==='program'){
        if(programming)return json({error:'An FPGA upload is already running'},409);
        programming=true;locked=true;
      }
      const result=await runPython(action,compiled,allowColdRestart);
      if(result.filename)result.downloadUrl='/api/fpga/files/'+encodeURIComponent(result.filename);
      const denied=['unauthorized','app_unknown','app_revoked','app_credential_unavailable','app_credential_invalid','app_process_invalid'];
      const busy=['app_queued','operation_unresolved','operation_in_progress','lease_yielding'];
      return json(result,result.ok?200:denied.includes(result.code)?403:busy.includes(result.code)?409:(result.path?502:400));
    }catch(error){return json({error:error.message},400);}
    finally{if(locked)programming=false;}
  };
}

export const handleFpgaRequest=createFpgaApi();
