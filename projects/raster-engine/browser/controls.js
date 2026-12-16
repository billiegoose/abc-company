/* Export/upload always snapshots the current editor scene, including unsaved edits. */
import {appPath} from '../shared/scene-url.js';
import {sceneFont} from '../shared/scene-fonts.js';
export function createFpgaControls({getScene}){
  const button=document.getElementById('fpga-program');
  const status=document.getElementById('fpga-status');
  const download=document.getElementById('fpga-download');
  let busy=false,revision=0;
  function update(){
    const scene=getScene();
    const resolutionSupported=scene.width===1920&&scene.height===1080;
    const paletteSupported=!scene.paletteEvents?.length;
    button.disabled=busy||!resolutionSupported||!paletteSupported;
    button.title=!resolutionSupported
      ? 'FPGA upload requires a 1920 × 1080 canvas'
      : !paletteSupported
        ? 'FPGA upload requires a constant palette'
        : `Compile RDC2 and upload the scene with ${sceneFont(scene).label}; changing font layout requires a cold restart`;
  }
  button.addEventListener('click',async()=>{
    if(busy||button.disabled)return;
    busy=true;update();
    const snapshotRevision=revision;
    const snapshot=JSON.stringify({scene:getScene(),engine:'rounded'});
    button.textContent='Uploading…';
    status.textContent='Compiling rounded geometry and text and uploading the scene…';
    download.hidden=true;
    try{
      const send=body=>fetch(appPath('/api/fpga/program'),{
        method:'POST',headers:{'Content-Type':'application/json'},body
      });
      let response=await send(snapshot);
      let data=await response.json();
      if(data.requiresColdRestart&&window.confirm('Changing fonts requires writing both named assets to flash and restarting the FPGA from the configured runtime bitstream. VGA will briefly blank. Continue?')){
        response=await send(JSON.stringify({...JSON.parse(snapshot),allowColdRestart:true}));
        data=await response.json();
      }
      if(data.downloadUrl){download.href=appPath(data.downloadUrl);download.hidden=false;}
      const changed=snapshotRevision!==revision?' · Scene changed; upload again to include new edits.':'';
      if(!response.ok||!data.ok){
        status.textContent=`Upload failed: ${data.error||`HTTP ${response.status}`}`+
          (data.filename?' · The .bin file was saved.':'')+changed;
      }else{
        status.textContent=`Uploaded ${data.nodes.toLocaleString()} scene nodes · ${data.textObjects.toLocaleString()} text objects · ${data.bytes.toLocaleString()} bytes${data.coldRestart?' · FPGA restarted':''}`+changed;
      }
      status.title=data.log||'';
    }catch(error){status.textContent='Upload failed: '+error.message;status.title='';}
    finally{busy=false;button.textContent='Export .bin & upload FPGA';update();}
  });
  update();
  return {markDirty(){revision++;update();}};
}
