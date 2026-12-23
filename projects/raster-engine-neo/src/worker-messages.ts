export type RenderCommand =
  | { type: "init"; canvas: OffscreenCanvas; visible: boolean; generation: number }
  | { type: "visibility"; visible: boolean; generation: number };

export type RenderSample = {
  type: "sample";
  generation: number;
  fps: number;
  fillMs: number;
  uploadMs: number;
  drawMs: number;
};
