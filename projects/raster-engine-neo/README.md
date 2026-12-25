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

Both backends consume the same byte-aligned scanline programs. The WebGL worker decodes into a reusable one-byte-per-pixel framebuffer and uploads it to an R8UI texture. WebGPU decodes directly into an RGBA8 storage texture. Both resolve a 64-entry RGB444 palette using pre-expanded colors. Rendering runs in a dedicated worker with a 60 Hz target.

## Scanline instruction format

Each instruction is a little-endian unsigned 32-bit word. The two most significant bits select the opcode. Palette indices occupy bytes and must be in 0–63.

| Opcode | Instruction | Bits 31:24 | Bits 23:16 | Bits 15:8 | Bits 7:0 |
|---|---|---|---|---|---|
| 00 | LITERAL | Color 3 | Color 2 | Color 1 | Color 0 |
| 01 | RUN | 0x40 | Length high | Length low | Color |
| 10 | SET_COLORS | 0x80 | Reserved (zero) | Foreground | Background |
| 11 | MASK | 0xC0 OR length | Mask high | Mask middle | Mask low |

LITERAL emits four colors, low byte first. RUN emits 0–65,535 pixels. SET_COLORS emits no pixels and sets persistent mask colors. MASK emits 0–24 pixels, least-significant bit first, selecting foreground for 1 and background for 0. Colors start at zero for each row. Zero-length RUN and MASK are no-ops. Valid programs emit exactly the scanline width; malformed input is unspecified. The CPU decoder receives a reusable DataView covering the same bytes as its output subarray.

## Benchmarks

- `?benchmark=decoders` or `bun run bench:scanline`: verified 1080p decoder throughput for RUN, MASK, LITERAL and MIXED workloads.
- `?benchmark=1` or `bun run bench:backends`: compare JS + WebGL and WebGPU using identical diamond scanline programs, with five-frame RGBA verification, completed-frame latency and uncapped batch throughput.

GPU timings and CPU submission timings are distinct from display presentation times.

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
