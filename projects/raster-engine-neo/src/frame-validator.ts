/** Structural validation of the Y-program and resource formats documented in frame-decoder.ts. */
export type Frame = Readonly<{
  program: Uint16Array;
  curves: readonly Uint16Array[];
  glyphs: Uint32Array;
  bitmapRowIds: Uint16Array;
  bitmapRows: Uint32Array;
}>;

export function validateFrameDimensions(width: number, height: number): void {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1 || width > 2047 || height > 2048) {
    throw new Error('Unsupported frame dimensions');
  }
}

export function validateFrame(frame: Frame, width: number, height: number): void {
  validateFrameDimensions(width, height);
  const {program, curves, glyphs, bitmapRowIds, bitmapRows} = frame;
  if (curves.length > 1024 || glyphs.length > 1024 || bitmapRowIds.length > 65536 || bitmapRows.length > 32768) {
    throw new Error('Frame resource table exceeds wire-format capacity');
  }
  // Validate resources once per descriptor, including unused entries.
  for (let id = 0; id < curves.length; id++) {
    const curve = curves[id];
    if (!curve || !curve.length || curve[0] > 2047 || curve.length !== curve[0] + 1) {
      throw new Error(`Invalid curve ${id}: header or length`);
    }
    for (let i = 1; i < curve.length; i++) {
      if (curve[i] > 2047) throw new Error(`Invalid curve ${id}: reserved offset bits`);
    }
  }
  for (let i = 0; i < bitmapRowIds.length; i++) {
    if ((bitmapRowIds[i] >>> 1) >= bitmapRows.length) throw new Error(`Invalid bitmap row ID ${i}: missing dictionary word`);
  }
  for (let id = 0; id < glyphs.length; id++) {
    const descriptor = glyphs[id];
    if (descriptor & 0xe0e00000) throw new Error(`Invalid glyph ${id}: reserved bits`);
    const w = ((descriptor >>> 16) & 31) || 32;
    const h = ((descriptor >>> 24) & 31) || 32;
    const base = descriptor & 65535;
    if (base + h > bitmapRowIds.length) throw new Error(`Invalid glyph ${id}: incomplete row sequence`);
    if (w > 16) {
      for (let i = base; i < base + h; i++) {
        if (bitmapRowIds[i] & 1) throw new Error(`Invalid glyph ${id}: wide glyph uses halfword selector`);
      }
    }
  }
  let i = 0, previousY = -1;
  while (i < program.length) {
    const start = i;
    const word = program[i++];
    if ((word & 0xe000) !== 0 || i >= program.length) throw new Error(`Invalid ROW at word ${start}`);
    const y = word & 2047;
    if (y < previousY) throw new Error(`Descending ROW at word ${start}`);
    previousY = y;
    const counts = program[i++];
    let g = ((word >>> 3) & 0x300) | (counts >>> 8);
    let s = counts & 255;
    while (g || s) {
      const at = i;
      if (i + 2 > program.length) throw new Error(`Truncated primitive at word ${at}`);
      const op = program[i++];
      const resource = program[i++];
      const id = (resource & 255) | ((resource >>> 6) & 0x300);
      if (op & 0x3800) throw new Error(`Reserved primitive bits at word ${at}`);
      switch (op >>> 14) {
        case 1:
          if (!g || id >= glyphs.length) throw new Error(`Invalid GLYPH at word ${at}: count or resource`);
          g--;
          break;
        case 2:
          if (!s || id >= curves.length || i + 2 > program.length) throw new Error(`Invalid SHAPE at word ${at}: count, resource or length`);
          if ((program[i] & 0x0800) || (program[i + 1] & 0xf800)) throw new Error(`Reserved SHAPE bits at word ${at}`);
          i += 2;
          s--;
          break;
        default:
          throw new Error(`Invalid primitive opcode at word ${at}`);
      }
    }
  }
}
