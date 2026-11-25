/* Match editor glyph coverage to the generated Anana manifest, not fonts on
 * the viewer's computer. The substituted U+E000 is a *mapped copy* of the
 * source font's .notdef box. Never modify or sanitize saved scene text. */
import {ANANA_SUPPORTED_CODEPOINTS, ANANA_MISSING_CODEPOINT} from './anana-supported-characters.js';

export const missingGlyph = String.fromCodePoint(ANANA_MISSING_CODEPOINT);
export const ananaText = raw => typeof raw === 'string' ? raw :
  Array.isArray(raw) ? new TextDecoder().decode(Uint8Array.from(raw)) : '';
export const ananaPreviewText = raw => [...ananaText(raw)].map(character =>
  character === '\n' || ANANA_SUPPORTED_CODEPOINTS.has(character.codePointAt(0))
    ? character : missingGlyph).join('');
export const unsupportedAnanaCharacters = raw => [...new Set(
  [...ananaText(raw)].filter(character =>
    character !== '\n' && !ANANA_SUPPORTED_CODEPOINTS.has(character.codePointAt(0)))
)];
