import { createFramebufferPresenter } from "./presenter";

const canvas = document.querySelector<HTMLCanvasElement>("#canvas");
const fps = document.querySelector<HTMLOutputElement>("#fps");

if (!canvas || !fps) throw new Error("Missing benchmark elements");

const presenter = createFramebufferPresenter(canvas);

const FRAME_INTERVAL = 1000 / 60;
const { width, height } = canvas;
const pixels = new Uint32Array(width * height);
const rgba = new Uint8Array(pixels.buffer);

let fillTimeTotal = 0;
let uploadTimeTotal = 0;
let drawTimeTotal = 0;

// Keep the CPU pixel generation identical to the Canvas 2D baseline.
function render(frame: number): void {
  const fillStart = performance.now();
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const red = (x + frame) % 255;
      const green = (y + frame) % 255;
      pixels[y * width + x] = (255 << 24) | (green << 8) | (red);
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

const tick = (now: number): void => {
  nextFrameAt ??= now;

  // Allow a small timestamp tolerance for displays running at nominal 60 Hz.
  if (now >= nextFrameAt - 1) {
    // Skip missed slots instead of trying to render multiple frames at once.
    nextFrameAt += FRAME_INTERVAL * Math.max(1, Math.floor((now - nextFrameAt) / FRAME_INTERVAL) + 1);
    render(frame++);

    // Count actual render calls, not animation callbacks or the target FPS.
    if (fpsWindowStart === undefined) {
      fpsWindowStart = now;
      fillTimeTotal = 0;
      uploadTimeTotal = 0;
      drawTimeTotal = 0;
    } else {
      fpsFrames++;
      const elapsed = now - fpsWindowStart;

      if (elapsed >= 500) {
        fps.value = `${(fpsFrames * 1000 / elapsed).toFixed(1)} FPS · Fill ${(fillTimeTotal / fpsFrames).toFixed(2)} ms · Upload ${(uploadTimeTotal / fpsFrames).toFixed(2)} ms · Draw ${(drawTimeTotal / fpsFrames).toFixed(2)} ms`;
        fpsWindowStart = now;
        fpsFrames = 0;
        fillTimeTotal = 0;
        uploadTimeTotal = 0;
        drawTimeTotal = 0;
      }
    }
  }

  requestAnimationFrame(tick);
};

// Background tabs pause animation callbacks; restart the measurement on return.
document.addEventListener("visibilitychange", () => {
  nextFrameAt = undefined;
  fpsWindowStart = undefined;
  fpsFrames = 0;
  fillTimeTotal = 0;
  uploadTimeTotal = 0;
  drawTimeTotal = 0;
  fps.value = "-- FPS · Fill -- ms · Upload -- ms · Draw -- ms";
});

requestAnimationFrame(tick);
