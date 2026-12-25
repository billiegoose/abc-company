import { chromium, firefox } from 'playwright';
import { cpus } from 'node:os';
import { benchmark } from './scanline';

const args = process.argv.slice(2);
const engines = args.filter(arg => !arg.startsWith('--'));
const selected = engines.length ? engines : ['bun', 'chromium', 'firefox'];
if (selected.some(engine => !['bun', 'chromium', 'firefox'].includes(engine))) {
  throw new Error('Expected bun, chromium, or firefox');
}
const quick = args.includes('--quick');
const samples = quick ? 5 : 15;
const batch = quick ? 3 : 10;
console.log(`${cpus()[0]?.model}; ${process.platform}/${process.arch}; 1920x1080; ${samples} samples x ${batch} frames`);

function report(engine: string, results: ReturnType<typeof benchmark>) {
  console.log(`\n${engine} (ms/frame)`);
  console.table(results.map(r => ({
    workload: r.workload,
    instructions: r.instructions,
    baseline: r.baseline.median.toFixed(3),
    experiment: r.experimental.median.toFixed(3),
    baselineP90: r.baseline.p90.toFixed(3),
    experimentP90: r.experimental.p90.toFixed(3),
    speedup: r.speedup.toFixed(2) + "x",
  })));
  if (args.includes('--json')) console.log(JSON.stringify({ engine, results }));
}

for (const engine of selected) {
  if (engine === 'bun') {
    report(`Bun ${Bun.version} (JavaScriptCore)`, benchmark(samples, batch));
    continue;
  }
  const build = await Bun.build({
    entrypoints: [`${import.meta.dir}/scanline.ts`],
    target: 'browser',
    format: 'esm',
  });
  if (!build.success) throw new Error(build.logs.map(String).join('\n'));
  const bundle = await build.outputs[0].text();
  const browser = await (engine === 'chromium' ? chromium : firefox).launch({ headless: true });
  try {
    const page = await browser.newPage();
    const results = await page.evaluate(async ({ bundle, samples, batch }) => {
      const url = URL.createObjectURL(new Blob([bundle], { type: 'text/javascript' }));
      try {
        const mod = await import(url);
        return mod.benchmark(samples, batch);
      } finally {
        URL.revokeObjectURL(url);
      }
    }, { bundle, samples, batch });
    report(`${engine} ${browser.version()}`, results);
  } finally {
    await browser.close();
  }
}
