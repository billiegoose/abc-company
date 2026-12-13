/* Local HTTP bridge to the Python RDC2 compiler and host fpgatool command. */
import {compileScene} from '../scene-model.js';
import {withPrecomputedCurves} from '../scene-curves.js';

const output=new URL('./build/',import.meta.url).pathname;
const json=(data,status=200)=>new Response(JSON.stringify(data),{
  status,headers:{'Content-Type':'application/json','Cache-Control':'no-store'}
});
async function python(action,scene,allowColdRestart=false){
  const child=Bun.spawn([process.env.RASTER_PYTHON||'python3','fpga/backend.py',action],{
    cwd:new URL('../',import.meta.url).pathname,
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

export function createFpgaApi({runPython=python}={}){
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
    const origin=request.headers.get('origin');
    // Tailscale Serve terminates HTTPS before forwarding to localhost.
    const publicOrigin=process.env.RASTER_PUBLIC_ORIGIN?.replace(/\/$/,'');
    if(origin&&origin!==new URL(request.url).origin&&origin!==publicOrigin)
      return json({error:'Cross-origin programming is not allowed'},403);
    const action=pathname.endsWith('/program')?'program':'export';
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
