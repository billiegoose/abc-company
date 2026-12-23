import type { RenderCommand, RenderSample } from "./worker-messages";

const canvas = document.querySelector<HTMLCanvasElement>("#canvas");
const fps = document.querySelector<HTMLOutputElement>("#fps");

if (!canvas || !fps) throw new Error("Missing benchmark elements");

const worker = new Worker("/render-worker.js", { type: "module" });
const offscreen = canvas.transferControlToOffscreen();
let generation = 0;

worker.addEventListener("message", (event: MessageEvent<RenderSample>) => {
  const sample = event.data;
  if (sample.type !== "sample" || sample.generation !== generation || document.hidden) return;
  fps.value = `${sample.fps.toFixed(1)} FPS · Fill ${sample.fillMs.toFixed(2)} ms · Upload ${sample.uploadMs.toFixed(2)} ms · Draw ${sample.drawMs.toFixed(2)} ms`;
});

worker.addEventListener("error", (event) => {
  fps.value = `Render worker error: ${event.message || "unable to start"}`;
});

worker.postMessage({ type: "init", canvas: offscreen, visible: !document.hidden, generation } satisfies RenderCommand, [offscreen]);

// Only visibility notifications and the twice-per-second FPS samples cross threads.
document.addEventListener("visibilitychange", () => {
  generation++;
  fps.value = "-- FPS · Fill -- ms · Upload -- ms · Draw -- ms";
  worker.postMessage({ type: "visibility", visible: !document.hidden, generation } satisfies RenderCommand);
});
