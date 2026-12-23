// Bun's HTML bundler does not discover Worker(new URL(...)) entry points.
export async function bundleRenderWorker(minify: boolean, outdir?: string) {
  const result = await Bun.build({
    entrypoints: ["./src/render-worker.ts"],
    target: "browser",
    minify,
    outdir,
    naming: { entry: "[name].[ext]" },
  });
  if (!result.success) throw new AggregateError(result.logs, "Render worker build failed");
  const worker = result.outputs.find((output) => output.kind === "entry-point");
  if (!worker) throw new Error("Render worker entry point was not emitted");
  return worker;
}
