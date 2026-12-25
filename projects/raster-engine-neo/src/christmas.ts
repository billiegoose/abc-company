/** A layered, indexed winter landscape. All output goes through compact RUN instructions. */
export const christmasPalette = Uint32Array.from([
  0x012,0x123,0x234,0x345,0x456,0x568,0x789,0x9ab,
  0xbcd,0xdef,0xfff,0x023,0x034,0x045,0x156,0x267,
  0x432,0x543,0x654,0x321,0x742,0xb63,0xfc6,0xffa,
  0x923,0xd34,0x283,0x5b5,0xabc,0x678,0x89a,0xcef,
  ...Array(32).fill(0xfff),
]);

export function createChristmasScene(width: number, height: number) {
  // Work in a 480 x 270 design space; render crisp integer-aligned spans.
  const W = 480, H = 270;
  const background = new Uint8Array(W * H);
  const rect = (x: number, y: number, w: number, h: number, c: number) => {
    for (let j = Math.max(0,y); j < Math.min(H,y+h); j++) {
      background.fill(c,j*W+Math.max(0,x),j*W+Math.min(W,x+w));
    }
  };
  const disc = (x:number,y:number,r:number,c:number) => {
    for(let j=-r;j<=r;j++) {const d=Math.floor(Math.sqrt(r*r-j*j));rect(x-d,y+j,d*2+1,1,c);}
  };
  const triangle = (x:number,y:number,w:number,h:number,c:number) => {
    for(let j=0;j<h;j++){const d=Math.floor(w*j/h/2);rect(x-d,y+j,2*d+1,1,c);}
  };
  let seed=0xdec25;
  const random=()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return (seed>>>0)/4294967296;};
  for(let y=0;y<H;y++) rect(0,y,W,1,Math.min(4,Math.floor(y/39)));
  disc(374,52,27,2);disc(374,52,23,3);disc(374,52,19,9);disc(381,47,17,1);
  for(let i=0;i<100;i++){const x=Math.floor(random()*W),y=Math.floor(random()*140);rect(x,y,1,1,random()<.2?10:5);}
  for(let x=0;x<W;x++){
    const ridge=Math.floor(122+19*Math.sin(x*.018)+13*Math.sin(x*.047));
    rect(x,ridge,1,H-ridge,4);
    const ridge2=Math.floor(155+13*Math.sin(x*.023+2)+7*Math.sin(x*.066));
    rect(x,ridge2,1,H-ridge2,5);
    const ground=Math.floor(204+8*Math.sin(x*.022));
    rect(x,ground,1,H-ground,8);rect(x,ground,1,3,9);
  }
  const pine=(x:number,y:number,h:number,far=false)=>{
    rect(x-2,y+h-9,5,12,far?4:16);
    for(let i=0;i<3;i++){
      const top=y+Math.floor(i*h*.21),th=Math.floor(h*.57),tw=Math.floor(h*(.36+i*.13));
      triangle(x,top,tw,th,far?4:12);
      triangle(x,top,Math.floor(tw*.8),Math.floor(th*.55),far?5:9);
    }
  };
  for(let x=8;x<W;x+=19)pine(x,137+Math.floor(random()*20),35+Math.floor(random()*30),true);
  pine(45,119,100);pine(102,151,67);pine(421,118,105);pine(464,150,80);
  // Cabin, warm windows, snowy roof and chimney.
  rect(181,166,117,65,7);rect(188,165,104,62,17);
  for(let y=174;y<227;y+=8)rect(188,y,104,1,16);
  rect(267,124,12,37,19);rect(265,122,16,4,9);
  triangle(240,118,137,57,19);triangle(240,114,145,52,9);
  rect(169,164,143,5,10);rect(228,193,22,34,19);rect(231,196,16,31,16);rect(243,210,2,2,22);
  for(const x of [199,260]){rect(x-3,181,24,24,20);rect(x,184,18,18,23);rect(x+8,184,2,18,16);rect(x,192,18,2,16);rect(x-3,205,24,3,9);}
  rect(223,227,32,3,7);rect(219,230,40,3,9);
  // Decorated evergreen and a little snowman.
  pine(139,136,90);disc(139,136,3,22);rect(138,130,3,13,23);rect(133,135,13,3,23);
  for(const [x,y] of [[135,156],[145,168],[127,178],[150,190],[123,202],[140,208],[157,207]])disc(x,y,2,(x+y)%2?25:22);
  disc(343,224,14,7);disc(342,221,13,10);disc(342,202,9,10);rect(331,192,22,3,19);rect(336,184,13,9,19);rect(336,190,13,2,25);rect(338,200,2,2,19);rect(345,200,2,2,19);rect(344,204,8,2,21);rect(333,210,19,3,25);rect(348,212,4,9,25);
  for(let y=215;y<245;y+=8)rect(341,y,2,2,19);
  // Independent depth layers: slower distant flakes, larger drifting foreground flakes.
  const flakes=Array.from({length:170},(_,i)=>({x:random()*W,y:random()*H,speed:.13+random()*.43+(i<30?.35:0),phase:random()*Math.PI*2,size:i<12?3:i<40?2:1,color:i<40?10:random()<.5?8:9}));
  const image=background.slice();
  const put=(x:number,y:number,c:number)=>{if(x>=0&&x<W&&y>=0&&y<H)image[y*W+x]=c;};
  const programs:Uint32Array[]=Array.from({length:height},()=>new Uint32Array());
  function update(frame:number){
    image.set(background);
    // A flickering string of colored lights beneath the eaves.
    for(let i=0;i<17;i++)put(176+i*8,171+(i%2),[22,25,27,23][(i+Math.floor(frame/24))%4]);
    for(const f of flakes){
      const y=Math.floor((f.y+frame*f.speed)%H);
      const x=Math.floor(((f.x+frame*.09+Math.sin(frame*.018+f.phase)*8)%W+W)%W);
      put(x,y,f.color);
      if(f.size>1){put(x-1,y,f.color);put(x+1,y,f.color);put(x,y-1,f.color);put(x,y+1,f.color);}
      if(f.size>2){put(x-2,y-2,f.color);put(x+2,y-2,f.color);put(x-2,y+2,f.color);put(x+2,y+2,f.color);}
    }
    let previous=-1;
    for(let y=0;y<height;y++){
      const row=Math.floor(y*H/height);
      if(row===previous){programs[y]=programs[y-1];continue;}
      previous=row;
      const words:number[]=[];
      let start=0,color=image[row*W];
      for(let x=1;x<=width;x++){
        const next=x===width?-1:image[row*W+Math.floor(x*W/width)];
        if(next!==color||x-start===65535){words.push(0x40000000|((x-start)<<8)|color);start=x;color=next;}
      }
      programs[y]=Uint32Array.from(words);
    }
    return programs;
  }
  return {update};
}
