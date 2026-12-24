/// <reference lib="webworker" />
import { createFramebufferPresenter } from "./presenter";
import type { RenderCommand, RenderSample } from "./worker-messages";

const worker = self as unknown as DedicatedWorkerGlobalScope;

function startRenderer(canvas: OffscreenCanvas) {
  const presenter = createFramebufferPresenter(canvas);
  const FRAME_INTERVAL = 1000 / 60;
  const { width, height } = canvas;
  const pixels = new Uint32Array(width * height);
  const rgba = new Uint8Array(pixels.buffer);

  let fillTimeTotal = 0;
  let uploadTimeTotal = 0;
  let drawTimeTotal = 0;

  // ANANA Raster Engine 64 RBG444 Palette
  const palette: number[] & { length: 64 } = [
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
  ];

  // Identical CPU pixel generation and WebGL submission to the main-thread baseline.
  function render(frame: number): void {
    const fillStart = performance.now();
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const color = palette[Math.ceil(y / 10) % 13];
        const r = (color & 0xF00) >> 4;
        const g = color & 0x0F0;
        const b = color & 0x00F;
        pixels[y * width + x] = (255 << 24) | (b << 20) | (g << 8) | r;
      }
    }

    const fillEnd = performance.now();
    presenter.upload(rgba);
    const uploadEnd = performance.now();
    presenter.draw();
    const drawEnd = performance.now();

    fillTimeTotal += fillEnd - fillStart;
    uploadTimeTotal += uploadEnd - fillEnd;
    drawTimeTotal += drawEnd - uploadEnd;
  }

  let frame = 0;
  let nextFrameAt: number | undefined;
  let fpsWindowStart: number | undefined;
  let fpsFrames = 0;
  let requestId: number | undefined;
  let visible = false;
  let generation = 0;

  function resetSample(): void {
    fpsFrames = 0;
    fillTimeTotal = 0;
    uploadTimeTotal = 0;
    drawTimeTotal = 0;
  }

  const tick = (now: number): void => {
    requestId = undefined;
    if (!visible) return;
    nextFrameAt ??= now;

    // Keep the same 60 Hz target and skip missed slots rather than catching up.
    if (now >= nextFrameAt - 1) {
      nextFrameAt += FRAME_INTERVAL *
        Math.max(1, Math.floor((now - nextFrameAt) / FRAME_INTERVAL) + 1);
      render(frame++);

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
    }

    requestId = worker.requestAnimationFrame(tick);
  };

  return (nextVisible: boolean, nextGeneration: number): void => {
    visible = nextVisible;
    generation = nextGeneration;
    if (requestId !== undefined) worker.cancelAnimationFrame(requestId);
    requestId = undefined;
    nextFrameAt = undefined;
    fpsWindowStart = undefined;
    resetSample();
    if (visible) requestId = worker.requestAnimationFrame(tick);
  };
}

let setVisibility: ReturnType<typeof startRenderer> | undefined;
worker.addEventListener("message", (event: MessageEvent<RenderCommand>) => {
  const command = event.data;
  if (command.type === "init") {
    if (setVisibility) throw new Error("Renderer already initialized");
    setVisibility = startRenderer(command.canvas);
  }
  setVisibility?.(command.visible, command.generation);
});
