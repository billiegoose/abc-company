# Raster Engine Neo

A framework-free TypeScript single-page application using Bun and Tailwind CSS.

```sh
bun install
bun run dev
```

Open the local URL printed by Bun (normally `http://localhost:3000`). Development uses Bun's native HTML imports and hot reload.

- `bun run typecheck` — check TypeScript types.
- `bun run build` — bundle the SPA into `dist/` for static hosting. Configure the host to fall back to `index.html` for client-side routes.
- `bun run start` — serve the application with Bun in production mode.

No Node.js, Vite, UI framework, or separate CSS compiler is required.

## WebGL framebuffer experiment

The initial WebGL 2 experiment retained the packed `Uint32Array` Canvas 2D baseline, uploading the reusable RGBA8 buffer into a preallocated texture and drawing one full-screen triangle. The overlay reports average CPU fill, texture upload, and draw submission times over each 500 ms sample. GPU execution and compositing can be asynchronous; these API call timings are not GPU-completion timings. The baseline is preserved in Git for comparison.

### Initial observed timings

Informal measurements reported by the developer in their browser (1080p, 60 FPS target): packed Canvas 2D fill approximately 7 ms, `putImageData` approximately 12 ms; WebGL fill approximately 6–7 ms, texture upload approximately 5–6 ms, draw submission approximately 0.3 ms, and sustained 60 FPS according to the render-loop counter. These are CPU-side API timings, not independently measured GPU completion or display presentation times. Browser and hardware configuration have not been recorded.

## Worker rendering experiment

The WebGL context, reusable pixel buffer, rasterization, and animation loop now live in a dedicated module worker. The main thread transfers the canvas once using `transferControlToOffscreen()` and receives only periodic timing samples; it does not receive or upload frame data. The worker pauses/resumes with page visibility, keeping the same 60 FPS target and measurement boundaries. Bun bundles `/render-worker.js` separately from the HTML entry point for both development and static production builds. Reload the page after editing worker source.

The developer reported equivalent performance after moving rendering into the dedicated worker; exact per-stage worker timings were not recorded.

## Indexed RGB444 framebuffer

The current renderer writes one unsigned byte per pixel, representing a 6-bit palette index. The worker paints horizontal spans with `Uint8Array.fill()` and uploads the 1920 × 1080 buffer to a preallocated `R8UI` texture (2,073,600 bytes rather than 8,294,400 per frame). The fragment shader resolves a constant 64-entry RGB444 palette supplied once as an unsigned integer uniform array, expands each nibble to the full display channel range, and preserves top-to-bottom CPU row ordering. The full-screen triangle uses a static 24-byte vertex buffer with attribute zero enabled to avoid Firefox's desktop OpenGL compatibility warning.

Informal developer measurements on Firefox (Zen), at 1080p and the 60 Hz target: approximately 0.3 ms fill, 2 ms upload, and 0.2 ms draw submission after moving palette lookup to the GPU and using bulk span fills. Chrome was reported to perform even better. These are worker-side measurements, not GPU completion or display presentation timings; the rest of the nominal 16.67 ms frame interval is not a guaranteed CPU/GPU budget.

## Tests

Run `bun test` from this project. The indexed-color framebuffer tests use Bun's
native test runner and a headless Chromium instance provided by Playwright (a
development-only dependency). Install its browser once after installing dependencies:

```sh
bun install
bunx --no-install playwright install chromium
bun test
```

The tests bundle the actual presenter, upload indexed frames to a real WebGL 2
OffscreenCanvas, and compare `readPixels` RGBA bytes against an independent CPU
reference. They cover all 64 palette entries, full-range RGB444 expansion,
orientation, odd-width rows, repeated uploads, and invalid palettes. No dev
server or display is required; a missing browser or WebGL 2 context fails the
suite. Higher-level CPU-only tests can use `bun:test` directly.
