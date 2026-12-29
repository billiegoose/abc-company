import {decodeFont} from '../../font/src/rfv2';
import {newGame,aim,action,tick,tickSeconds,shapeGame,palette,button} from './breakout';
import {encodeScene,lowerScene} from './rect-text';
import {createWasmFrameDecoder} from './wasm-frame-decoder';
import {createWasmDecoder,supportsWasmSimd} from './wasm-decoder';
import {createFramebufferPresenter} from './presenter';
import {decodeScanline} from './scanline-decoder';
export async function startBreakout(canvas:HTMLCanvasElement,status:HTMLOutputElement){
 const response=await fetch('/editor-font.bin');if(!response.ok)throw Error('Unable to load font');const font=decodeFont(new Uint8Array(await response.arrayBuffer()),32);
 let best=0;try{best=Math.max(0,Math.min(2520,Number(localStorage.getItem('breakout-best'))||0));}catch{}
 let game=newGame(best),drawn:typeof game|undefined,simd:ReturnType<typeof createWasmDecoder>|undefined;
 const presenter=createFramebufferPresenter(canvas,Uint32Array.from([...palette,...Array(64-palette.length).fill(0xfff)])),decoder=createWasmFrameDecoder(canvas.width,canvas.height),pixels=new Uint8Array(canvas.width*canvas.height),hasSimd=supportsWasmSimd();
 canvas.style.touchAction='none';canvas.setAttribute('aria-label','Breakout. Drag to move the paddle, or use arrow keys. Space launches or pauses.');canvas.tabIndex=0;
 const keys=new Set<string>();let pointer:number|undefined,previous=0,accumulator=0;
 const point=(e:PointerEvent)=>{const r=canvas.getBoundingClientRect();return {x:(e.clientX-r.left)*1280/r.width,y:(e.clientY-r.top)*720/r.height};};
 canvas.addEventListener('pointerdown',e=>{if(pointer!==undefined||e.button!==0)return;const p=point(e);canvas.focus({preventScroll:true});e.preventDefault();if(p.x>=button.x&&p.x<=button.x+button.w&&p.y>=button.y&&p.y<=button.y+button.h){game=action(game);return;}if(p.y>=130&&p.y<=650){pointer=e.pointerId;canvas.setPointerCapture(pointer);game=aim(game,p.x);if(game.phase==='ready')game=action(game);}});
 canvas.addEventListener('pointermove',e=>{if(e.pointerId===pointer||(e.pointerType==='mouse'&&pointer===undefined&&game.phase==='playing'))game=aim(game,point(e).x);});
 for(const name of ['pointerup','pointercancel','lostpointercapture'] as const)canvas.addEventListener(name,e=>{if(e.pointerId===pointer)pointer=undefined;});
 window.addEventListener('keydown',e=>{if(e.target instanceof HTMLAnchorElement||e.target instanceof HTMLButtonElement)return;if(['ArrowLeft','ArrowRight',' ','Enter','Escape'].includes(e.key)){e.preventDefault();if(e.key==='ArrowLeft'||e.key==='ArrowRight')keys.add(e.key);else if(!e.repeat&&(e.key!=='Escape'||game.phase==='playing'||game.phase==='paused'))game=action(game);}});
 window.addEventListener('keyup',e=>keys.delete(e.key));
 function suspend(){keys.clear();pointer=undefined;previous=accumulator=0;if(game.phase==='playing')game=action(game);}
 window.addEventListener('blur',suspend);document.addEventListener('visibilitychange',()=>{if(document.hidden)suspend();});
 function frame(now:number){
  try{
   if(!document.hidden){accumulator+=previous?Math.min(.05,(now-previous)/1000):0;previous=now;
    while(accumulator>=tickSeconds){const direction=Number(keys.has('ArrowRight'))-Number(keys.has('ArrowLeft'));if(direction)game=aim(game,game.paddle+direction*650*tickSeconds);game=tick(game);accumulator-=tickSeconds;}
    if(game!==drawn){const start=performance.now(),fragment=shapeGame(game),programs=decoder.decode(lowerScene(encodeScene(canvas.width,canvas.height,palette,[font],fragment.shapes,fragment.texts)));
     if(hasSimd){if(!simd)simd=createWasmDecoder(canvas.width,canvas.height,programs,true);else simd.updatePrograms(programs);simd.decode(y=>y);presenter.upload(simd.pixels);}else{for(let y=0;y<canvas.height;y++){const row=pixels.subarray(y*canvas.width,(y+1)*canvas.width);decodeScanline(programs[y],row,new DataView(row.buffer,row.byteOffset,row.byteLength));}presenter.upload(pixels);}
     presenter.draw();drawn=game;status.value=`Breakout · ${(performance.now()-start).toFixed(1)} ms`;if(game.best>best){best=game.best;try{localStorage.setItem('breakout-best',String(best));}catch{}}
    }
   }else previous=accumulator=0;
  }catch(error){status.value=String(error);return;}
  requestAnimationFrame(frame);
 }
 requestAnimationFrame(frame);
}
