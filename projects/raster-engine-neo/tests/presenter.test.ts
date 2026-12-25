import { afterAll, beforeAll, describe, expect, test } from "bun:test";
import { chromium } from "playwright";
import type { Browser, Page } from "playwright";

let browser: Browser | undefined;
let page: Page;
let presenterSource: string;

beforeAll(async () => {
  const build = await Bun.build({
    entrypoints: [`${import.meta.dir}/../src/presenter.ts`],
    target: "browser",
    format: "esm",
  });
  if (!build.success) throw new Error(build.logs.map(String).join("\n"));
  presenterSource = await build.outputs[0].text();
  browser = await chromium.launch({
    headless: true,
    args: ["--enable-unsafe-swiftshader"],
  });
  page = await browser.newPage();
}, 30_000);

afterAll(async () => {
  await browser?.close();
});

// Run the production presenter in a real WebGL 2 context. Read back before
// returning to the browser event loop, so preserveDrawingBuffer isn't needed.
// WebGL readPixels returns rows bottom-to-top in RGBA byte order.
async function renderFrames(width: number, height: number, palette: number[], frames: number[][]) {
  return page.evaluate(async ({ source, width, height, palette, frames }) => {
    const url = URL.createObjectURL(new Blob([source], { type: "text/javascript" }));
    try {
      const { createFramebufferPresenter } = await import(url) as typeof import("../src/presenter");
      const canvas = new OffscreenCanvas(width, height);
      const presenter = createFramebufferPresenter(canvas, new Uint32Array(palette));
      const gl = canvas.getContext("webgl2");
      if (!gl) throw new Error("WebGL 2 is required for framebuffer tests");
      const results: number[][] = [];
      for (const frame of frames) {
        presenter.upload(new Uint8Array(frame));
        presenter.draw();
        const rgba = new Uint8Array(width * height * 4);
        gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, rgba);
        const error = gl.getError();
        if (error !== gl.NO_ERROR) throw new Error(`WebGL error: 0x${error.toString(16)}`);
        results.push(Array.from(rgba));
      }
      return results;
    } finally {
      URL.revokeObjectURL(url);
    }
  }, { source: presenterSource, width, height, palette, frames });
}

// Independent integer reference for RGB444 expansion and WebGL readback order.
function expectedRGBA(width: number, height: number, palette: number[], indices: number[]) {
  const rgba: number[] = [];
  for (let y = height - 1; y >= 0; y--) {
    for (let x = 0; x < width; x++) {
      const rgb = palette[indices[y * width + x]];
      rgba.push(Math.floor(rgb / 256) * 17, Math.floor(rgb / 16) % 16 * 17, rgb % 16 * 17, 255);
    }
  }
  return rgba;
}

function testPalette(): number[] {
  // All 64 entries are distinct, and each RGB channel exercises all 16 levels.
  return Array.from({ length: 64 }, (_, i) =>
    (i % 16) * 256 + (Math.floor(i / 16) * 4 + i % 4) * 16 + (i * 7 + 3) % 16,
  );
}

describe("indexed-color framebuffer decoder (WebGL 2)", () => {
  test("expands RGB444 exactly, preserves horizontal order, and flips CPU rows", async () => {
    const palette = Array<number>(64).fill(0);
    palette[1] = 0xf00;
    palette[2] = 0x0f0;
    palette[3] = 0x00f;
    palette[4] = 0x123;
    palette[63] = 0xfff;
    // Three-byte rows also exercise UNPACK_ALIGNMENT=1.
    const [rgba] = await renderFrames(3, 2, palette, [[1, 2, 3, 4, 0, 63]]);
    expect(rgba).toEqual([
      17, 34, 51, 255, 0, 0, 0, 255, 255, 255, 255, 255,
      255, 0, 0, 255, 0, 255, 0, 255, 0, 0, 255, 255,
    ]);
  });

  test("resolves every palette index and every channel level", async () => {
    const palette = testPalette();
    const indices = Array.from({ length: 64 }, (_, i) => (i * 37 + 11) % 64);
    const [rgba] = await renderFrames(8, 8, palette, [indices]);
    expect(rgba).toEqual(expectedRGBA(8, 8, palette, indices));
  });

  test("uploads consecutive frames into the same presenter without stale pixels", async () => {
    const palette = testPalette();
    const first = Array.from({ length: 15 }, (_, i) => i * 3);
    const second = first.map(index => 63 - index);
    const frames = [first, second, first];
    const rgba = await renderFrames(5, 3, palette, frames);
    expect(rgba).toEqual(frames.map(frame => expectedRGBA(5, 3, palette, frame)));
  });

  test("rejects a palette with the wrong number of entries", async () => {
    await expect(renderFrames(1, 1, Array(63).fill(0), [[0]]))
      .rejects.toThrow("Expected 64 RGB444 palette entries");
  });

  test("rejects palette values outside RGB444", async () => {
    const palette = testPalette();
    palette[63] = 0x1000;
    await expect(renderFrames(1, 1, palette, [[0]]))
      .rejects.toThrow("Expected 64 RGB444 palette entries");
  });
});
