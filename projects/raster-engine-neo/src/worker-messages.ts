export type RenderCommand =
  | { type: "init"; canvas: OffscreenCanvas; scene: "christmas" | "diamonds"; backend: "webgl" | "webgpu" | "wasm" | "wasm-simd"; visible: boolean; generation: number }
  | { type: "visibility"; visible: boolean; generation: number };

export type RenderSample = {
  type: "sample";
  generation: number;
  fps: number;
  backend: "webgl" | "webgpu" | "wasm" | "wasm-simd";
  gpuComputeMs?: number;
  gpuRenderMs?: number;
  fillMs: number;
  uploadMs: number;
  drawMs: number;
};
