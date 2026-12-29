import { compareFrameDecoders } from "../benchmarks/frame";
import { supportsWasmSimd } from "./wasm-decoder";
import { benchmark as benchmarkDecoder } from "../benchmarks/scanline";
import { compareBackends } from "../benchmarks/backends";
import type { RenderCommand, RenderSample } from "./worker-messages";

const canvas = document.querySelector<HTMLCanvasElement>("#canvas");
const fps = document.querySelector<HTMLOutputElement>("#fps");

if (!canvas || !fps) throw new Error("Missing benchmark elements");

const params = new URLSearchParams(location.search);
const fullscreenButton = document.querySelector<HTMLButtonElement>("#fullscreen")!;
const stage = canvas.closest("main")!;
fullscreenButton.hidden = params.has("benchmark");
const isFullscreen = () => document.fullscreenElement === stage || stage.classList.contains("immersive");
function updateFullscreen() {
  const active = isFullscreen();
  fullscreenButton.textContent = active ? "Exit fullscreen" : "Fullscreen";
  fullscreenButton.setAttribute("aria-label", active ? "Exit fullscreen" : "Enter fullscreen");
  fullscreenButton.setAttribute("aria-pressed", String(active));
}
fullscreenButton.addEventListener("click", async () => {
  if (stage.classList.contains("immersive")) {
    stage.classList.remove("immersive");
  } else if (document.fullscreenElement === stage) {
    await document.exitFullscreen();
  } else {
    try {
      if (!document.fullscreenEnabled || !stage.requestFullscreen) throw new Error("Native fullscreen unavailable");
      await stage.requestFullscreen();
    } catch {
      stage.classList.add("immersive");
    }
  }
  updateFullscreen();
  canvas.focus({preventScroll:true});
});
document.addEventListener("fullscreenchange", updateFullscreen);
updateFullscreen();

const scene = params.get("scene") === "sprites" ? "sprites" : params.get("scene") === "diamonds" ? "diamonds" : "christmas";
const requestedBackend = params.get("backend");
const backend = requestedBackend === "webgpu" || requestedBackend === "webgl" || requestedBackend === "js" ? (requestedBackend === "js" ? "webgl" : requestedBackend) : supportsWasmSimd() ? "wasm" : "webgl";
if (new URLSearchParams(location.search).has("benchmark")) {
  canvas.hidden = true;
  fps.hidden = true;
  const results = document.querySelector<HTMLPreElement>("#benchmark-results")!;
  results.hidden = false;
  const copy = document.querySelector<HTMLButtonElement>("#copy-results")!;
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    const value = results.textContent ?? "";
    try {
      if (!navigator.clipboard) throw new Error("Clipboard API unavailable");
      await navigator.clipboard.writeText(value);
      copy.textContent = "Copied!";
    } catch {
      const field = document.createElement("textarea");
      field.value = value;
      field.style.cssText = "position:fixed;top:0;left:0;opacity:0";
      document.body.append(field);
      field.focus(); field.select(); field.setSelectionRange(0, value.length);
      let copied = false;
      try { copied = document.execCommand("copy"); } catch {} finally { field.remove(); }
      if (!copied) {
        const selection = window.getSelection();
        const range = document.createRange(); range.selectNodeContents(results);
        selection?.removeAllRanges(); selection?.addRange(range);
      }
      copy.textContent = copied ? "Copied!" : "Selected — copy manually";
    }
  });
  results.textContent = "Starting benchmark…";
  const mode = new URLSearchParams(location.search).get("benchmark");
  const run = async () => {
    if (mode === "frame") return compareFrameDecoders(message => { results.textContent = message; }, scene === "sprites" ? "sprites" : "christmas");
    if (mode === "decoders") {
      results.textContent = "Benchmarking scanline decoder…";
      await new Promise<void>(resolve => setTimeout(resolve, 50));
      return { width: 1920, height: 1080, decoderOnly: true, results: benchmarkDecoder().map(({samples, ...r}) => r) };
    }
    return compareBackends(message => { results.textContent = message; });
  };
  void run().then(result => {
    results.textContent = JSON.stringify(result, null, 2);
    copy.disabled = false;
    console.log("Raster benchmark", result);
  }).catch(error => { results.textContent = String(error); copy.disabled = false; });
} else if (params.get("scene") === "breakout") {
  void import('./breakout-demo').then(({startBreakout})=>startBreakout(canvas,fps)).catch(error=>{fps.value=String(error);});
} else if (params.get("scene") === "editor") {
  void import('./editor-demo').then(({startEditor})=>startEditor(canvas,fps)).catch(error=>{fps.value=String(error);});
} else {
const worker = new Worker("/render-worker.js", { type: "module" });
const offscreen = canvas.transferControlToOffscreen();
let generation = 0;

worker.addEventListener("message", (event: MessageEvent<RenderSample | { type: "error"; message: string }>) => {
  const sample = event.data;
  if (sample.type === "error") { fps.value = sample.message; return; }
  if (sample.type !== "sample" || sample.generation !== generation || document.hidden) return;
  if (sample.backend === "webgpu") {
    fps.value = `WebGPU · ${sample.fps.toFixed(1)} FPS · CPU submit ${sample.drawMs.toFixed(2)} ms · GPU compute ${sample.gpuComputeMs?.toFixed(2) ?? "N/A"} ms · GPU draw ${sample.gpuRenderMs?.toFixed(2) ?? "N/A"} ms`;
    return;
  }
  fps.value = `${sample.backend === "wasm" ? "WASM + WebGL" : "JS + WebGL"} · ${sample.fps.toFixed(1)} FPS · Fill ${sample.fillMs.toFixed(2)} ms · Upload ${sample.uploadMs.toFixed(2)} ms · Draw ${sample.drawMs.toFixed(2)} ms`;
});

worker.addEventListener("error", (event) => {
  fps.value = `Render worker error: ${event.message || "unable to start"}`;
});

worker.postMessage({ type: "init", canvas: offscreen, backend, scene, visible: !document.hidden, generation } satisfies RenderCommand, [offscreen]);

// Only visibility notifications and the twice-per-second FPS samples cross threads.
document.addEventListener("visibilitychange", () => {
  generation++;
  fps.value = "-- FPS · Fill -- ms · Upload -- ms · Draw -- ms";
  worker.postMessage({ type: "visibility", visible: !document.hidden, generation } satisfies RenderCommand);
});

}
