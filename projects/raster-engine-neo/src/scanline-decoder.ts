/**
 * Canonical byte-aligned scanline format, one little-endian u32 per word.
 * 00 LITERAL: four raw palette bytes, each in 0..63.
 * 01 RUN: [29:24] reserved, [23:8] length, [7:0] color.
 * 10 SET_COLORS: [29:16] reserved, [15:8] foreground, [7:0] background.
 * 11 MASK: [29:24] length (0..24), [23:0] mask, LSB first.
 * The caller supplies a reusable DataView covering exactly the output byte range.
 * Zero-length RUN and MASK are no-ops. Valid programs emit exactly output.length.
 */
export function decodeScanline(program: Uint32Array, output: Uint8Array, view: DataView): void {
  let start = 0, foreground = 0, background = 0;
  for (let i = 0; i < program.length; i++) {
    const word = program[i];
    switch (word >>> 30) {
      case 0:
        view.setUint32(start, word, true);
        start += 4;
        break;
      case 1: {
        const end = start + ((word >>> 8) & 0xffff);
        output.fill(word & 0xff, start, end);
        start = end;
        break;
      }
      case 2:
        foreground = (word >>> 8) & 0xff;
        background = word & 0xff;
        break;
      case 3: {
        const length = (word >>> 24) & 0x3f;
        const diff = foreground ^ background;
        for (let j = 0; j < length; j++) {
          output[start + j] = background ^ (-((word >>> j) & 1) & diff);
        }
        start += length;
        break;
      }
    }
  }
}
