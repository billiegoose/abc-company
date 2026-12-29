/* Raster simulator. Runs Neo WASM and inspects the exact
   Y/X execution trace. Does not mutate scene objects or implement editing. */
import {canvasSize} from '../shared/scene.js';
import {renderNeo,inspectX} from './neo-inspector.js';
import {appPath} from '../shared/scene-url.js';

const $=id=>document.getElementById(id);
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));

export function createRasterSimulator({getScene,onEditor}){
  const screen=$('screen'),ctx=screen.getContext('2d');
  const timeline=$('timeline'),timelineCtx=timeline.getContext('2d');
  let result=null,selectedY=0,runGeneration=0,revision=0,renderedRevision=-1;
  let playing=false,timer=null,imageData=null,timelineImage=null;
  const width=()=>result?.width??canvasSize(getScene()).width;
  const height=()=>result?.height??canvasSize(getScene()).height;

  function simulationStatus(message=''){
    $('stats').textContent=message;
    $('stats').hidden=!message;
  }

  function markDirty(){
    revision++;
    simulationStatus();
  }

  function drawRaster(){
    if(!result||!imageData)return;
    ctx.putImageData(imageData,0,0);
    ctx.fillStyle='rgba(255,255,255,.8)';
    ctx.fillRect(0,selectedY,width(),1);
    if(timelineImage)timelineCtx.putImageData(timelineImage,0,0);
    timelineCtx.fillStyle='#ffffff';
    timelineCtx.fillRect(0,Math.floor(selectedY*timeline.height/height()),timeline.width,1);
    $('yvalue').textContent=selectedY;
    $('scanline').value=String(selectedY);
  }

  function buildPixels(){
    if(!result)return;
    const {width:rasterWidth,height:rasterHeight}=result;
    const image=ctx.createImageData(rasterWidth,rasterHeight);
    const colors=result.frame.palette;
    for(let i=0;i<result.pixels.length;i++){
      const rgb=colors[result.pixels[i]],j=i*4;
      image.data[j]=((rgb>>>8)&15)*17;image.data[j+1]=((rgb>>>4)&15)*17;image.data[j+2]=(rgb&15)*17;image.data[j+3]=255;
    }
    imageData=image;
    const tw=timeline.width,th=timeline.height;
    const off=document.createElement('canvas');
    off.width=tw;off.height=th;
    const tctx=off.getContext('2d');
    tctx.fillStyle='#0b1420';tctx.fillRect(0,0,tw,th);
    for(let y=0;y<rasterHeight;y++){
      const py=Math.floor(y*th/rasterHeight);
      let x=0;
      for(const word of result.programs[y]){
        const op=word>>>30;
        tctx.fillStyle='#6dc6d0';tctx.fillRect(Math.floor(x*tw/rasterWidth),py,1,1);
        x+=op===0?4:op===1?(word>>>8)&65535:op===3?(word>>>24)&63:0;
      }
      if(result.edits[y]){tctx.fillStyle='#efb55c';tctx.fillRect(0,py,Math.min(tw,result.edits[y]*3),1);}
    }
    timelineImage=tctx.getImageData(0,0,tw,th);
  }

  function inspect(){
    if(!result)return;
    const instructions=inspectX(result.programs[selectedY]);
    const visible=new Set(result.pixels.subarray(selectedY*width(),(selectedY+1)*width()));
    const participating=new Set([...visible,...instructions.flatMap(i=>i.layers)]);
    $('rowstats').textContent=`row ${selectedY} · ${instructions.length} X words (${instructions.length*4} B) · ${result.edits[selectedY]} Y instructions`;
    $('xrow').textContent=selectedY;
    $('y-count').textContent=result.program.length;
    $('x-count').textContent=instructions.length;
    $('palette-row').textContent=selectedY;
    $('palette-count').textContent=participating.size;
    $('palette-grid').innerHTML=[...participating].sort((a,b)=>b-a).map(layer=>
      `<div class="palette-entry ${visible.has(layer)?'palette-visible':''}"><span class="palette-swatch" style="background-color:${result.palette[layer]}"></span><span class="palette-index">${layer}</span><code>${result.palette[layer]}</code></div>`).join('');
    $('x-program').innerHTML=instructions.map(i=>`<div class="event"><code>x=${i.x} ${i.op}<small>${i.raw}</small></code><div>${escape(i.detail)}</div></div>`).join('');
    $('y-program').innerHTML=result.program.map((i,index)=>`<div class="event y-instruction ${i.y===selectedY?'current':''} ${i.y<selectedY?'executed':''}" data-program-pc="${index}"><code>${i.pc} ${i.op}<small>${i.raw}</small></code><div>${escape(i.detail)}</div></div>`).join('');
  }

  function changeY(y){
    selectedY=clamp(Math.round(Number(y)||0),0,height()-1);
    drawRaster();inspect();
  }

  function pause(){
    playing=false;
    if(timer!==null){clearInterval(timer);timer=null;}
    $('play').textContent='▶ Play';
  }

  async function run(){
    pause();
    const source=getScene();
    const generation=++runGeneration;
    const thisRevision=revision;
    simulationStatus('Running simulation…');
    try{
      const response=await fetch(appPath('/api/neo/compile'),{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({scene:source})
      });
      const data=await response.json();
      if(!response.ok)throw Error(data.error||`HTTP ${response.status}`);
      if(generation!==runGeneration||thisRevision!==revision)return;
      result=renderNeo(data);
      screen.width=data.width;
      screen.height=data.height;
      timeline.width=data.width;
      selectedY=clamp(selectedY,0,data.height-1);
      $('scanline').max=String(data.height-1);
      renderedRevision=thisRevision;
      buildPixels();drawRaster();inspect();
      simulationStatus();
    }catch(error){
      if(generation!==runGeneration||thisRevision!==revision)return;
      result=null;imageData=null;timelineImage=null;
      ctx.clearRect(0,0,width(),height());
      timelineCtx.clearRect(0,0,timeline.width,timeline.height);
      simulationStatus(`Simulation failed: ${error.message}`);
      $('rowstats').textContent='No simulation result';
      $('y-program').replaceChildren();
      $('x-program').replaceChildren();
      $('palette-grid').replaceChildren();
      console.error(error);
    }
  }

  async function open(){
    if(renderedRevision!==revision || !result)await run();
    else {drawRaster();inspect();}
  }

  $('scanline').addEventListener('input',event=>changeY(event.target.value));
  $('prev').addEventListener('click',()=>changeY(selectedY-1));
  $('next').addEventListener('click',()=>changeY(selectedY+1));
  $('play').addEventListener('click',()=>{
    if(playing){pause();return;}
    playing=true;
    $('play').textContent='❚❚ Pause';
    timer=setInterval(()=>changeY((selectedY+1)%height()),65);
  });
  $('back-to-editor').addEventListener('click',()=>onEditor?.());
  $('y-program').addEventListener('click',event=>{
    const el=event.target.closest('[data-program-pc]');
    if(!el||!result)return;
    const instruction=result.program[Number(el.dataset.programPc)];
    if(instruction)changeY(Math.min(height()-1,instruction.y));
  });
  return {open,markDirty,pause,run,hasResult:()=>!!result};
}
