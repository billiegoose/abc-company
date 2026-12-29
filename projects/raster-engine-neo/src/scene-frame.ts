/** JSON transport for the compact resources produced by tools/translate_scene.py. */
export type SceneFrameJSON = {
  width: number; height: number; palette: number[]; program: number[];
  curves: number[][]; glyphs: number[]; bitmapRowIds: number[]; bitmapRows: number[];
  shapeCount: number; glyphCount: number;
};

export function loadSceneFrame(data: SceneFrameJSON) {
  return {
    width: data.width, height: data.height,
    palette: Uint32Array.from(data.palette),
    program: Uint16Array.from(data.program),
    curves: data.curves.map(curve => Uint16Array.from(curve)),
    glyphs: Uint32Array.from(data.glyphs),
    bitmapRowIds: Uint16Array.from(data.bitmapRowIds),
    bitmapRows: Uint32Array.from(data.bitmapRows),
    shapeCount: data.shapeCount, glyphCount: data.glyphCount,
  };
}
