import type {Fragment, Presentation} from 'anana:presentation';
import type {Document,EditCapability,EditAction} from '../../contract';
import {boundaries,normalizeText} from '../../text-values';
import {layoutText,type Font,type TextLayout,type Line} from 'anana:typography';

export type EditorState = Readonly<{anchor:number; caret:number; scroll:number; focused:boolean; preferredX?:number}>;
export const viewport = Object.freeze({x:715,y:77,w:562,h:900});
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8',{ignoreBOM:true});
export function initialState():EditorState {return Object.freeze({anchor:0,caret:0,scroll:0,focused:false});}
export function selectedText(doc:Document,state:EditorState):string {
  return decoder.decode(encoder.encode(doc.text).slice(Math.min(state.anchor,state.caret),Math.max(state.anchor,state.caret)));
}
export function replace(state:EditorState,text:string,capability:EditCapability):EditAction {
  return {capability,args:[Math.min(state.anchor,state.caret),Math.max(state.anchor,state.caret),text]};
}
export function erase(doc:Document,state:EditorState,backward:boolean,capability:EditCapability):EditAction {
  if(state.anchor!==state.caret)return replace(state,'',capability);
  const stops=boundaries(doc),i=stops.indexOf(state.caret);
  return replace({...state,anchor:stops[Math.max(0,Math.min(stops.length-1,i+(backward?-1:1)))]},'',capability);
}
// The environment supplies the actual result of the authorized document invocation.
export function afterEdit(next:Document,state:EditorState,action:EditAction):EditorState {
  const desired=action.args[0]+encoder.encode(normalizeText(action.args[2])).length;
  const caret=boundaries(next).find(v=>v>=desired)??desired;
  return Object.freeze({...state,anchor:caret,caret,preferredX:undefined});
}
export function caretX(line:Line,offset:number):number {
  if(offset>=line.end)return line.width;
  return line.glyphs.find(g=>g.start>=offset)?.x??line.width;
}
// Visual caret center follows glyph edges, not the next glyph's origin.
export function caretCenter(line:Line,offset:number):number {
  const previous=line.glyphs.filter(g=>g.end<=offset);
  const next=line.glyphs.find(g=>g.start>=offset);
  const right=previous.length?Math.max(...previous.map(g=>g.x+g.width)):undefined;
  if(right!==undefined&&next)return (right+next.x)/2;
  if(right!==undefined)return right+1;
  if(next)return next.x-1;
  return 0;
}
export function positionAt(layout:TextLayout,offset:number) {
  let row=0;
  for(let i=1;i<layout.lines.length;i++){if(layout.lines[i].start>offset)break;row=i;}
  return {row,x:caretX(layout.lines[row],offset)};
}
export function offsetAt(doc:Document,layout:TextLayout,x:number,row:number):number {
  const line=layout.lines[Math.max(0,Math.min(layout.lines.length-1,row))];
  const stops=boundaries(doc).filter(v=>v>=line.start&&v<=line.end);
  return stops.reduce((best,v)=>Math.abs(caretX(line,v)-x)<Math.abs(caretX(line,best)-x)?v:best,stops[0]??line.start);
}
export type Direction = 'left'|'right'|'up'|'down'|'line-start'|'line-end';
export function move(doc:Document,state:EditorState,layout:TextLayout,direction:Direction,extend=false):EditorState {
  const stops=boundaries(doc), i=stops.indexOf(state.caret), pos=positionAt(layout,state.caret);
  let caret=state.caret, preferredX:number|undefined;
  if(direction==='left'||direction==='right'){
    const step=direction==='left'?-1:1;
    caret=!extend&&state.anchor!==state.caret?(step<0?Math.min(state.anchor,state.caret):Math.max(state.anchor,state.caret)):stops[Math.max(0,Math.min(stops.length-1,i+step))];
  }else if(direction==='up'||direction==='down'){
    preferredX=state.preferredX??pos.x;
    caret=offsetAt(doc,layout,preferredX,pos.row+(direction==='up'?-1:1));
  }else if(direction==='line-start'||direction==='line-end')caret=offsetAt(doc,layout,direction==='line-start'?-1e9:1e9,pos.row);
  return Object.freeze({...state,caret,anchor:extend?state.anchor:caret,preferredX});
}
export function reveal(state:EditorState,layout:TextLayout):EditorState {
  const top=positionAt(layout,state.caret).row*layout.lineHeight;
  return Object.freeze({...state,scroll:Math.max(0,Math.min(Math.max(0,layout.height-viewport.h),Math.max(top+layout.lineHeight-viewport.h,Math.min(top,state.scroll))))});
}
export type Rect=Readonly<{x:number;y:number;w:number;h:number;layer:number;radius:number|readonly number[]}>;
export type Text=Readonly<{x:number;y:number;w:number;h:number;layer:number;text:string}>;
function shapeEditor(doc:Document,state:EditorState,font:Font,layout=layoutText(doc.text,font,viewport.w)):Fragment {
  const shapes:Rect[]=[],texts:Text[]=[];
  const capRows=font.rows(font.glyph(72)).slice(0,font.lineHeight);
  const capTop=capRows.findIndex(row=>row!==0);
  const caretTop=capTop<0?0:capTop;
  const caretHeight=capTop<0?font.lineHeight:capRows.findLastIndex(row=>row!==0)-capTop+1;
  const rect=(x:number,y:number,w:number,h:number,layer:number,radius:number|readonly number[]=0)=>{if(w>0&&h>0)shapes.push(Object.freeze({x,y,w,h,layer,radius}));};
  const clippedRect=(x:number,y:number,w:number,h:number,layer:number)=>{
    const top=Math.max(viewport.y,y),bottom=Math.min(viewport.y+viewport.h,y+h);
    rect(x,top,w,bottom-top,layer);
  };
  const text=(x:number,y:number,w:number,h:number,layer:number,text:string)=>texts.push(Object.freeze({x,y,w,h,layer,text}));
  rect(597,75,725,904,1,18);rect(598,76,723,902,2,17);
  rect(1334,75,26,904,3,[5,13]);rect(1336,77,22,900,7,[3,11]);
  rect(0,1030,1920,1,9);rect(6,1038,150,36,9,5);
  text(879,22,319,32,6,'TEXT EDITOR');text(878,987,319,32,17,'SCENE.JSON');text(24,1043,119,32,10,'SYSTEM');
  const maxScroll=Math.max(0,layout.height-viewport.h), scroll=Math.round(Math.max(0,Math.min(maxScroll,state.scroll)));
  const thumb=Math.max(32,Math.floor(894*Math.min(1,viewport.h/layout.height)));
  rect(1339,80+Math.round((894-thumb)*(maxScroll?scroll/maxScroll:0)),16,thumb,8,[2,8]);
  const bytes=encoder.encode(doc.text), a=Math.min(state.anchor,state.caret),b=Math.max(state.anchor,state.caret),pos=positionAt(layout,state.caret);
  const gutterX=610,gutterRight=699;
  const logicalNumbers:number[]=[];
  let number=1,offset=0;
  for(const line of layout.lines){
    let startsLine=line.start===0||bytes[line.start-1]===10;
    while(offset<line.start){if(bytes[offset++]===10)number++;}
    logicalNumbers.push(startsLine?number:0);
  }
  rect(704,viewport.y,1,viewport.h,3);
  for(let row=Math.floor(scroll/layout.lineHeight);row<Math.min(layout.lines.length,Math.ceil((scroll+viewport.h)/layout.lineHeight));row++){
    const line=layout.lines[row],y=viewport.y+row*layout.lineHeight-scroll;
    if(logicalNumbers[row]){
      const label=String(logicalNumbers[row]),w=layoutText(label,font,65535).lines[0].width;
      text(Math.max(gutterX,gutterRight-w),y,Math.min(w,gutterRight-gutterX),layout.lineHeight,14,label);
    }
    text(viewport.x,y,viewport.w,layout.lineHeight,6,decoder.decode(bytes.slice(line.start,line.end)));
    if(a<b&&a<=line.end&&b>line.start){
      const selected=line.glyphs.filter(g=>g.start<b&&g.end>a);
      const left=selected.length?Math.min(...selected.map(g=>g.x)):caretX(line,Math.max(a,line.start));
      const right=b>line.end&&bytes[line.end]===10?viewport.w:selected.length?Math.max(...selected.map(g=>g.x+g.width)):left;
      if(right>left){
        const paddedLeft=left-1,paddedRight=Math.min(viewport.w,right+1);
        clippedRect(viewport.x+paddedLeft,y,Math.max(0,paddedRight-paddedLeft),layout.lineHeight,5);
      }
    }
    if(state.focused&&row===pos.row)clippedRect(viewport.x+Math.min(viewport.w-2,Math.round(caretCenter(line,state.caret)-1)),y+caretTop,2,caretHeight,12);
  }
  // Opaque panel-colored masks clip partially visible glyphs and selection
  // at the viewport edges without changing the glyph origin or wrapping.
  const maskTop=Math.min(75,viewport.y-layout.lineHeight+1);
  const maskBottom=Math.max(979,viewport.y+viewport.h+layout.lineHeight-1);
  const maskWidth=viewport.x+viewport.w-610;
  // Interior padding and exterior overflow are independent of the border.
  rect(610,76,maskWidth,viewport.y-76,15);
  rect(610,maskTop,maskWidth,75-maskTop,15);
  rect(610,viewport.y+viewport.h,maskWidth,978-viewport.y-viewport.h,15);
  rect(610,979,maskWidth,maskBottom-979,15);
  rect(610,75,maskWidth,1,16);
  rect(610,978,maskWidth,1,16);
  return Object.freeze({shapes:Object.freeze(shapes),texts:Object.freeze(texts)});
}

export function render(doc:Document,state:EditorState,presentation:Presentation,layout=layoutText(doc.text,presentation.font,viewport.w)):Fragment {
  return shapeEditor(doc,state,presentation.font,layout);
}
export function selectAll(doc:Document,state:EditorState):EditorState {
  return Object.freeze({...state,anchor:0,caret:boundaries(doc).at(-1)!,preferredX:undefined});
}
export function setCaret(state:EditorState,caret:number,extend=false):EditorState {
  return Object.freeze({...state,caret,anchor:extend?state.anchor:caret,preferredX:undefined});
}
export function scroll(state:EditorState,layout:TextLayout,amount:number):EditorState {
  return Object.freeze({...state,scroll:Math.max(0,Math.min(Math.max(0,layout.height-viewport.h),state.scroll+amount))});
}

const words=new Intl.Segmenter(undefined,{granularity:'word'});
export function selectWord(doc:Document,state:EditorState,offset:number):EditorState {
  const bytes=encoder.encode(doc.text), stops=boundaries(doc);
  let start=0;
  for(const {segment} of words.segment(doc.text)){
    const end=start+encoder.encode(segment).length;
    if(offset<end||(offset===end&&end===bytes.length)){
      const anchor=stops.findLast(v=>v<=start)??0,caret=stops.find(v=>v>=end)??bytes.length;
      return Object.freeze({...state,anchor,caret,preferredX:undefined});
    }
    start=end;
  }
  return setCaret(state,bytes.length);
}
export function selectLine(doc:Document,state:EditorState,offset:number):EditorState {
  const bytes=encoder.encode(doc.text);
  let anchor=Math.max(0,Math.min(bytes.length,offset)),caret=anchor;
  while(anchor>0&&bytes[anchor-1]!==10)anchor--;
  while(caret<bytes.length&&bytes[caret]!==10)caret++;
  if(caret<bytes.length)caret++;
  return Object.freeze({...state,anchor,caret,preferredX:undefined});
}

export function reconcile(doc:Document,state:EditorState):EditorState {
  const stops=boundaries(doc),snap=(offset:number)=>stops.findLast(v=>v<=offset)??0;
  return Object.freeze({...state,anchor:snap(state.anchor),caret:snap(state.caret),preferredX:undefined});
}

export type EditorCheckpoint=Readonly<{anchor:number;caret:number}>;
export function captureCheckpoint(state:EditorState):EditorCheckpoint {
  return Object.freeze({anchor:state.anchor,caret:state.caret});
}
export function restoreCheckpoint(doc:Document,state:EditorState,checkpoint:EditorCheckpoint):EditorState {
  return reconcile(doc,{...state,anchor:checkpoint.anchor,caret:checkpoint.caret});
}
