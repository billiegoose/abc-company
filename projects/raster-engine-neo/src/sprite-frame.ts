// A deterministic, glyph-only workload with transparent, overlapping sprites.
export const spriteFramePalette = Uint32Array.from({length:64},(_,i)=>{
  if(!i)return 0x012;
  const h=(i*0.61803398875)%1*6, c=15, x=Math.round(c*(1-Math.abs(h%2-1)));
  const [r,g,b]=[[c,x,0],[x,c,0],[0,c,x],[0,x,c],[x,0,c],[c,0,x]][Math.floor(h)];
  return (r<<8)|(g<<4)|b;
});

export function createSpriteFrame(width:number,height:number,count=4096) {
  let seed=0x5a17e;
  const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return (seed>>>0)/4294967296;};
  const glyphs:number[]=[],ids:number[]=[],dictionary:number[]=[];
  const rowKeys=new Map<string,number>();let halfwords=0;
  const sizes=[8,12,16,24,32];
  const resources:{w:number;h:number}[]=[];
  for(const w of sizes)for(const h of sizes)for(let kind=0;kind<4;kind++) {
    resources.push({w,h});glyphs.push(((h&31)<<24)|((w&31)<<16)|ids.length);
    for(let y=0;y<h;y++) {
      let bits=0;
      for(let x=0;x<w;x++) {
        const u=(2*x+1)/w-1,v=(2*y+1)/h-1,a=Math.abs(u),b=Math.abs(v);
        const opaque=kind===0?u*u+v*v<=1&&u*u+v*v>=.35:kind===1?a+b<=1:kind===2?(a<.28||b<.28):a+b<1.3&&((Math.floor(x/3)+Math.floor(y/3))%2===0);
        if(opaque)bits|=1<<x;
      }
      const wide=w>16,key=`${wide}:${bits>>>0}`;let id=rowKeys.get(key);
      if(id===undefined){if(wide&&halfwords%2)halfwords++;id=halfwords;halfwords+=wide?2:1;rowKeys.set(key,id);dictionary[id>>>1]=((dictionary[id>>>1]??0)|(bits<<((id&1)*16)))>>>0;}
      ids.push(id);
    }
  }
  const sprites=Array.from({length:count},()=>({id:Math.floor(random()*resources.length),color:1+Math.floor(random()*63),x:random(),y:random(),vx:(random()-.5)*5,vy:(random()-.5)*5}));
  const glyphTable=Uint32Array.from(glyphs),bitmapRowIds=Uint16Array.from(ids),bitmapRows=Uint32Array.from(dictionary),curves=[Uint16Array.of(0)];
  const bounce=(p:number,limit:number)=>{if(limit<=0)return 0;const t=((p%(2*limit))+2*limit)%(2*limit);return Math.floor(t<=limit?t:2*limit-t);};
  function encode(frame:number) {
    const rows:number[][]=Array.from({length:height},()=>[]);
    for(const s of sprites){const {w,h}=resources[s.id],mx=Math.max(0,width-w),my=Math.max(0,height-h);const x=bounce(s.x*mx+frame*s.vx,mx),y=bounce(s.y*my+frame*s.vy,my);rows[y].push(0x4000|x,((s.id&0x300)<<6)|(s.color<<8)|(s.id&255));}
    const words:number[]=[];
    for(let y=0;y<height;y++)for(let start=0;start<rows[y].length;start+=2046){const end=Math.min(start+2046,rows[y].length),g=(end-start)/2;words.push(y|((g&0x300)<<3),(g&255)<<8);for(let i=start;i<end;i++)words.push(rows[y][i]);}
    return {program:Uint16Array.from(words),curves,glyphs:glyphTable,bitmapRowIds,bitmapRows,shapeCount:0,glyphCount:count};
  }
  return {encode};
}
