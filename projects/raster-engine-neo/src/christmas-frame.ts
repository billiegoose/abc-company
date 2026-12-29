import { decodeFrame } from './frame-decoder';
import { christmasPalette } from './christmas';

// Palette indices encode depth, not just RGB. Repeated RGB values are intentional.
const colors = [0,1,2,3,4, 2,3,9,1, 5,10, 4,5,8,9, 4,5, 16,12,9, 7,17,16,19,9,19,9,10,19,16,22,20,23,16,9,7,9, 22,23,25, 7,10,19,25,21, 22,25,27,23, 10];
export const christmasFramePalette = Uint32Array.from(Array.from({length:64},(_,i)=>christmasPalette[colors[i] ?? 10]));

type Primitive = {x:number;y:number;words:number[]};
export function createChristmasFrame(width:number,height:number) {
  const W=480,H=270;
  const sx=(x:number)=>Math.ceil(x*width/W), sy=(y:number)=>Math.ceil(y*height/H);
  const curves:Uint16Array[]=[Uint16Array.of(0)];
  const curveKeys=new Map<string,number>([['',0]]);
  const glyphs:number[]=[], ids:number[]=[], dictionary:number[]=[];
  const glyphKeys=new Map<string,number>(), rowKeys=new Map<string,number>();
  let halfwords=0;
  const staticPrimitives:Primitive[]=[];
  let target=staticPrimitives;
  function profile(offsets:number[]) {
    const key=offsets.join(','); let id=curveKeys.get(key);
    if(id===undefined){id=curves.length;if(id>=1024)throw Error('curve capacity');curveKeys.set(key,id);curves.push(Uint16Array.of(offsets.length,...offsets));}return id;
  }
  const resource=(id:number,c:number)=>((id&0x300)<<6)|(c<<8)|(id&255);
  function shape(x:number,y:number,w:number,h:number,c:number,id=0,k=0) {
    if(w<=0||h<=0||x>=width||y>=height)return;
    if(x<0||y<0)throw Error('unclipped shape');
    target.push({x,y,words:[0x8000|x,resource(id,c),(k<<12)|w,h]});
  }
  function rect(x:number,y:number,w:number,h:number,c:number) {
    const a=Math.max(0,sx(x)),b=Math.min(width,sx(x+w)),t=Math.max(0,sy(y)),u=Math.min(height,sy(y+h));shape(a,t,b-a,u-t,c);
  }
  // Symmetric profiles represent triangles and discs with one shape whenever
  // their bounding box is on screen. Edge-crossing profiles use clipped bands.
  function silhouette(cx:number,y:number,extents:number[],c:number,disc=false) {
    const radius=Math.max(...extents), left=sx(cx-radius),right=sx(cx+radius+1),top=sy(y),bottom=sy(y+extents.length);
    if(left<0||right>width||top<0||bottom>height){
      for(let j=0;j<extents.length;j++)rect(cx-extents[j],y+j,2*extents[j]+1,1,c);return;
    }
    const offsets=Array.from({length:bottom-top},(_,j)=>sx(cx-extents[Math.min(extents.length-1,Math.floor((top+j)*H/height)-y)])-left);
    // At integer scale both edges have identical insets. At other scales,
    // retain exact geometry with horizontal bands if rounding is asymmetric.
    if(offsets.some((v,j)=>v!==right-sx(cx+extents[Math.min(extents.length-1,Math.floor((top+j)*H/height)-y)]+1))){for(let j=0;j<extents.length;j++)rect(cx-extents[j],y+j,2*extents[j]+1,1,c);return;}
    if(disc){const n=Math.floor(offsets.length/2);if(offsets.every((v,j)=>v===offsets[offsets.length-1-j]) && (offsets.length%2===0||offsets[n]===0)){shape(left,top,right-left,bottom-top,c,profile(offsets.slice(0,n)),15);return;}}
    if(!disc){shape(left,top,right-left,bottom-top,c,profile(offsets),12);return;}
    for(let j=0;j<extents.length;j++)rect(cx-extents[j],y+j,2*extents[j]+1,1,c);
  }
  const disc=(x:number,y:number,r:number,c:number)=>silhouette(x,y-r,Array.from({length:2*r+1},(_,j)=>Math.floor(Math.sqrt(r*r-(j-r)**2))),c,true);
  const triangle=(x:number,y:number,w:number,h:number,c:number)=>silhouette(x,y,Array.from({length:h},(_,j)=>Math.floor(w*j/h/2)),c);
  function bitmapRow(bits:number,w:number){
    const wide=w>16,key=`${wide}:${bits>>>0}`;let id=rowKeys.get(key);if(id!==undefined)return id;
    if(wide && halfwords%2)halfwords++;
    id=halfwords;halfwords+=wide?2:1;rowKeys.set(key,id);
    const word=id>>>1;dictionary[word]=((dictionary[word]??0)|(bits<<((id&1)*16)))>>>0;return id;
  }
  function glyph(x:number,y:number,w:number,h:number,rows:number[],c:number){
    if(w<=0||h<=0)return;
    if(w>32||h>32)throw Error('glyph dimensions');
    const key=`${w}:${h}:${rows.join(',')}`;let id=glyphKeys.get(key);
    if(id===undefined){id=glyphs.length;glyphKeys.set(key,id);glyphs.push(((h&31)<<24)|((w&31)<<16)|ids.length);for(const bits of rows)ids.push(bitmapRow(bits,w));}
    target.push({x,y,words:[0x4000|x,resource(id,c)]});
  }
  function flake(x:number,y:number,size:number,c:number){
    const r=size-1, left=Math.max(0,sx(x-r)),right=Math.min(width,sx(x+r+1)),top=Math.max(0,sy(y-r)),bottom=Math.min(height,sy(y+r+1));
    // Tile oversized glyphs (only relevant at unusually large viewport scales).
    for(let ty=top;ty<bottom;ty+=32)for(let tx=left;tx<right;tx+=32){const w=Math.min(32,right-tx),h=Math.min(32,bottom-ty),rows:number[]=[];
      for(let j=0;j<h;j++){let bits=0;for(let i=0;i<w;i++){const dx=Math.floor((tx+i)*W/width)-x,dy=Math.floor((ty+j)*H/height)-y;if((dx===0&&dy===0)||(size>1&&Math.abs(dx)+Math.abs(dy)===1)||(size>2&&Math.abs(dx)===2&&Math.abs(dy)===2))bits|=1<<i;}rows.push(bits>>>0);}glyph(tx,ty,w,h,rows,c);
    }
  }
  let seed=0xdec25;const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return(seed>>>0)/4294967296;};
  for(let y=0;y<H;y+=39)rect(0,y,W,Math.min(39,H-y),Math.min(4,Math.floor(y/39)));
  disc(374,52,27,5);disc(374,52,23,6);disc(374,52,19,7);disc(381,47,17,8);
  // Stars are small shapes so they never require mixed-color glyph composition.
  for(let i=0;i<100;i++){const x=Math.floor(random()*W),y=Math.floor(random()*140);rect(x,y,1,1,random()<.2?10:9);}
  for(const [color,ridge] of [[11,(x:number)=>Math.floor(122+19*Math.sin(x*.018)+13*Math.sin(x*.047))],[12,(x:number)=>Math.floor(155+13*Math.sin(x*.023+2)+7*Math.sin(x*.066))],[13,(x:number)=>Math.floor(204+8*Math.sin(x*.022))]] as const){
    for(let x=0;x<W;){const y=ridge(x);let end=x+1;while(end<W&&ridge(end)===y)end++;rect(x,y,end-x,H-y,color);if(color===13)rect(x,y,end-x,3,14);x=end;}
  }
  const pine=(x:number,y:number,h:number,far=false)=>{rect(x-2,y+h-9,5,12,far?15:17);for(let i=0;i<3;i++){const top=y+Math.floor(i*h*.21),th=Math.floor(h*.57),tw=Math.floor(h*(.36+i*.13));triangle(x,top,tw,th,far?15:18);triangle(x,top,Math.floor(tw*.8),Math.floor(th*.55),far?16:19);}};
  for(let x=8;x<W;x+=19)pine(x,137+Math.floor(random()*20),35+Math.floor(random()*30),true);
  pine(45,119,100);pine(102,151,67);pine(421,118,105);pine(464,150,80);
  rect(181,166,117,65,20);rect(188,165,104,62,21);for(let y=174;y<227;y+=8)rect(188,y,104,1,22);
  rect(267,124,12,37,23);rect(265,122,16,4,24);triangle(240,118,137,57,25);triangle(240,114,145,52,26);rect(169,164,143,5,27);
  rect(228,193,22,34,28);rect(231,196,16,31,29);rect(243,210,2,2,30);
  for(const x of [199,260]){rect(x-3,181,24,24,31);rect(x,184,18,18,32);rect(x+8,184,2,18,33);rect(x,192,18,2,33);rect(x-3,205,24,3,34);}
  rect(223,227,32,3,35);rect(219,230,40,3,36);
  pine(139,136,90);disc(139,136,3,37);rect(138,130,3,13,38);rect(133,135,13,3,38);
  for(const [x,y] of [[135,156],[145,168],[127,178],[150,190],[123,202],[140,208],[157,207]])disc(x,y,2,(x+y)%2?39:37);
  disc(343,224,14,40);disc(342,221,13,41);disc(342,202,9,41);rect(331,192,22,3,42);rect(336,184,13,9,42);rect(336,190,13,2,43);rect(338,200,2,2,42);rect(345,200,2,2,42);rect(344,204,8,2,44);rect(333,210,19,3,43);rect(348,212,4,9,43);for(let y=215;y<245;y+=8)rect(341,y,2,2,42);
  const flakes=Array.from({length:170},(_,i)=>({x:random()*W,y:random()*H,speed:.13+random()*.43+(i<30?.35:0),phase:random()*Math.PI*2,size:i<12?3:i<40?2:1,unused:i<40?0:random()}));
  function encode(frame:number){
    target=[];for(let i=0;i<17;i++)rect(176+i*8,171+(i%2),1,1,45+(i+Math.floor(frame/24))%4);
    for(const f of flakes){const y=Math.floor((f.y+frame*f.speed)%H),x=Math.floor(((f.x+frame*.09+Math.sin(frame*.018+f.phase)*8)%W+W)%W);flake(x,y,f.size,49);}
    const primitives=[...staticPrimitives,...target].sort((a,b)=>a.y-b.y||a.x-b.x),words:number[]=[];
    for(let i=0;i<primitives.length;){const y=primitives[i].y;let g=0,s=0;const start=i;while(i<primitives.length&&primitives[i].y===y){const isGlyph=primitives[i].words.length===2;if(isGlyph?g===1023:s===255)break;if(isGlyph)g++;else s++;i++;}words.push(y|((g&0x300)<<3),((g&255)<<8)|s);for(let j=start;j<i;j++)words.push(...primitives[j].words);}
    if(glyphs.length>1024||ids.length>65536||dictionary.length>32768)throw Error('bitmap capacity');
    return {program:Uint16Array.from(words),curves,glyphs:Uint32Array.from(glyphs),bitmapRowIds:Uint16Array.from(ids),bitmapRows:Uint32Array.from(dictionary),shapeCount:primitives.filter(p=>p.words.length===4).length,glyphCount:primitives.filter(p=>p.words.length===2).length};
  }
  function update(frame:number){const f=encode(frame);return Array.from(decodeFrame(f.program,f.curves,f.glyphs,f.bitmapRowIds,f.bitmapRows,width,height));}
  return {encode,update};
}
