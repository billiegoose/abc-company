import type {Font} from '../../font/src/rfv2';
import {layoutText} from '../../font/src/text-layout';
export type Radius=number|readonly number[];
type Geometry=Readonly<{x:number;y:number;w:number;h:number;layer:number}>;
export type Rect=Geometry & Readonly<{radius?:Radius}>;
export type Text=Geometry & Readonly<{text:string|Uint8Array;font?:number}>;
export type Fragment=Readonly<{shapes:readonly Rect[];texts:readonly Text[]}>;
export type SceneIR=Readonly<{width:number;height:number;program:Uint8Array;palette:readonly number[];text:Uint8Array;fonts:readonly Font[]}>;
export function encodeScene(width:number,height:number,palette:readonly number[],fonts:readonly Font[],shapes:readonly Rect[],texts:readonly Text[]):SceneIR {
  if(!Number.isInteger(width)||width<1||width>1920||!Number.isInteger(height)||height<1||height>1080||palette.length<1||palette.length>64||fonts.length>256||palette.some(c=>!Number.isInteger(c)||c<0||c>4095))throw Error('Invalid scene resources');
  const program=new Uint8Array(16*(shapes.length+texts.length)),pool:number[]=[],strings=new Map<string,number>();
  let index=0;
  function record(fields:readonly (readonly [number,number])[]){let word=0n,shift=0n;for(const [v,n] of fields){if(!Number.isInteger(v)||v<0||v>=2**n)throw Error(`Invalid u${n}: ${v}`);word|=BigInt(v)<<shift;shift+=BigInt(n);}for(let i=0;i<16;i++){program[index++]=Number(word&255n);word>>=8n;}}
  function geometry(op:number,r:Geometry):[number,number][]{if(r.layer<1||r.layer>=palette.length||r.x< -32768||r.x>32767||r.y< -32768||r.y>32767||!Number.isInteger(r.x)||!Number.isInteger(r.y))throw Error('Invalid geometry');return [[op,2],[r.layer,6],[r.x&65535,16],[r.y&65535,16],[r.w,16],[r.h,16]];}
  for(const r of shapes){const raw=r.radius??0;let a=typeof raw==='number'?[raw]:Array.from(raw);if(a.length===1)a=[a[0],a[0],a[0],a[0]];else if(a.length===2)a=[a[0],a[1],a[0],a[1]];else if(a.length===3)a=[a[0],a[1],a[2],a[1]];if(a.length!==4||a.some(v=>!Number.isFinite(v)))throw Error('Invalid radii');a=a.map(v=>Math.max(0,Math.round(v)));const [tl,tr,br,bl]=a;const scale=Math.min(1,...[[tl+tr,r.w],[bl+br,r.w],[tl+bl,r.h],[tr+br,r.h]].filter(([s])=>s>0).map(([s,l])=>l/s));record([...geometry(0,r),...a.map(v=>[Math.floor(v*scale),12] as const),[0,8]]);}
  for(const r of texts){const data=typeof r.text==='string'?new TextEncoder().encode(r.text):r.text,key=data.join(','),font=r.font??0;if(font<0||font>=fonts.length)throw Error('Invalid font');let offset=strings.get(key);if(offset===undefined){offset=pool.length;strings.set(key,offset);for(const b of data)pool.push(b);}record([...geometry(1,r),[font,8],[offset,24],[data.length,24]]);}
  return {width,height,program,palette:Object.freeze([...palette]),text:Uint8Array.from(pool),fonts:Object.freeze([...fonts])};
}
const profiles=new Map<number,readonly number[]>();
function profile(r:number){let result=profiles.get(r);if(result)return result;let inset=r,x=1,y=2*r-1,error=2-4*r;const a:number[]=[];for(let i=0;i<r;i++){while(inset>0&&error<=0){inset--;error+=4*x+4;x+=2;}a.push(inset);error+=-4*y+4;y-=2;}if(profiles.size>=2048)profiles.clear();profiles.set(r,a);return a;}
type Piece=readonly [number,number,number,number,number,number];
function pieces(w:number,h:number,a:number[],l:number,t:number,r:number,b:number):Piece[]{
 const [tl,tr,br,bl]=a,out:Piece[]=[];const add=(x:number,y:number,w:number,h:number,radius=0,corners=0)=>{if(w>0&&h>0)out.push([x,y,w,h,radius,corners]);};
 const nonzero=new Set(a.filter(Boolean)),full=l===0&&t===0&&r===w&&b===h;
 if(!nonzero.size){add(l,t,r-l,b-t);return out;}
 if(full&&nonzero.size===1){add(0,0,w,h,[...nonzero][0],(tl?8:0)|(tr?4:0)|(bl?2:0)|(br?1:0));return out;}
 const cx=Math.max(tl,bl),cy=Math.max(tl,tr);
 if(full&&cx+Math.max(tr,br)<=w&&cy+Math.max(bl,br)<=h){add(0,0,cx,cy,tl,tl?8:0);add(cx,0,w-cx,cy,tr,tr?4:0);add(0,cy,cx,h-cy,bl,bl?2:0);add(cx,cy,w-cx,h-cy,br,br?1:0);return out;}
 const span=(row:number):[number,number]=>[row<tl?profile(tl)[row]:row>=h-bl?profile(bl)[h-1-row]:0,w-(row<tr?profile(tr)[row]:row>=h-br?profile(br)[h-1-row]:0)];
 if(full){const expected=Array.from({length:h},(_,y)=>span(y)),candidates:Piece[]=[];for(const [radius,corner] of [[tl,8],[tr,4],[bl,2],[br,1]]){const left=corner===8||corner===2,top=corner===8||corner===4;let limit=w,bestW=0,bestH=0;for(let sh=1;sh<=h;sh++){const k=sh-1,[a,b]=expected[top?k:h-1-k],inset=profile(radius)[k]??0;if(left?inset<a:w-inset>b)break;limit=Math.min(limit,left?b:w-a);if(sh>=Math.max(1,radius)&&limit>=Math.max(1,radius)&&limit*sh>bestW*bestH){bestW=limit;bestH=sh;}}if(bestW)candidates.push([left?0:w-bestW,top?0:h-bestH,bestW,bestH,radius,corner]);}
 const exact=expected.every(([a,b],row)=>{const spans:[number,number][]=[];for(const [x,y,w,h,radius,c] of candidates){let k=row-y;if(k<0||k>=h)continue;if(c===1||c===2)k=h-1-k;const i=profile(radius)[k]??0,l=x+((c===8||c===2)?i:0),r=x+w-((c===4||c===1)?i:0);if(l<r)spans.push([l,r]);}spans.sort((a,b)=>a[0]-b[0]);if(a>=b)return spans.length===0;if(!spans.length||spans[0][0]!==a)return false;let end=spans[0][1];for(const [l,r] of spans.slice(1)){if(l>end)return false;end=Math.max(end,r);}return end===b;});if(exact)return candidates.map(([x,y,w,h,r,c])=>[x,y,w,h,r,r?c:0]);}
 let pl=0,pr=0,start=t;for(let row=t;row<=b;row++){const [a,z]=row<b?span(row):[0,0];let nl=Math.max(l,a),nr=Math.min(r,z);if(nl>=nr)nl=nr=0;if(nl!==pl||nr!==pr){add(pl,start,pr-pl,row-start);pl=nl;pr=nr;start=row;}}return out;
}
export function lowerScene(ir:SceneIR){
 const {width,height}=ir,curves:number[][]=[[0]],glyphs:number[]=[],ids:number[]=[],dictionary:number[]=[],curveKeys=new Map<number,number>([[0,0]]),glyphKeys=new Map<string,number>(),rowKeys=new Map<string,number>();
 const primitives:{y:number;x:number;words:number[]}[]=[];let halfwords=0,shapeCount=0,glyphCount=0;
 const resource=(i:number,c:number)=>((i&0x300)<<6)|(c<<8)|(i&255);
 function shape(x:number,y:number,w:number,h:number,c:number,r:number,corners:number){let i=curveKeys.get(r);if(i===undefined){i=curves.length;if(i>=1024)throw Error('Curve capacity exceeded');curveKeys.set(r,i);curves.push([r,...profile(r)]);}primitives.push({x,y,words:[0x8000|x,resource(i,c),(corners<<12)|w,h]});shapeCount++;}
 function bitmap(bits:number,w:number){const wide=w>16,key=`${wide}:${bits}`;let i=rowKeys.get(key);if(i===undefined){if(wide&&(halfwords&1))halfwords++;i=halfwords;halfwords+=wide?2:1;if(halfwords>65536)throw Error('Bitmap capacity exceeded');rowKeys.set(key,i);dictionary[i>>>1]=((dictionary[i>>>1]??0)|(bits<<(16*(i&1))))>>>0;}return i;}
 function glyph(x:number,y:number,w:number,rows:number[],c:number){const key=`${w}:${rows.join(',')}`;let i=glyphKeys.get(key);if(i===undefined){i=glyphs.length;if(i>=1024||ids.length+rows.length>65536)throw Error('Glyph capacity exceeded');glyphKeys.set(key,i);glyphs.push(((rows.length&31)<<24)|((w&31)<<16)|ids.length);for(const bits of rows)ids.push(bitmap(bits,w));}primitives.push({x,y,words:[0x4000|x,resource(i,c)]});glyphCount++;}
 if(ir.program.length%16)throw Error('Truncated RECT/TEXT');
 for(const pass of [0,1])for(let i=0;i<ir.program.length;i+=16){let word=0n;for(let j=15;j>=0;j--)word=(word<<8n)|BigInt(ir.program[i+j]);const take=(n:number)=>{const v=Number(word&((1n<<BigInt(n))-1n));word>>=BigInt(n);return v;};const op=take(2),c=take(6),sx=take(16),sy=take(16),w=take(16),h=take(16),x=(sx<<16)>>16,y=(sy<<16)>>16;if(op>1||c<1||c>=ir.palette.length)throw Error('Invalid instruction');if(op!==pass)continue;
 if(op===0){const a=[take(12),take(12),take(12),take(12)],[tl,tr,br,bl]=a;if(take(8)||tl+tr>w||bl+br>w||tl+bl>h||tr+br>h)throw Error('Invalid RECT');const l=Math.max(0,-x),t=Math.max(0,-y),r=Math.min(w,width-x),b=Math.min(h,height-y);if(l<r&&t<b)for(const [dx,dy,sw,sh,radius,corners] of pieces(w,h,a,l,t,r,b))shape(x+dx,y+dy,sw,sh,c,radius,corners);}
 else {const font=ir.fonts[take(8)],offset=take(24),length=take(24);if(!font||offset+length>ir.text.length)throw Error('Invalid TEXT reference');if(!w||!h)continue;const layout=layoutText(ir.text.subarray(offset,offset+length),font,w);for(let line=0;line<layout.lines.length;line++){const gy=y+line*font.lineHeight,top=Math.max(0,gy),bottom=Math.min(height,y+h,gy+font.lineHeight);if(gy>=Math.min(height,y+h))break;if(top>=bottom)continue;for(const g of layout.lines[line].glyphs){const gx=x+g.x,left=Math.max(0,x,gx),right=Math.min(width,x+w,gx+g.width);if(left>=right)continue;const mask=2**(right-left)-1,rows=font.rows(g.id).slice(top-gy,bottom-gy).map(v=>((v>>>(left-gx))&mask)>>>0);let first=0,last=rows.length;while(first<last&&!rows[first])first++;while(last>first&&!rows[last-1])last--;if(first===last)continue;const crop=rows.slice(first,last),union=crop.reduce((a,b)=>(a|b)>>>0,0),shift=31-Math.clz32(union&-union),gw=32-Math.clz32(union)-shift;glyph(left+shift,top+first,gw,crop.map(v=>v>>>shift),c);}}}
 }
 primitives.sort((a,b)=>a.y-b.y||a.x-b.x);const program:number[]=[];let i=0;while(i<primitives.length){const y=primitives[i].y,start=i;let g=0,s=0;while(i<primitives.length&&primitives[i].y===y){const isGlyph=primitives[i].words.length===2;if(isGlyph?g===1023:s===255)break;if(isGlyph)g++;else s++;i++;}program.push(y|((g&0x300)<<3),((g&255)<<8)|s);for(let j=start;j<i;j++)program.push(...primitives[j].words);}
 return {width,height,palette:Uint32Array.from([...ir.palette,...Array(64-ir.palette.length).fill(0xfff)]),program:Uint16Array.from(program),curves:curves.map(a=>Uint16Array.from(a)),glyphs:Uint32Array.from(glyphs),bitmapRowIds:Uint16Array.from(ids),bitmapRows:Uint32Array.from(dictionary),shapeCount,glyphCount};
}
