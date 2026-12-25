export type RenderCommand =
  | { type: "init"; canvas: OffscreenCanvas; backend: "webgl" | "webgpu"; visible: boolean; generation: number }
  | { type: "visibility"; visible: boolean; generation: number };

export type RenderSample = {
  type: "sample";
  generation: number;
  fps: number;
  backend: "webgl" | "webgpu";
  gpuComputeMs?: number;
  gpuRenderMs?: number;
  fillMs: number;
  uploadMs: number;
  drawMs: number;
};
