const canvas = document.querySelector<HTMLCanvasElement>("#canvas");
const fps = document.querySelector<HTMLOutputElement>("#fps");

if (!canvas || !fps) throw new Error("Missing benchmark elements");

const context = canvas.getContext("2d", { alpha: false });
if (!context) throw new Error("Canvas 2D is unavailable");

const FRAME_INTERVAL = 1000 / 60;
const colors = ["#183346", "#24526a", "#39758a", "#24526a"];

const { width, height } = context.canvas;
const imageData = context.getImageData(0, 0, width, height, {pixelFormat: "rgba-unorm8"});
const pixels = new Uint32Array(imageData.data.buffer);

let fillTimeTotal = 0;
let putTimeTotal = 0;

// Baseline: repaint every pixel by updating the raw pixel values.
function render(ctx: CanvasRenderingContext2D, frame: number): void {
  const fillStart = performance.now();
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const red = (x + frame) % 255;
      const green = (y + frame) % 255;
      pixels[y * width + x] = (255 << 24) | (green << 8) | (red);
    }
  }

  const fillEnd = performance.now();
  ctx.putImageData(imageData, 0, 0);
  const putEnd = performance.now();

  fillTimeTotal += fillEnd - fillStart;
  putTimeTotal += putEnd - fillEnd;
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
    render(context, frame++);

    // Count actual render calls, not animation callbacks or the target FPS.
    if (fpsWindowStart === undefined) {
      fpsWindowStart = now;
      fillTimeTotal = 0;
      putTimeTotal = 0;
    } else {
      fpsFrames++;
      const elapsed = now - fpsWindowStart;

      if (elapsed >= 500) {
        fps.value = `${(fpsFrames * 1000 / elapsed).toFixed(1)} FPS · Fill ${(fillTimeTotal / fpsFrames).toFixed(2)} ms · Put ${(putTimeTotal / fpsFrames).toFixed(2)} ms`;
        fpsWindowStart = now;
        fpsFrames = 0;
        fillTimeTotal = 0;
        putTimeTotal = 0;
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
  putTimeTotal = 0;
  fps.value = "-- FPS · Fill -- ms · Put -- ms";
});

requestAnimationFrame(tick);
