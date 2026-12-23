import tailwind from "bun-plugin-tailwind";
import { bundleRenderWorker } from "./worker-build";

const result = await Bun.build({
  entrypoints: ["./src/index.html"],
  outdir: "./dist",
  target: "browser",
  minify: true,
  plugins: [tailwind],
});

if (!result.success) {
  for (const log of result.logs) console.error(log);
  process.exit(1);
}

for (const output of result.outputs) console.log(output.path);

const worker = await bundleRenderWorker(true, "./dist");
console.log(worker.path);
