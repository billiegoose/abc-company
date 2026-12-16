import {test,expect} from 'bun:test';
import {readFileSync} from 'node:fs';
import {ANANA_SUPPORTED_CODEPOINTS,ANANA_MISSING_CODEPOINT} from '../../shared/anana-supported-characters.js';
import {ananaText,ananaPreviewText,unsupportedAnanaCharacters,missingGlyph} from '../../shared/anana-text.js';

const manifest = readFileSync(new URL('../../fonts/supported-characters.txt',import.meta.url),'utf8');
const sourceCodes = [...manifest.matchAll(/^U\+([0-9A-F]+)\t/gm)].map(m=>parseInt(m[1],16));

test('editor glyph support is generated from actual Anana webfont manifest',()=>{
  expect(sourceCodes).toHaveLength(87);
  expect(new Set(sourceCodes)).toEqual(ANANA_SUPPORTED_CODEPOINTS);
  expect(ANANA_SUPPORTED_CODEPOINTS.has(ANANA_MISSING_CODEPOINT)).toBe(false);
  expect([...('◀▶▲▼')].every(c=>ANANA_SUPPORTED_CODEPOINTS.has(c.codePointAt(0)))).toBe(true);
  expect([...('abc')].every(c=>ANANA_SUPPORTED_CODEPOINTS.has(c.codePointAt(0)))).toBe(true);
  expect(ANANA_SUPPORTED_CODEPOINTS.has('d'.codePointAt(0))).toBe(false);
});

test('unsupported Unicode uses the missing glyph while supported lowercase remains intact',()=>{
  expect(ananaPreviewText('UTF-8: ◀ ▶ ▲ ▼')).toBe('UTF-8: ◀ ▶ ▲ ▼');
  expect(ananaPreviewText('A★b🌼B')).toBe('A'+missingGlyph+'b'+missingGlyph+'B');
  expect(ananaPreviewText('A\n★B')).toBe('A\n'+missingGlyph+'B');
  expect(unsupportedAnanaCharacters('A★★bd🌼B')).toEqual(['★','d','🌼']);
  expect(missingGlyph).toBe(String.fromCodePoint(0xe000));
});

test('UTF-8 byte buffers decode as Unicode, matching string buffers without mutation',()=>{
  const content='UTF-8: ◀ ▶ ▲ ▼';
  const bytes=[...new TextEncoder().encode(content)];
  expect(ananaText(bytes)).toBe(content);
  expect(ananaPreviewText(bytes)).toBe(content);
  expect(bytes).toEqual([...new TextEncoder().encode(content)]);
  expect(ananaText([0x41,0xe2,0x98,0x83,0x42])).toBe('A☃B');
  expect(ananaPreviewText([0x41,0xe2,0x98,0x83,0x42])).toBe('A'+missingGlyph+'B');
});
