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

## Rendering

All three backends consume the same byte-aligned scanline programs. WASM + WebGL is the default, using the handwritten SIMD128 WAT decoder when supported and JS + WebGL otherwise. Select JS + WebGL with `?backend=webgl` or WebGPU with `?backend=webgpu`. The WebGL worker decodes into a reusable one-byte-per-pixel framebuffer and uploads it to an R8UI texture. WebGPU decodes directly into an RGBA8 storage texture. Both resolve a 64-entry RGB444 palette using pre-expanded colors. Rendering runs in a dedicated worker with a 60 Hz target.

## Scanline instruction format

Each instruction is a little-endian unsigned 32-bit word. The two most significant bits select the opcode. Palette indices occupy bytes and must be in 0–63.

| Opcode | Instruction | Bits 31:24 | Bits 23:16 | Bits 15:8 | Bits 7:0 |
|---|---|---|---|---|---|
| 00 | LITERAL | Color 3 | Color 2 | Color 1 | Color 0 |
| 01 | RUN | 0x40 | Length high | Length low | Color |
| 10 | SET_COLORS | 0x80 | Reserved (zero) | Foreground | Background |
| 11 | MASK | 0xC0 OR length | Mask high | Mask middle | Mask low |

LITERAL emits four colors, low byte first. RUN emits 0–65,535 pixels. SET_COLORS emits no pixels and sets persistent mask colors. MASK emits 0–24 pixels, least-significant bit first, selecting foreground for 1 and background for 0. Colors start at zero for each row. Zero-length RUN and MASK are no-ops. Valid programs emit exactly the scanline width; malformed input is unspecified. The CPU decoder receives a reusable DataView covering the same bytes as its output subarray.

## Glyph stress demo

Open `?scene=sprites` for 4,096 independently moving, overlapping, multicolor bitmap sprites, using 100 reusable glyph resources (8–32 pixels per dimension). The scene uses the actual Y-program decoder, not GPU sprite drawing. All three presentation backends are supported.

Use `?scene=sprites&benchmark=frame` for the same verified combined decoder benchmark on this glyph-only workload.

## Benchmarks

- `?benchmark=frame`: compare complete JavaScript and WASM + SIMD Y-to-indexed-pixel decoding on 130 Christmas frames at 1080p (30 warmup, 100 timed). Reports frame decoding, scanline decoding (including WASM program transfer), directly measured combined latency and throughput, and encode-inclusive estimates. Verifies every X-program word and indexed pixel. Copyable JSON; excludes GPU upload and presentation.

- `?benchmark=decoders` or `bun run bench:scanline`: verified 1080p decoder throughput for RUN, MASK, LITERAL, MIXED, PREDICTABLE and RANDOMIZED workloads. Compares JavaScript and SIMD128 WASM. The latter specializes MASK expansion for lengths up to 24 and copies four consecutive LITERAL words at once when available. Rebuild the production SIMD module with `bun run wasm/build-wat.ts` (requires wasm-tools). No Rust toolchain is required.
- `?benchmark=1` or `bun run bench:backends`: compare JS + WebGL, SIMD WASM + WebGL, and WebGPU using identical diamond scanline programs, with five-frame RGBA verification, completed-frame latency and uncapped batch throughput.

GPU timings and CPU submission timings are distinct from display presentation times.

### Firefox WebGPU verification

Run `bun run bench:backends --firefox-headed` to enable WebGPU in a temporary Playwright Firefox profile and run the full backend benchmark. Install Firefox with `bunx --no-install playwright install firefox` if needed. On the tested MacBook, headless Firefox exposes the API with these preferences but cannot obtain an adapter; headed Firefox can.

Firefox 162.0.1 passed all five RGBA reference frames using the byte-aligned decoder and separate compute/presentation submissions. Median batch throughput was 300 FPS for WebGPU versus 211.3 FPS for JS + WebGL at 1080p. Chrome on Adreno 740 also passed five-frame verification before diagnostic cleanup.

Firefox completed-frame latency was approximately 100 ms, consistent with the periodic device polling described in [Mozilla bug 1870699](https://bugzilla.mozilla.org/show_bug.cgi?id=1870699). This includes completion-notification overhead and should not be interpreted as GPU execution time. GPU timestamps were unavailable on the tested Firefox configuration; batch throughput is a more useful comparison here.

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

### WebGPU cooperative decoding

The WebGPU backend uses eight invocations per scanline, with each invocation owning every eighth pixel. It expands the palette directly into an RGBA storage texture. On the Adreno 740, this configuration achieved 556 FPS in the 1080p diamonds benchmark, versus 361 FPS for the original single-lane decoder and 487 FPS for WASM SIMD in the eight-lane comparison. These are device-specific median batch measurements, not guaranteed frame rates. WASM SIMD remains the default.

Visit `?benchmark=backends` to compare the three production backends, or `?benchmark=decoders` for CPU decoder measurements. Both reports have a Copy results button.

All live demos render on every worker `requestAnimationFrame` callback, supporting 120 Hz and higher refresh rates when the browser supplies them. Animation speed is based on elapsed visible time rather than callback count. Actual FPS depends on browser scheduling, display settings and scene cost.
