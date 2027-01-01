import {bundleSandbox} from "./sandbox-build";
import index from "./src/index.html";
import { bundleRenderWorker } from "./worker-build";

const development = process.env.NODE_ENV !== "production";
const productionWorker = development ? undefined : await bundleRenderWorker(true);

const server = Bun.serve({
  hostname: "localhost",
  port: Number(process.env.PORT ?? 3000),
  routes: {
    "/document-endpoint.js": async()=>new Response(await bundleSandbox("document",!development),{headers:{"Content-Type":"text/javascript","Cache-Control":"no-store"}}),
    "/view-endpoint.js": async()=>new Response(await bundleSandbox("view",!development),{headers:{"Content-Type":"text/javascript","Cache-Control":"no-store"}}),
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
