import {decodeFont} from '../../font/src/rfv2';
import {layoutText} from '../../font/src/text-layout';
import {document as makeDocument,initialState,replace,erase,move,reveal,offsetAt,selectedText,shapeEditor,viewport,palette,boundaries} from './text-editor';
import {createWasmFrameDecoder} from './wasm-frame-decoder';
import {createWasmDecoder,supportsWasmSimd} from './wasm-decoder';
import {createFramebufferPresenter} from './presenter';
import {decodeScanline} from './scanline-decoder';
import {encodeScene,lowerScene} from './rect-text';

export async function startEditor(canvas:HTMLCanvasElement,status:HTMLOutputElement){
  const response=await fetch('/editor-font.bin');
  if(!response.ok)throw Error('Unable to load editor font');
  const font=decodeFont(new Uint8Array(await response.arrayBuffer()),32);
  let doc=makeDocument(JSON.stringify({width:1920,height:1080,shapes:[{id:1,x:0,y:49,w:1920,h:1,radius:0,layerId:'layer-1'},{id:2,x:22,y:48,w:120,h:2,radius:0,layerId:'layer-9'}]},null,2).toUpperCase()+'\n');
  let state=initialState,layout=layoutText(doc.text,font,viewport.w);
  const colors=Uint32Array.from([...palette,...Array(64-palette.length).fill(0xfff)]);
  const presenter=createFramebufferPresenter(canvas,colors),frameDecoder=createWasmFrameDecoder(canvas.width,canvas.height);
  let simd:ReturnType<typeof createWasmDecoder>|undefined;
  const pixels=new Uint8Array(canvas.width*canvas.height);
  let pending=false;
  function render(){
    if(pending)return;
    pending=true;
    requestAnimationFrame(()=>{
      pending=false;
      try{
        const start=performance.now(),fragment=shapeEditor(doc,state,font,layout);
        const frame=lowerScene(encodeScene(canvas.width,canvas.height,palette,[font],fragment.shapes,fragment.texts));
        const programs=frameDecoder.decode(frame);
        if(supportsWasmSimd()){
          if(!simd)simd=createWasmDecoder(canvas.width,canvas.height,programs,true);else simd.updatePrograms(programs);
          simd.decode(y=>y);presenter.upload(simd.pixels);
        }else{
          for(let y=0;y<canvas.height;y++){const row=pixels.subarray(y*canvas.width,(y+1)*canvas.width);decodeScanline(programs[y],row,new DataView(row.buffer,row.byteOffset,row.byteLength));}
          presenter.upload(pixels);
        }
        presenter.draw();status.value=`Editor · ${layout.lines.length} lines · ${(performance.now()-start).toFixed(1)} ms`;
      }catch(error){status.value=String(error);}
    });
  }
  const input=document.createElement('textarea');
  input.setAttribute('aria-label','Text editor input');input.autocapitalize='off';input.spellcheck=false;
  input.style.cssText='position:fixed;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none;';
  document.body.append(input);
  canvas.setAttribute('aria-label','ANANA text editor');canvas.style.touchAction='none';
  function update(nextDoc=doc,nextState=state,follow=true){
    if(nextDoc!==doc){doc=nextDoc;layout=layoutText(doc.text,font,viewport.w);}
    state=follow?reveal(nextState,layout):Object.freeze(nextState);void render();
  }
  function insert(text:string){const [d,s]=replace(doc,state,text);update(d,s);}
  input.addEventListener('focus',()=>update(doc,{...state,focused:true},false));
  input.addEventListener('blur',()=>update(doc,{...state,focused:false},false));
  input.addEventListener('keydown',event=>{
    if(event.isComposing)return;
    const key=event.key,mod=event.metaKey||event.ctrlKey;
    if(mod&&key.toLowerCase()==='a'){event.preventDefault();update(doc,{...state,anchor:0,caret:boundaries(doc).at(-1)!});}
    else if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','End'].includes(key)){event.preventDefault();update(doc,move(doc,state,layout,key,event.shiftKey));}
    else if(key==='Backspace'||key==='Delete'){event.preventDefault();const [d,s]=erase(doc,state,key==='Backspace');update(d,s);}
    else if(key==='Enter'||key==='Tab'){event.preventDefault();insert(key==='Enter'?'\n':'  ');}
  });
  input.addEventListener('input',event=>{if((event as InputEvent).isComposing)return;if(input.value)insert(input.value);input.value='';});
  input.addEventListener('compositionend',event=>{if(event.data)insert(event.data);input.value='';});
  input.addEventListener('copy',event=>{event.preventDefault();event.clipboardData?.setData('text/plain',selectedText(doc,state));});
  input.addEventListener('cut',event=>{event.preventDefault();event.clipboardData?.setData('text/plain',selectedText(doc,state));if(state.anchor!==state.caret)insert('');});
  input.addEventListener('paste',event=>{event.preventDefault();insert(event.clipboardData?.getData('text/plain')??'');});
  const point=(event:PointerEvent)=>{const r=canvas.getBoundingClientRect();return {x:(event.clientX-r.left)*canvas.width/r.width,y:(event.clientY-r.top)*canvas.height/r.height};};
  let dragging=false,scrolling=false;
  const thumbHeight=()=>Math.max(32,Math.floor(894*Math.min(1,viewport.h/layout.height)));
  let grab=0;
  const scrollTo=(y:number)=>{const travel=894-thumbHeight();update(doc,{...state,scroll:travel>0?Math.round(Math.max(0,Math.min(1,(y-80-grab)/travel))*Math.max(0,layout.height-viewport.h)):0},false);};
  function pick(event:PointerEvent,extend:boolean){const p=point(event),caret=offsetAt(doc,layout,p.x-viewport.x,Math.floor((Math.round(state.scroll)+p.y-viewport.y)/font.lineHeight));update(doc,{...state,caret,anchor:extend?state.anchor:caret,preferredX:undefined});}
  const touches=new Map<number,number>();
  let touchGesture=false,centroid=0,activePointer:number|undefined;
  let beforeTouch=state;
  const average=()=>[...touches.values()].reduce((a,b)=>a+b,0)/touches.size;
  canvas.addEventListener('pointerdown',event=>{
    const p=point(event);
    if(event.pointerType==='touch'){
      if(!touches.size){beforeTouch=state;touchGesture=false;}
      touches.set(event.pointerId,p.y);
      canvas.setPointerCapture(event.pointerId);
      event.preventDefault();
      if(touches.size>=2){
        if(!touchGesture)update(doc,{...state,anchor:beforeTouch.anchor,caret:beforeTouch.caret,preferredX:beforeTouch.preferredX,scroll:beforeTouch.scroll},false);
        touchGesture=true;dragging=scrolling=false;activePointer=undefined;centroid=average();return;
      }
      if(touchGesture)return;
    }else if(activePointer!==undefined||touches.size)return;
    if(p.x>=1334&&p.x<=1360&&p.y>=75&&p.y<=979){scrolling=true;const max=Math.max(0,layout.height-viewport.h),h=thumbHeight(),top=80+(894-h)*(max?state.scroll/max:0);grab=p.y>=top&&p.y<top+h?p.y-top:h/2;scrollTo(p.y);}
    else if(p.x>=597&&p.x<=1322&&p.y>=75&&p.y<=979){dragging=true;input.focus({preventScroll:true});pick(event,event.shiftKey);}
    else return;
    activePointer=event.pointerId;canvas.setPointerCapture(event.pointerId);event.preventDefault();
  });
  canvas.addEventListener('pointermove',event=>{
    if(touches.has(event.pointerId)){
      touches.set(event.pointerId,point(event).y);
      if(touchGesture){if(touches.size>=2){const next=average(),max=Math.max(0,layout.height-viewport.h);update(doc,{...state,scroll:Math.max(0,Math.min(max,state.scroll+centroid-next))},false);centroid=next;}return;}
    }
    if(event.pointerId!==activePointer)return;
    if(dragging)pick(event,true);else if(scrolling)scrollTo(point(event).y);
  });
  for(const name of ['pointerup','pointercancel','lostpointercapture'] as const)canvas.addEventListener(name,event=>{
    if(touches.delete(event.pointerId)){if(touches.size>=2)centroid=average();if(!touches.size)touchGesture=false;}
    if(event.pointerId===activePointer){dragging=scrolling=false;activePointer=undefined;}
  });
  canvas.addEventListener('wheel',event=>{event.preventDefault();const max=Math.max(0,layout.height-viewport.h);update(doc,{...state,scroll:Math.max(0,Math.min(max,state.scroll+event.deltaY*(event.deltaMode===1?font.lineHeight:event.deltaMode===2?viewport.h:canvas.height/canvas.getBoundingClientRect().height)))},false);},{passive:false});
  render();
}
