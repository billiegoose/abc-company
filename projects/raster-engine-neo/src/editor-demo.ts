import {mappings,type Action} from './applications/text-editor/views/editor/mappings';
import {resolveKey} from 'anana:input';
import {createFragmentRenderer} from './fragment-renderer';
import {decodeFont} from '../../font/src/rfv2';
import {createSandbox} from './system/sandbox';
import type {Document,EditCapability,EditAction} from './applications/text-editor/contract';
import type * as View from './applications/text-editor/views/editor/functions';
import type {Fragment} from './rect-text';
import {layoutText} from '../../font/src/text-layout';
const viewport={x:715,y:77,w:562,h:900};
import {palette} from 'anana:presentation';

export async function startEditor(canvas:HTMLCanvasElement,status:HTMLOutputElement){
  const fetchSource=async(path:string)=>{const response=await fetch(path);if(!response.ok)throw Error(`Unable to load ${path}`);return response.text();};
  const [documentSource,viewSource,fontResponse]=await Promise.all([fetchSource('/document-endpoint.js'),fetchSource('/view-endpoint.js'),fetch('/editor-font.bin')]);
  const fontBytes=new Uint8Array(await fontResponse.arrayBuffer()),font=decodeFont(fontBytes,32);
  const [documents,views]=await Promise.all([createSandbox(documentSource),createSandbox(viewSource)]);
  type State=View.EditorState;
  type Layout=ReturnType<typeof layoutText>;
  const call=<T>(name:string,...args:unknown[])=>views.invoke<T>(name,...args);
  const makeDocument=(text:string)=>documents.invoke<Document>('document',text);
  const initialState=()=>call<State>('initialState');
  const replace=(...args:Parameters<typeof View.replace>)=>call<ReturnType<typeof View.replace>>('replace',...args);
  const erase=(...args:Parameters<typeof View.erase>)=>call<ReturnType<typeof View.erase>>('erase',...args);
  const move=(...args:Parameters<typeof View.move>)=>call<State>('move',...args);
  const reveal=(...args:Parameters<typeof View.reveal>)=>call<State>('reveal',...args);
  const offsetAt=(...args:Parameters<typeof View.offsetAt>)=>call<number>('offsetAt',...args);
  const selectedText=(...args:Parameters<typeof View.selectedText>)=>call<string>('selectedText',...args);
  const selectAll=(...args:Parameters<typeof View.selectAll>)=>call<State>('selectAll',...args);
  const setCaret=(...args:Parameters<typeof View.setCaret>)=>call<State>('setCaret',...args);
  const scroll=(...args:Parameters<typeof View.scroll>)=>call<State>('scroll',...args);
  const selectWord=(...args:Parameters<typeof View.selectWord>)=>call<State>('selectWord',...args);
  const selectLine=(...args:Parameters<typeof View.selectLine>)=>call<State>('selectLine',...args);
  const renderEditor=(doc:Document,state:State,layout:Layout)=>call<Fragment>('render',doc,state,{width:canvas.width,height:canvas.height,palette},fontBytes,layout);
  let queue=Promise.resolve();
  const enqueue=(work:()=>Promise<void>)=>{queue=queue.then(work).catch(error=>{status.value=String(error);});};
  let doc=await makeDocument(JSON.stringify({width:1920,height:1080,shapes:[{id:1,x:0,y:49,w:1920,h:1,radius:0,layerId:'layer-1'},{id:2,x:22,y:48,w:120,h:2,radius:0,layerId:'layer-9'}]},null,2).toUpperCase()+'\n');
  let state=await initialState(),layout=layoutText(doc.text,font,viewport.w);
  const renderFragment=createFragmentRenderer(canvas,palette,[font]);
  let pending=false,selectionText='';
  function render(){
    if(pending)return;
    pending=true;
    requestAnimationFrame(async()=>{
      pending=false;
      try{
        const start=performance.now(),fragment=await renderEditor(doc,state,layout);
        renderFragment(fragment);status.value=`Editor · ${layout.lines.length} lines · ${(performance.now()-start).toFixed(1)} ms`;
      }catch(error){status.value=String(error);}
    });
  }
  const input=document.createElement('textarea');
  input.setAttribute('aria-label','Text editor input');input.autocapitalize='off';input.spellcheck=false;
  input.style.cssText='position:fixed;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none;';
  (canvas.closest('main')??document.body).append(input);
  document.addEventListener('fullscreenchange',()=>input.focus({preventScroll:true}));
  document.querySelector('#fullscreen')?.addEventListener('click',()=>input.focus({preventScroll:true}));
  canvas.setAttribute('aria-label','ANANA text editor');canvas.style.touchAction='none';
  async function update(nextDoc=doc,nextState=state,follow=true){
    if(nextDoc!==doc){doc=nextDoc;layout=layoutText(doc.text,font,viewport.w);}
    state=follow?await reveal(nextState,layout):Object.freeze(nextState);selectionText=await selectedText(doc,state);void render();
  }
  // Temporary host-owned binding. Replace with the broker's capability table later.
  const editCapability:EditCapability=Object.freeze({handle:1});
  async function dispatchEdit(action:EditAction){
    if(action?.capability?.handle!==editCapability.handle||!Array.isArray(action.args)||action.args.length!==3)throw Error('Denied edit capability');
    const [start,end,text]=action.args;
    if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||typeof text!=='string')throw Error('Malformed edit action');
    const next=await documents.invoke<Document>('replace',doc,start,end,text);
    const nextState=await call<State>('afterEdit',next,state,action);
    await update(next,nextState);
  }
  async function insert(text:string){await dispatchEdit(await replace(state,text,editCapability));}
  input.addEventListener('focus',()=>enqueue(()=>update(doc,{...state,focused:true},false)));
  input.addEventListener('blur',()=>enqueue(()=>update(doc,{...state,focused:false},false)));
  async function invoke(action:Action){
    switch(action.name){
      case 'selectAll':await update(doc,await selectAll(doc,state));break;
      case 'move':await update(doc,await move(doc,state,layout,action.direction,action.extend));break;
      case 'erase':await dispatchEdit(await erase(doc,state,action.backward,editCapability));break;
      case 'replace':await insert(action.text);break;
    }
  }
  input.addEventListener('keydown',event=>{
    if(event.isComposing)return;
    const action=resolveKey(mappings,{key:event.key,primary:event.metaKey||event.ctrlKey,shift:event.shiftKey,alt:event.altKey});
    if(action){event.preventDefault();enqueue(()=>invoke(action));}
  });
  input.addEventListener('input',event=>{if((event as InputEvent).isComposing)return;const text=input.value;if(text)enqueue(()=>insert(text));input.value='';});
  input.addEventListener('compositionend',event=>{if(event.data){const text=event.data;enqueue(()=>insert(text));}input.value='';});
  input.addEventListener('copy',event=>{event.preventDefault();event.clipboardData?.setData('text/plain',selectionText);});
  input.addEventListener('cut',event=>{event.preventDefault();event.clipboardData?.setData('text/plain',selectionText);if(state.anchor!==state.caret)enqueue(()=>insert(''));});
  input.addEventListener('paste',event=>{event.preventDefault();const text=event.clipboardData?.getData('text/plain')??'';enqueue(()=>insert(text));});
  const point=(event:PointerEvent)=>{const r=canvas.getBoundingClientRect();return {x:(event.clientX-r.left)*canvas.width/r.width,y:(event.clientY-r.top)*canvas.height/r.height};};
  let dragging=false,scrolling=false;
  const thumbHeight=()=>Math.max(32,Math.floor(894*Math.min(1,viewport.h/layout.height)));
  let grab=0;
  const scrollTo=async(y:number)=>{const travel=894-thumbHeight();await update(doc,{...state,scroll:travel>0?Math.round(Math.max(0,Math.min(1,(y-80-grab)/travel))*Math.max(0,layout.height-viewport.h)):0},false);};
  async function hit(event:PointerEvent){const p=point(event),row=Math.max(0,Math.min(layout.lines.length-1,Math.floor((Math.round(state.scroll)+p.y-viewport.y)/font.lineHeight)));return {row,x:p.x-viewport.x,caret:await offsetAt(doc,layout,p.x-viewport.x,row)};}
  async function pick(event:PointerEvent,extend:boolean){await update(doc,await setCaret(state,(await hit(event)).caret,extend));}
  let clickCount=0,lastClickTime=-Infinity,lastClickX=0,lastClickY=0;
  let selectionMode=1,selectionOrigin=state;
  async function selectAt(event:PointerEvent,mode:number){
    const {row,x,caret}=await hit(event),line=layout.lines[row];
    const glyph=line.glyphs.findLast(g=>g.x<=x);
    return mode===2?selectWord(doc,state,glyph?.start??caret):selectLine(doc,state,line.start);
  }
  const touches=new Map<number,number>();
  let touchGesture=false,centroid=0,activePointer:number|undefined;
  let beforeTouch=state;
  const average=()=>[...touches.values()].reduce((a,b)=>a+b,0)/touches.size;
  canvas.addEventListener('pointerdown',event=>{
    event.preventDefault();
    if(event.pointerType==='touch'||event.button===0)canvas.setPointerCapture(event.pointerId);
    enqueue(async()=>{
    const p=point(event);
    if(event.pointerType==='touch'){
      if(!touches.size){beforeTouch=state;touchGesture=false;}
      touches.set(event.pointerId,p.y);

      event.preventDefault();
      if(touches.size>=2){
        if(!touchGesture)await update(doc,{...state,anchor:beforeTouch.anchor,caret:beforeTouch.caret,preferredX:beforeTouch.preferredX,scroll:beforeTouch.scroll},false);
        touchGesture=true;dragging=scrolling=false;activePointer=undefined;centroid=average();return;
      }
      if(touchGesture)return;
    }else if(activePointer!==undefined||touches.size||event.button!==0)return;
    if(p.x>=1334&&p.x<=1360&&p.y>=75&&p.y<=979){scrolling=true;const max=Math.max(0,layout.height-viewport.h),h=thumbHeight(),top=80+(894-h)*(max?state.scroll/max:0);grab=p.y>=top&&p.y<top+h?p.y-top:h/2;await scrollTo(p.y);}
    else if(p.x>=597&&p.x<=1322&&p.y>=75&&p.y<=979){dragging=true;input.focus({preventScroll:true});
      const consecutive=event.pointerType==='mouse'&&!event.shiftKey&&event.timeStamp-lastClickTime<=500&&Math.hypot(event.clientX-lastClickX,event.clientY-lastClickY)<=5;
      clickCount=consecutive?clickCount%3+1:1;
      lastClickTime=event.pointerType==='mouse'&&!event.shiftKey?event.timeStamp:-Infinity;lastClickX=event.clientX;lastClickY=event.clientY;
      selectionMode=clickCount;
      if(selectionMode===1)await pick(event,event.shiftKey);else await update(doc,await selectAt(event,selectionMode),false);
      selectionOrigin=state;}
    else return;
    activePointer=event.pointerId;
    });
  });
  canvas.addEventListener('pointermove',event=>{enqueue(async()=>{
    if(touches.has(event.pointerId)){
      touches.set(event.pointerId,point(event).y);
      if(touchGesture){if(touches.size>=2){const next=average(),max=Math.max(0,layout.height-viewport.h);await update(doc,await scroll(state,layout,centroid-next),false);centroid=next;}return;}
    }
    if(event.pointerId!==activePointer)return;
    if(dragging){
      if(Math.hypot(event.clientX-lastClickX,event.clientY-lastClickY)>5)lastClickTime=-Infinity;
      if(selectionMode===1)await pick(event,true);
      else {
        const next=await selectAt(event,selectionMode);
        const a=Math.min(selectionOrigin.anchor,selectionOrigin.caret),b=Math.max(selectionOrigin.anchor,selectionOrigin.caret);
        await update(doc,{...state,anchor:next.anchor<a?b:a,caret:next.anchor<a?next.anchor:Math.max(b,next.caret),preferredX:undefined},false);
      }
    }else if(scrolling)await scrollTo(point(event).y);
  });});
  for(const name of ['pointerup','pointercancel','lostpointercapture'] as const)canvas.addEventListener(name,event=>{enqueue(async()=>{
    if(touches.delete(event.pointerId)){if(touches.size>=2)centroid=average();if(!touches.size)touchGesture=false;}
    if(event.pointerId===activePointer){dragging=scrolling=false;activePointer=undefined;}
  });});
  canvas.addEventListener('wheel',event=>{event.preventDefault();const amount=event.deltaY*(event.deltaMode===1?font.lineHeight:event.deltaMode===2?viewport.h:canvas.height/canvas.getBoundingClientRect().height);enqueue(async()=>{await update(doc,await scroll(state,layout,amount),false);});},{passive:false});
  render();
}
