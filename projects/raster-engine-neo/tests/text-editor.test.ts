import {test,expect} from 'bun:test';
import {document,initialState,replace,erase,move,selectedText,shapeEditor,boundaries,positionAt,offsetAt,viewport,reveal} from '../src/text-editor';
import {decodeFont} from '../../font/src/rfv2';
import {layoutText} from '../../font/src/text-layout';
import {loadSceneFrame} from '../src/scene-frame';
import {encodeScene,lowerScene} from '../src/rect-text';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
const font=decodeFont(new Uint8Array(await Bun.file('../font/exports/Anana-Regular-v2.bin').arrayBuffer()));
test('editing is immutable and grapheme-aware',()=>{
 const d=document('Aé👩‍💻\nB');const s={...initialState,anchor:3,caret:14};
 expect(selectedText(d,s)).toBe('👩‍💻');
 const [next,ns]=replace(d,s,'X');expect(next.text).toBe('AéX\nB');expect(ns.caret).toBe(4);expect(d.text).toBe('Aé👩‍💻\nB');
 expect(erase(d,{...s,anchor:14},true)[0].text).toBe('Aé\nB');
 expect(boundaries(d)).toEqual([0,1,3,14,15,16]);
});
test('caret and empty lines',()=>{
 const d=document('AB\n\n');const l=layoutText(d.text,font,viewport.w);
 expect(positionAt(l,4)).toEqual({row:2,x:0});expect(offsetAt(d,l,0,1)).toBe(3);
 expect(move(d,{...initialState,caret:4,anchor:4},l,'ArrowUp').caret).toBe(3);
});
test('shaped editor compiles and decodes through the actual raster pipeline',()=>{
 const d=document('Hello world\n\n');const f=shapeEditor(d,{...initialState,focused:true,anchor:0,caret:5},font);
 const scene={width:1920,height:1080,palette:Array.from({length:16},(_,i)=>'#'+i.toString(16).repeat(6)),shapes:f.shapes.map((r,id)=>({...r,id})),texts:f.texts.map(({text,...r},id)=>({...r,id,buffer_ptr:id})),textBuffers:Object.fromEntries(f.texts.map((t,id)=>[id,t.text]))};
 const p=Bun.spawnSync(['python3','tools/translate_scene.py','-'],{stdin:new TextEncoder().encode(JSON.stringify(scene))});
 if(p.exitCode!==0)throw Error(p.stderr.toString());
 const frame=loadSceneFrame(JSON.parse(p.stdout.toString()));expect(lowerScene(encodeScene(1920,1080,Array.from({length:16},(_,i)=>i*0x111),[font],f.shapes,f.texts))).toEqual(frame);expect(frame.glyphCount).toBeGreaterThan(0);expect(createWasmFrameDecoder(1920,1080).decode(frame).length).toBe(1080);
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
