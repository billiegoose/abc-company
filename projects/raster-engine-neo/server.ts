import index from "./src/index.html";
import { bundleRenderWorker } from "./worker-build";

const development = process.env.NODE_ENV !== "production";
const productionWorker = development ? undefined : await bundleRenderWorker(true);

const server = Bun.serve({
  hostname: "localhost",
  port: Number(process.env.PORT ?? 3000),
  routes: {
    "/render-worker.js": async () => {
      const worker = productionWorker ?? await bundleRenderWorker(false);
      return new Response(worker, {
        headers: {
          "Content-Type": "text/javascript; charset=utf-8",
          "Cache-Control": "no-store",
        },
      });
    },
    "/editor-font.bin": () => new Response(Bun.file(new URL('../font/exports/Anana-Regular-v2.bin',import.meta.url))),
    "/*": index,
  },
  development,
});

console.log(`Raster Engine Neo: ${server.url}`);
