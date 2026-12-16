import {test,expect} from 'bun:test';
import {readFileSync} from 'node:fs';
import {SCENE_FONTS,DEFAULT_FONT,ALTERNATE_FONT,SMALL_FONT,sceneFontId} from '../../shared/scene-fonts.js';
import {compileScene} from '../../shared/scene-model.js';
import {blankScene} from '../../shared/scene.js';
test('alternate glyph coverage matches canonical manifest',()=>{
  const manifest=readFileSync(new URL('../../fonts/chikarego2-supported-characters.txt',import.meta.url),'utf8');
  const points=[...manifest.matchAll(/^U\+([0-9A-F]+)\t/gm)].map(m=>parseInt(m[1],16));
  expect([...SCENE_FONTS[ALTERNATE_FONT].coverage]).toEqual(points);
});
test('legacy font default and explicit selection survive compilation; arbitrary paths rejected',()=>{
  expect(sceneFontId(blankScene())).toBe(DEFAULT_FONT);
  expect(compileScene({...blankScene(),font:ALTERNATE_FONT}).font).toBe(ALTERNATE_FONT);
  expect(()=>compileScene({...blankScene(),font:'../../other.bin'})).toThrow('Unknown scene font');
});

 test('native font heights, small repertoire and compiled selection agree',()=>{
  expect([DEFAULT_FONT,SMALL_FONT,ALTERNATE_FONT].map(id=>SCENE_FONTS[id].lineHeight)).toEqual([32,21,16]);
  const manifest=readFileSync(new URL('../../fonts/anana-regular-small-supported-characters.txt',import.meta.url),'utf8');
  const points=[...manifest.matchAll(/^U\+([0-9A-F]+)\t/gm)].map(m=>parseInt(m[1],16));
  expect([...SCENE_FONTS[SMALL_FONT].coverage]).toEqual(points);
  expect(compileScene({...blankScene(),font:SMALL_FONT}).font).toBe(SMALL_FONT);
});
