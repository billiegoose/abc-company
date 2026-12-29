import type {Rect,Text} from './rect-text';
// Original scene coordinates, scaled to the native 1080p raster.
export const court=Object.freeze({left:90,right:1190,top:130,bottom:650,paddleY:628,paddleWidth:180,paddleHeight:18,radius:7});
export const bricks=Object.freeze(Array.from({length:72},(_,i)=>Object.freeze({x:140+i%12*84,y:170+Math.floor(i/12)*36,w:76,h:28,layer:10+Math.floor(i/12)})));
export type Game=Readonly<{paddle:number;x:number;y:number;vx:number;vy:number;remaining:readonly boolean[];score:number;best:number;lives:number;phase:'ready'|'playing'|'paused'|'won'|'lost'}>;
const clamp=(x:number,a:number,b:number)=>Math.max(a,Math.min(b,x));
export function newGame(best=0):Game{return Object.freeze({paddle:640,x:640,y:613,vx:0,vy:0,remaining:Object.freeze(bricks.map(()=>true)),score:0,best,lives:3,phase:'ready'});}
export function aim(g:Game,x:number):Game{const paddle=clamp(x,court.left+90,court.right-90);return Object.freeze({...g,paddle,...(g.phase==='ready'?{x:paddle}: {})});}
export function action(g:Game):Game{switch(g.phase){case 'won':case 'lost':return newGame(g.best);case 'ready':return Object.freeze({...g,phase:'playing',vx:180,vy:-340});case 'playing':return Object.freeze({...g,phase:'paused'});case 'paused':return Object.freeze({...g,phase:'playing'});}}
// Fixed 240 Hz physics: maximum displacement is smaller than the ball radius.
export const tickSeconds=1/240;
export function tick(g:Game):Game{
 if(g.phase!=='playing')return g;
 const r=court.radius;let {x,y,vx,vy,score,best,lives}=g;let remaining=g.remaining;
 const ox=x,oy=y;x+=vx*tickSeconds;y+=vy*tickSeconds;
 if(x<court.left+r){x=court.left+r;vx=Math.abs(vx);}if(x>court.right-r){x=court.right-r;vx=-Math.abs(vx);}if(y<court.top+r){y=court.top+r;vy=Math.abs(vy);}
 if(vy>0&&oy+r<=court.paddleY&&y+r>=court.paddleY&&Math.abs(x-g.paddle)<=90+r){
  y=court.paddleY-r;const angle=clamp((x-g.paddle)/90,-1,1)*1.05;const speed=Math.min(650,Math.max(385,Math.hypot(vx,vy)*1.025));vx=Math.sin(angle)*speed;vy=-Math.cos(angle)*speed;
 }
 for(let i=0;i<bricks.length;i++){
  if(!remaining[i])continue;const b=bricks[i];if(x+r<=b.x||x-r>=b.x+b.w||y+r<=b.y||y-r>=b.y+b.h)continue;
  const next=[...remaining];next[i]=false;remaining=Object.freeze(next);score+=(6-Math.floor(i/12))*10;best=Math.max(best,score);
  if(oy+r<=b.y){y=b.y-r;vy=-Math.abs(vy);}else if(oy-r>=b.y+b.h){y=b.y+b.h+r;vy=Math.abs(vy);}else if(ox+r<=b.x){x=b.x-r;vx=-Math.abs(vx);}else if(ox-r>=b.x+b.w){x=b.x+b.w+r;vx=Math.abs(vx);}else{vy=-vy;y=vy<0?b.y-r:b.y+b.h+r;}
  break;
 }
 if(!remaining.some(Boolean))return Object.freeze({...g,x,y,vx,vy,score,best,remaining,phase:'won'});
 if(y-r>court.bottom){lives--;return Object.freeze({...g,x:g.paddle,y:613,vx:0,vy:0,score,best,remaining,lives,phase:lives?'ready':'lost'});}
 return Object.freeze({...g,x,y,vx,vy,score,best,remaining});
}
export const palette=Object.freeze(Array.from({length:32},(_,i)=>(({0:0x011,1:0x011,2:0x347,3:0x122,10:0xf56,11:0xf94,12:0xfc3,13:0x8c2,14:0x18c,15:0x649,20:0xeee,21:0xfff,24:0x347,25:0x122,30:0xeef,31:0xfc3} as Record<number,number>)[i]??0xfff)));
export const button=Object.freeze({x:950,y:664,w:240,h:48});
export function shapeGame(g:Game):Readonly<{shapes:readonly Rect[];texts:readonly Text[]}>{
 const shapes:Rect[]=[],texts:Text[]=[];const px=(v:number)=>Math.round(v*1.5);
 const rect=(x:number,y:number,w:number,h:number,layer:number,radius=0)=>shapes.push(Object.freeze({x:px(x),y:px(y),w:px(w),h:px(h),layer,radius:px(radius)}));
 const text=(x:number,y:number,w:number,h:number,layer:number,text:string)=>texts.push(Object.freeze({x:px(x),y:px(y),w:px(w),h:px(h),layer,text}));
 rect(0,0,1280,720,1);rect(70,110,20,560,2,10);rect(1190,110,20,560,2,10);rect(70,110,1140,20,2,10);rect(90,130,1100,520,3);
 bricks.forEach((b,i)=>{if(g.remaining[i])rect(b.x,b.y,b.w,b.h,b.layer,6);});
 rect(g.paddle-90,628,180,18,20,9);if(g.phase!=='lost')rect(g.x-7,g.y-7,14,14,21,7);
 text(96,28,220,72,30,`SCORE\n${String(g.score).padStart(6,'0')}`);text(476,28,320,72,30,`HI SCORE\n${String(g.best).padStart(6,'0')}`);text(1010,28,160,72,30,`LIVES\n${String(g.lives).padStart(2,'0')}`);
 text(140,676,280,40,31,'BREAKOUT');text(440,676,480,40,30,'DRAG TO MOVE / ARROWS');
 rect(button.x,button.y,button.w,button.h,24,10);rect(button.x+2,button.y+2,button.w-4,button.h-4,25,8);
 text(button.x+18,button.y+13,button.w-36,32,31,({ready:'LAUNCH',playing:'PAUSE',paused:'RESUME',won:'NEW GAME',lost:'TRY AGAIN'})[g.phase]);
 if(g.phase==='won'||g.phase==='lost'||g.phase==='paused'){rect(440,430,400,84,24,12);rect(442,432,396,80,25,10);text(466,451,350,40,31,g.phase==='won'?'YOU WIN!':g.phase==='lost'?'GAME OVER':'PAUSED');}
 return Object.freeze({shapes:Object.freeze(shapes),texts:Object.freeze(texts)});
}
