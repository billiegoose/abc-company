/** Expand the public RGB444 palette into GPU-ready normalized RGBA vectors. */
export function expandPalette(palette: Uint32Array): Float32Array {
  if (palette.length !== 64 || palette.some(color => color > 0xfff)) {
    throw new Error("Expected 64 RGB444 palette entries");
  }
  const rgba = new Float32Array(64 * 4);
  for (let i = 0; i < palette.length; i++) {
    const rgb = palette[i];
    rgba[i * 4] = ((rgb >>> 8) & 15) / 15;
    rgba[i * 4 + 1] = ((rgb >>> 4) & 15) / 15;
    rgba[i * 4 + 2] = (rgb & 15) / 15;
    rgba[i * 4 + 3] = 1;
  }
  return rgba;
}
