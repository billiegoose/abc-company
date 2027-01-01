import type {Fragment} from './rect-text';
import type {Font} from '../../font/src/rfv2';
import {layoutText, type TextLayout, type Line} from '../../font/src/text-layout';

export type Document = Readonly<{text:string}>;
export type EditorState = Readonly<{anchor:number; caret:number; scroll:number; focused:boolean; preferredX?:number}>;
export const viewport = Object.freeze({x:715,y:103,w:562,h:800});
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8',{ignoreBOM:true});
const segmenter = new Intl.Segmenter(undefined,{granularity:'grapheme'});
export const initialState: EditorState = Object.freeze({anchor:0,caret:0,scroll:0,focused:false});
export function document(text:string):Document {return Object.freeze({text:text.toWellFormed().replace(/\r\n?/g,'\n')});}
export function boundaries(doc:Document):number[] {
  let offset=0; const result=[0];
  for(const {segment} of segmenter.segment(doc.text)){offset+=encoder.encode(segment).length;result.push(offset);}
  return result;
}
export function selectedText(doc:Document,state:EditorState):string {
  return decoder.decode(encoder.encode(doc.text).slice(Math.min(state.anchor,state.caret),Math.max(state.anchor,state.caret)));
}
export function replace(doc:Document,state:EditorState,text:string):readonly [Document,EditorState] {
  const bytes=encoder.encode(doc.text), a=Math.min(state.anchor,state.caret), b=Math.max(state.anchor,state.caret);
  const insertion=document(text).text;
  const next=document(decoder.decode(bytes.slice(0,a))+insertion+decoder.decode(bytes.slice(b)));
  const desired=a+encoder.encode(insertion).length;
  const caret=boundaries(next).find(v=>v>=desired)??desired;
  return [next,Object.freeze({...state,anchor:caret,caret,preferredX:undefined})];
}
export function erase(doc:Document,state:EditorState,backward:boolean) {
  if(state.anchor!==state.caret)return replace(doc,state,'');
  const stops=boundaries(doc), i=stops.indexOf(state.caret);
  return replace(doc,{...state,anchor:stops[Math.max(0,Math.min(stops.length-1,i+(backward?-1:1)))]},'');
}
export function caretX(line:Line,offset:number):number {
  if(offset>=line.end)return line.width;
  return line.glyphs.find(g=>g.start>=offset)?.x??line.width;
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
export function move(doc:Document,state:EditorState,layout:TextLayout,key:string,extend=false):EditorState {
  const stops=boundaries(doc), i=stops.indexOf(state.caret), pos=positionAt(layout,state.caret);
  let caret=state.caret, preferredX:number|undefined;
  if(key==='ArrowLeft'||key==='ArrowRight'){
    const direction=key==='ArrowLeft'?-1:1;
    caret=!extend&&state.anchor!==state.caret?(direction<0?Math.min(state.anchor,state.caret):Math.max(state.anchor,state.caret)):stops[Math.max(0,Math.min(stops.length-1,i+direction))];
  }else if(key==='ArrowUp'||key==='ArrowDown'){
    preferredX=state.preferredX??pos.x;
    caret=offsetAt(doc,layout,preferredX,pos.row+(key==='ArrowUp'?-1:1));
  }else if(key==='Home'||key==='End')caret=offsetAt(doc,layout,key==='Home'?-1e9:1e9,pos.row);
  return Object.freeze({...state,caret,anchor:extend?state.anchor:caret,preferredX});
}
export function reveal(state:EditorState,layout:TextLayout):EditorState {
  const top=positionAt(layout,state.caret).row*layout.lineHeight;
  return Object.freeze({...state,scroll:Math.max(0,Math.min(Math.max(0,layout.height-viewport.h),Math.max(top+layout.lineHeight-viewport.h,Math.min(top,state.scroll))))});
}
export type Rect=Readonly<{x:number;y:number;w:number;h:number;layer:number;radius:number|readonly number[]}>;
export type Text=Readonly<{x:number;y:number;w:number;h:number;layer:number;text:string}>;
export type {Fragment} from './rect-text';
export const palette=Object.freeze([0x000,0x520,0x000,0x520,0x000,0x741,0xd50,0x000,0xd50,0xf30,0x000,0xf30,0xff8,0x000,0x963,0x000]);
export function shapeEditor(doc:Document,state:EditorState,font:Font,layout=layoutText(doc.text,font,viewport.w)):Fragment {
  const shapes:Rect[]=[],texts:Text[]=[];
  const rect=(x:number,y:number,w:number,h:number,layer:number,radius:number|readonly number[]=0)=>{if(w>0&&h>0)shapes.push(Object.freeze({x,y,w,h,layer,radius}));};
  const text=(x:number,y:number,w:number,h:number,layer:number,text:string)=>texts.push(Object.freeze({x,y,w,h,layer,text}));
  rect(597,75,725,904,1,18);rect(598,76,723,902,2,17);
  rect(1334,75,26,904,3,[5,13]);rect(1336,77,22,900,7,[3,11]);
  rect(0,1030,1920,1,9);rect(6,1038,150,36,9,5);
  text(879,22,319,32,6,'TEXT EDITOR');text(878,987,319,32,6,'SCENE.JSON');text(24,1043,119,32,10,'SYSTEM');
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
      const left=caretX(line,Math.max(a,line.start)),right=b>line.end?viewport.w:caretX(line,b);
      rect(viewport.x+left,y,Math.max(0,right-left),layout.lineHeight,5);
    }
    if(state.focused&&row===pos.row)rect(viewport.x+Math.min(viewport.w-2,pos.x),y,2,layout.lineHeight,12);
  }
  // Opaque panel-colored masks clip partially visible glyphs and selection
  // at the viewport edges without changing the glyph origin or wrapping.
  rect(610,76,viewport.x+viewport.w-610,viewport.y-76,15);
  rect(610,viewport.y+viewport.h,viewport.x+viewport.w-610,978-viewport.y-viewport.h,15);
  return Object.freeze({shapes:Object.freeze(shapes),texts:Object.freeze(texts)});
}
