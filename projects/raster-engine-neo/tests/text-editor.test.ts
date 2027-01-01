import {test,expect} from 'bun:test';
import {document,boundaries,newDocument,insert,remove,replace as replaceRange} from '../src/applications/text-editor/functions';
import {initialState as makeState,replace,erase,afterEdit,move,selectedText,render,positionAt,offsetAt,viewport,reveal,selectWord,selectLine,caretCenter} from '../src/applications/text-editor/views/editor/functions';
import {palette} from 'anana:presentation';
import {decodeFont} from '../../font/src/rfv2';
import {layoutText} from '../../font/src/text-layout';
import {loadSceneFrame} from '../src/scene-frame';
import {encodeScene,lowerScene} from '../src/rect-text';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
const font=decodeFont(new Uint8Array(await Bun.file('../font/exports/Anana-Regular-v2.bin').arrayBuffer()));
const initialState=makeState();
const presentation={width:1920,height:1080,font,palette};
const shapeEditor=(d:ReturnType<typeof document>,s:typeof initialState,_font:typeof font,l?:ReturnType<typeof layoutText>)=>render(d,s,presentation,l);
test('document functions operate independently of views',()=>{
 const d=newDocument();expect(d.text).toBe('');
 const a=insert(d,0,'é');expect(a.text).toBe('é');expect(d.text).toBe('');
 expect(remove(a,0,2).text).toBe('');expect(replaceRange(a,0,2,'X').text).toBe('X');
 expect(()=>insert(a,1,'X')).toThrow();
});
test('editing is immutable and grapheme-aware',()=>{
 const d=document('Aé👩‍💻\nB');const s={...initialState,anchor:3,caret:14};
 expect(selectedText(d,s)).toBe('👩‍💻');
 const capability={handle:1};const action=replace(s,'X',capability);
 expect(action).toEqual({capability,args:[3,14,'X']});
 const next=replaceRange(d,...action.args),ns=afterEdit(next,s,action);expect(next.text).toBe('AéX\nB');expect(ns.caret).toBe(4);expect(d.text).toBe('Aé👩‍💻\nB');
 expect(replaceRange(d,...erase(d,{...s,anchor:14},true,capability).args).text).toBe('Aé\nB');
 expect(boundaries(d)).toEqual([0,1,3,14,15,16]);
});
test('caret and empty lines',()=>{
 const d=document('AB\n\n');const l=layoutText(d.text,font,viewport.w);
 expect(positionAt(l,4)).toEqual({row:2,x:0});expect(offsetAt(d,l,0,1)).toBe(3);
 expect(move(d,{...initialState,caret:4,anchor:4},l,'up').caret).toBe(3);
});
test('shaped editor compiles and decodes through the actual raster pipeline',()=>{
 const d=document('Hello world\n\n');const f=shapeEditor(d,{...initialState,focused:true,anchor:0,caret:5},font);
 const scene={width:1920,height:1080,palette:Array.from({length:18},(_,i)=>'#'+(i%16).toString(16).repeat(6)),shapes:f.shapes.map((r,id)=>({...r,id})),texts:f.texts.map(({text,...r},id)=>({...r,id,buffer_ptr:id})),textBuffers:Object.fromEntries(f.texts.map((t,id)=>[id,t.text]))};
 const p=Bun.spawnSync(['python3','tools/translate_scene.py','-'],{stdin:new TextEncoder().encode(JSON.stringify(scene))});
 if(p.exitCode!==0)throw Error(p.stderr.toString());
 const frame=loadSceneFrame(JSON.parse(p.stdout.toString()));expect(lowerScene(encodeScene(1920,1080,Array.from({length:18},(_,i)=>(i%16)*0x111),[font],f.shapes,f.texts))).toEqual(frame);expect(frame.glyphCount).toBeGreaterThan(0);expect(createWasmFrameDecoder(1920,1080).decode(frame).length).toBe(1080);
});

test('pixel scrolling preserves partial lines and reveals the caret',()=>{
 const d=document(Array(60).fill('HELLO').join('\n')),l=layoutText(d.text,font,viewport.w);
 const f=shapeEditor(d,{...initialState,scroll:7},font,l);
 expect(f.texts.find(t=>t.text==='HELLO')?.y).toBe(viewport.y-7);
 expect(f.shapes.some(r=>r.layer===15&&r.y+r.h===viewport.y)).toBe(true);
 expect(reveal({...initialState,scroll:7},l).scroll).toBe(0);
 expect(reveal({...initialState,caret:boundaries(d).at(-1)!},l).scroll).toBe(l.height-viewport.h);
});

test('line numbers follow logical lines, not soft wraps, and scroll with text',()=>{
 const d=document('A'.repeat(100)+'\n\nB'),l=layoutText(d.text,font,viewport.w);
 const f=shapeEditor(d,{...initialState,scroll:0},font,l);
 const labels=f.texts.filter(t=>t.layer===14);
 expect(labels.map(t=>t.text)).toEqual(['1','2','3']);
 expect(labels[1].y).toBeGreaterThan(viewport.y+font.lineHeight);
 expect(labels[2].y-labels[1].y).toBe(font.lineHeight);
});

import {mappings} from '../src/applications/text-editor/views/editor/mappings';
import {resolveKey} from 'anana:input';
test('input mappings are replaceable and resolve to semantic actions',()=>{
 const key={key:'ArrowLeft',primary:false,shift:true,alt:false};
 expect(resolveKey(mappings,key)).toEqual({name:'move',direction:'left',extend:true});
 expect(resolveKey([],key)).toBeUndefined();
 expect(resolveKey([{key:'h',action:{name:'move',direction:'left',extend:false}}],{...key,key:'h',shift:false})).toEqual({name:'move',direction:'left',extend:false});
});


test('caret matches the capital letter ink bounds rather than line height',()=>{
 const f=shapeEditor(document('HELLO'),{...initialState,focused:true},font);
 const caret=f.shapes.find(r=>r.layer===12);
 expect(caret?.y).toBe(viewport.y+2);expect(caret?.h).toBe(22);
});
test('word and logical line selection preserve UTF-8 offsets',()=>{
 const d=document('HELLO café WORLD\n'+ 'A'.repeat(100)+'\n\nEND');
 const word=selectWord(d,initialState,8);
 expect(selectedText(d,word)).toBe('café');expect(word.anchor).toBe(6);expect(word.caret).toBe(11);
 expect(selectedText(d,selectLine(d,initialState,50))).toBe('A'.repeat(100)+'\n');
 expect(selectedText(d,selectLine(d,initialState,119))).toBe('\n');
 expect(selectedText(d,selectLine(d,initialState,122))).toBe('END');
 expect(selectedText(document(''),selectWord(document(''),initialState,0))).toBe('');
});


test('selection follows proportional glyph bounds without trailing spacing',()=>{
 const d=document('WIDE'),l=layoutText(d.text,font,viewport.w),line=l.lines[0];
 for(const [a,b] of [[0,1],[1,3],[0,4],[3,1]]){
   const selected=line.glyphs.filter(g=>g.start<Math.max(a,b)&&g.end>Math.min(a,b));
   const left=Math.min(...selected.map(g=>g.x)),right=Math.max(...selected.map(g=>g.x+g.width));
   const f=shapeEditor(d,{...initialState,anchor:a,caret:b},font,l);
   const r=f.shapes.find(r=>r.layer===5);
   expect(r?.x).toBe(viewport.x+left-1);expect(r?.w).toBe(Math.min(viewport.w,right+1)-left+1);
 }
});
test('selection of a newline remains visible, including on empty lines',()=>{
 const d=document('A\n\nB'),l=layoutText(d.text,font,viewport.w);
 const f=shapeEditor(d,{...initialState,anchor:1,caret:3},font,l);
 const rs=f.shapes.filter(r=>r.layer===5);
 expect(rs.length).toBe(2);expect(rs[0].w).toBe(viewport.w-l.lines[0].width+1);expect(rs[1].w).toBe(viewport.w+1);
});


test('visual caret follows actual glyph edges and handles line endpoints',()=>{
 const line={start:0,end:3,width:35,glyphs:[{id:1,x:0,width:10,start:0,end:1},{id:2,x:14,width:8,start:1,end:2},{id:3,x:21,width:14,start:2,end:3}]};
 expect(caretCenter(line,0)).toBe(-1);
 expect(caretCenter(line,1)).toBe(12);
 expect(caretCenter(line,2)).toBe(21.5);
 expect(caretCenter(line,3)).toBe(36);
 expect(caretCenter({start:0,end:0,width:0,glyphs:[]},0)).toBe(0);
 const d=document('WIDE'),l=layoutText(d.text,font,viewport.w);
 for(const offset of boundaries(d)){
   const f=shapeEditor(d,{...initialState,focused:true,anchor:offset,caret:offset},font,l);
   expect(f.shapes.find(r=>r.layer===12)?.x).toBe(viewport.x+Math.round(caretCenter(l.lines[0],offset)-1));
 }
});


test('scroll masks cover every partial line offset and preserve the top border',()=>{
 const d=document(Array(60).fill('HELLO').join('\n')),l=layoutText(d.text,font,viewport.w);
 for(let scroll=0;scroll<l.lineHeight;scroll++){
   const f=shapeEditor(d,{...initialState,scroll,focused:true,anchor:0,caret:5},font,l);
   const mask=f.shapes.find(r=>r.layer===15&&r.y+r.h===viewport.y)!;
   expect(mask.y).toBe(76);
   const exterior=f.shapes.find(r=>r.layer===15&&r.y+r.h===75)!;
   expect(exterior.y).toBeLessThanOrEqual(viewport.y-scroll);
   const lower=f.shapes.find(r=>r.layer===15&&r.y===979)!;
   expect(lower.y+lower.h).toBeGreaterThanOrEqual(viewport.y+viewport.h+l.lineHeight-1);
   expect(f.shapes.some(r=>r.layer===16&&r.y===75&&r.h===1)).toBe(true);
   for(const r of f.shapes.filter(r=>r.layer===5||r.layer===12)){
     expect(r.y).toBeGreaterThanOrEqual(viewport.y);
     expect(r.y+r.h).toBeLessThanOrEqual(viewport.y+viewport.h);
   }
 }
});


test('filename remains above exterior scroll masks in its original color',()=>{
 const f=shapeEditor(document('HELLO'),initialState,font);
 const label=f.texts.find(t=>t.text==='SCENE.JSON')!;
 expect(label.layer).toBeGreaterThan(16);
 expect(palette[label.layer]).toBe(palette[6]);
});


test('text viewport leaves exactly one pixel of interior vertical padding',()=>{
 expect(viewport.y-76).toBe(1);
 expect(978-(viewport.y+viewport.h)).toBe(1);
});
