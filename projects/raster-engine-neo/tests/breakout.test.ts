import {test,expect} from 'bun:test';
import {newGame,aim,action,tick,shapeGame,palette,bricks} from '../src/breakout';
import {decodeFont} from '../../font/src/rfv2';
import {encodeScene,lowerScene} from '../src/rect-text';
import {createWasmFrameDecoder} from '../src/wasm-frame-decoder';
test('serve, aim, pause and resume preserve immutable game state',()=>{
 const initial=newGame(),ready=aim(initial,-100);expect(ready.paddle).toBe(180);expect(ready.x).toBe(180);expect(initial.paddle).toBe(640);
 const playing=action(ready);expect(tick(playing).y).toBeLessThan(playing.y);const paused=action(playing);expect(tick(paused)).toBe(paused);expect(action(paused).phase).toBe('playing');
});
test('brick collision scores once, paddle reflects and missed ball costs a life',()=>{
 const g=action(newGame()),b=bricks[60];const hit=tick({...g,x:b.x+30,y:b.y+b.h+7.5,vx:0,vy:-340});expect(hit.remaining[60]).toBe(false);expect(hit.score).toBe(10);expect(hit.vy).toBeGreaterThan(0);expect(tick(hit).score).toBe(10);expect(g.remaining[60]).toBe(true);
 const bounce=tick({...g,x:g.paddle+40,y:620.5,vx:0,vy:340});expect(bounce.vy).toBeLessThan(0);expect(bounce.vx).toBeGreaterThan(0);
 const miss=tick({...g,x:200,y:656.5,vx:0,vy:340});expect(miss.lives).toBe(2);expect(miss.phase).toBe('ready');expect(tick({...g,lives:1,x:200,y:656.5,vx:0,vy:340}).phase).toBe('lost');
 const last=tick({...g,remaining:bricks.map((_,i)=>i===60),x:b.x+30,y:b.y+b.h+7.5,vx:0,vy:-340});expect(last.phase).toBe('won');expect(action(last).best).toBe(10);
});
test('all game phases compile through the actual raster pipeline',async()=>{
 const font=decodeFont(new Uint8Array(await Bun.file('../font/exports/Anana-Regular-v2.bin').arrayBuffer()));const decoder=createWasmFrameDecoder(1920,1080);
 for(const phase of ['ready','playing','paused','won','lost'] as const){const f=shapeGame({...newGame(),phase});const frame=lowerScene(encodeScene(1920,1080,palette,[font],f.shapes,f.texts));expect(decoder.decode(frame).length).toBe(1080);expect(frame.shapeCount).toBeGreaterThan(72);}
});
