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

Pixel generation is unchanged from the packed `Uint32Array` Canvas 2D baseline. The WebGL 2 presenter uploads the same reusable RGBA8 buffer into a preallocated texture and draws one full-screen triangle. The overlay reports average CPU fill, texture upload, and draw submission times over each 500 ms sample. GPU execution and compositing can be asynchronous; these API call timings are not GPU-completion timings. The baseline is preserved in Git for comparison.

### Initial observed timings

Informal measurements reported by the developer in their browser (1080p, 60 FPS target): packed Canvas 2D fill approximately 7 ms, `putImageData` approximately 12 ms; WebGL fill approximately 6–7 ms, texture upload approximately 5–6 ms, draw submission approximately 0.3 ms, and sustained 60 FPS according to the render-loop counter. These are CPU-side API timings, not independently measured GPU completion or display presentation times. Browser and hardware configuration have not been recorded.

## Worker rendering experiment

The WebGL context, reusable pixel buffer, rasterization, and animation loop now live in a dedicated module worker. The main thread transfers the canvas once using `transferControlToOffscreen()` and receives only periodic timing samples; it does not receive or upload frame data. The worker pauses/resumes with page visibility, keeping the same 60 FPS target and measurement boundaries. Bun bundles `/render-worker.js` separately from the HTML entry point for both development and static production builds. Reload the page after editing worker source.

The developer reported equivalent performance after moving rendering into the dedicated worker; exact per-stage worker timings were not recorded.
