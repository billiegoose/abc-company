/// <reference lib="webworker" />
import { createSpriteFrame, spriteFramePalette } from "./sprite-frame";
import { createChristmasFrame, christmasFramePalette } from "./christmas-frame";
import { createWebGPUBackend } from "./webgpu-presenter";
import { createWasmFrameDecoder } from "./wasm-frame-decoder";
import { createWasmDecoder } from "./wasm-decoder";
import { decodeScanline } from "./scanline-decoder";
import { createDemoPattern } from "./demo-pattern";
import { createFramebufferPresenter } from "./presenter";
import type { RenderCommand, RenderSample } from "./worker-messages";

const worker = self as unknown as DedicatedWorkerGlobalScope;

async function startRenderer(canvas: OffscreenCanvas, backend: "webgl" | "webgpu" | "wasm", scene: "christmas" | "diamonds" | "sprites") {
  const { width, height } = canvas;
  // One byte per pixel; only the low six bits select a palette entry.
  const pixels = new Uint8Array(width * height);

  let fillTimeTotal = 0;
  let uploadTimeTotal = 0;
  let drawTimeTotal = 0;

  // ANANA Raster Engine 64-entry RGB444 palette (uploaded once to the shader).
  const palette = scene === "christmas" ? christmasFramePalette : scene === "sprites" ? spriteFramePalette : new Uint32Array([
    0x011,
    0x347,
    0x122,
    0xf56,
    0xf94,
    0xfc3,
    0x8c2,
    0x18c,
    0x649,
    0xfc3,
    0xeee,
    0xeef,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
    0xfff,
  ]);


  const pattern = createDemoPattern(width, height);
  const frameScene = scene === "christmas" ? createChristmasFrame(width, height) : scene === "sprites" ? createSpriteFrame(width, height) : undefined;
  const frameDecoder = frameScene ? createWasmFrameDecoder(width, height) : undefined;
  const initialPrograms = frameScene && frameDecoder ? frameDecoder.decode(frameScene.encode(0)) : pattern.programs;
  const gpu = backend === "webgpu" ? await createWebGPUBackend(canvas, palette, initialPrograms, false, !!frameScene) : undefined;
  const wasm = backend === "wasm" ? createWasmDecoder(width, height, initialPrograms, !!frameScene) : undefined;
  const presenter = gpu ? undefined : createFramebufferPresenter(canvas, palette);
  let gpuComputeTotal = 0, gpuRenderTotal = 0, gpuSamples = 0;
  const rows = Array.from({ length: height }, (_, y) =>
    pixels.subarray(y * width, (y + 1) * width),
  );

  const views = rows.map(row => new DataView(row.buffer, row.byteOffset, row.byteLength));

  // Decode directly into the indexed framebuffer; the shader resolves the palette.
  function render(frame: number): void {
    const fillStart = performance.now();
    const programs = frameScene && frameDecoder ? frameDecoder.decode(frameScene.encode(frame)) : undefined;
    if (gpu) {
      if (programs) gpu.updatePrograms(programs);
      gpu.draw(frame);
      drawTimeTotal += performance.now() - fillStart;
      const timing = gpu.takeTiming();
      if (timing) { gpuComputeTotal += timing.computeMs; gpuRenderTotal += timing.renderMs; gpuSamples++; }
      return;
    }
    if (wasm) {
      if (programs) wasm.updatePrograms(programs);
      wasm.decode(y => programs ? y : (Math.floor(y * 1080 / height) + Math.floor(frame * 2 + 1e-6)) % pattern.programs.length);
    } else for (let y = 0; y < height; y++) {
      decodeScanline(programs?.[y] ?? pattern.program(y, frame), rows[y], views[y]);
    }

    const fillEnd = performance.now();
    presenter!.upload(wasm?.pixels ?? pixels);
    const uploadEnd = performance.now();
    presenter!.draw();
    const drawEnd = performance.now();

    fillTimeTotal += fillEnd - fillStart;
    uploadTimeTotal += uploadEnd - fillEnd;
    drawTimeTotal += drawEnd - uploadEnd;
  }

  let frame = 0;
  let previousTick: number | undefined;
  let fpsWindowStart: number | undefined;
  let fpsFrames = 0;
  let requestId: number | undefined;
  let visible = false;
  let generation = 0;

  function resetSample(): void {
    fpsFrames = 0;
    gpuComputeTotal = gpuRenderTotal = gpuSamples = 0;
    fillTimeTotal = 0;
    uploadTimeTotal = 0;
    drawTimeTotal = 0;
  }

  const tick = (now: number): void => {
    requestId = undefined;
    if (!visible) return;
    // Render on every display animation callback. Time remains in 60 Hz
    // animation units so refresh rate does not change motion speed.
    if (previousTick !== undefined) frame += Math.max(0, now - previousTick) * 60 / 1000;
    previousTick = now;
    render(frame);

    if (fpsWindowStart === undefined) {
      fpsWindowStart = now;
      resetSample();
    } else {
      fpsFrames++;
      const elapsed = now - fpsWindowStart;

      if (elapsed >= 500) {
        worker.postMessage(
          {
            type: "sample",
            generation,
            backend,
            gpuComputeMs: gpuSamples ? gpuComputeTotal / gpuSamples : undefined,
            gpuRenderMs: gpuSamples ? gpuRenderTotal / gpuSamples : undefined,
            fps: fpsFrames * 1000 / elapsed,
            fillMs: fillTimeTotal / fpsFrames,
            uploadMs: uploadTimeTotal / fpsFrames,
            drawMs: drawTimeTotal / fpsFrames,
          } satisfies RenderSample,
        );
        fpsWindowStart = now;
        resetSample();
      }
    }

    requestId = worker.requestAnimationFrame(tick);
  };

  return (nextVisible: boolean, nextGeneration: number): void => {
    visible = nextVisible;
    generation = nextGeneration;
    if (requestId !== undefined) worker.cancelAnimationFrame(requestId);
    requestId = undefined;
    previousTick = undefined;
    fpsWindowStart = undefined;
    resetSample();
    if (visible) requestId = worker.requestAnimationFrame(tick);
  };
}

let renderer: ReturnType<typeof startRenderer> | undefined;
let latest: RenderCommand | undefined;
worker.addEventListener("message", (event: MessageEvent<RenderCommand>) => {
  const command = event.data;
  latest = command;
  if (command.type === "init") {
    if (renderer) throw new Error("Renderer already initialized");
    renderer = startRenderer(command.canvas, command.backend, command.scene);
  }
  void renderer?.then(setVisibility => {
    if (latest === command) setVisibility(command.visible, command.generation);
  }).catch(error => { worker.postMessage({ type: "error", message: String(error) }); });
});
