import { expandPalette } from "./palette";

export const decoderShader = `
struct Params { width: u32, height: u32, phase: u32, period: u32, dynamicRows: u32 }
@group(0) @binding(0) var<storage, read> words: array<u32>;
@group(0) @binding(1) var<storage, read> offsets: array<u32>;
@group(0) @binding(2) var pixels: texture_storage_2d<rgba8unorm, write>;
@group(0) @binding(4) var<storage, read> palette: array<vec4f>;
@group(0) @binding(3) var<uniform> params: Params;
fn color(index: u32) -> vec4f {
  return palette[index];
}
@compute @workgroup_size(32)
fn decode(@builtin(global_invocation_id) id: vec3u) {
  // Eight invocations decode each row; each owns one column residue.
  let y = id.x / 8u;
  let lane = id.x % 8u;
  if (y >= params.height) { return; }
  let row = select((y * 1080u / params.height + params.phase) % params.period, y, params.dynamicRows != 0u);
  var x = 0u;
  var fg = color(0u);
  var bg = fg;
  for (var i = offsets[row]; i < offsets[row + 1u]; i++) {
    let word = words[i];
    switch (word >> 30u) {
      case 0u: {
        if ((x) % 8u == lane) { textureStore(pixels, vec2u(x, y), color(word & 255u)); }
        if ((x + 1u) % 8u == lane) { textureStore(pixels, vec2u(x + 1u, y), color((word >> 8u) & 255u)); }
        if ((x + 2u) % 8u == lane) { textureStore(pixels, vec2u(x + 2u, y), color((word >> 16u) & 255u)); }
        if ((x + 3u) % 8u == lane) { textureStore(pixels, vec2u(x + 3u, y), color(word >> 24u)); }
        x += 4u;
      }
      case 1u: {
        let n = (word >> 8u) & 65535u;
        let rgba = color(word & 255u);
        for (var j = (lane + 8u - x % 8u) % 8u; j < n; j += 8u) { textureStore(pixels, vec2u(x + j, y), rgba); }
        x += n;
      }
      case 2u: { fg = color((word >> 8u) & 255u); bg = color(word & 255u); }
      default: {
        let n = (word >> 24u) & 63u;
        for (var j = (lane + 8u - x % 8u) % 8u; j < n; j += 8u) {
          textureStore(pixels, vec2u(x + j, y), select(bg, fg, ((word >> j) & 1u) != 0u));
        }
        x += n;
      }
    }
  }
}`;
const presentationShader = `
@group(0) @binding(0) var pixels: texture_2d<f32>;
@vertex fn vertex(@builtin(vertex_index) i: u32) -> @builtin(position) vec4f {
  let positions = array<vec2f, 3>(vec2f(-1,-1), vec2f(3,-1), vec2f(-1,3));
  return vec4f(positions[i], 0, 1);
}
@fragment fn fragment(@builtin(position) p: vec4f) -> @location(0) vec4f {
  return textureLoad(pixels, vec2i(p.xy), 0);
}`;

export async function createWebGPUBackend(canvas: OffscreenCanvas, palette: Uint32Array, programs: readonly Uint32Array[], offscreenBenchmark = false, dynamicRows = false) {
  const rgba = expandPalette(palette);
  if (!navigator.gpu) throw new Error('WebGPU unavailable');
  const adapter = await navigator.gpu.requestAdapter();
  if (!adapter) throw new Error('No WebGPU adapter');
  const timed = adapter.features.has('timestamp-query');
  const device = await adapter.requestDevice({ requiredFeatures: timed ? ['timestamp-query'] : [] });
  const context = canvas.getContext('webgpu') as GPUCanvasContext | null;
  if (!context) throw new Error('WebGPU canvas unavailable');
  const format = navigator.gpu.getPreferredCanvasFormat();
  context.configure({ device, format, alphaMode: 'opaque' });
  const { width, height } = canvas;
  const benchmarkTarget = offscreenBenchmark ? device.createTexture({size: [width, height], format, usage: GPUTextureUsage.RENDER_ATTACHMENT | GPUTextureUsage.COPY_SRC}) : undefined;
  const offsets = new Uint32Array(programs.length + 1);
  for (let i = 0; i < programs.length; i++) offsets[i + 1] = offsets[i] + programs[i].length;
  const words = new Uint32Array(dynamicRows ? width * height : offsets[programs.length]);
  programs.forEach((row, i) => words.set(row, offsets[i]));
  const buffer = (data: Uint32Array | Float32Array, usage: GPUBufferUsageFlags) => {
    const b = device.createBuffer({ size: data.byteLength, usage: usage | GPUBufferUsage.COPY_DST });
    device.queue.writeBuffer(b, 0, data.slice());
    return b;
  };
  const instructions = buffer(words, GPUBufferUsage.STORAGE);
  const directory = buffer(offsets, GPUBufferUsage.STORAGE);
  const colors = buffer(rgba, GPUBufferUsage.STORAGE);
  const paramsData = new Uint32Array([width, height, 0, programs.length, Number(dynamicRows), 0, 0, 0]);
  const params = buffer(paramsData, GPUBufferUsage.UNIFORM);
  const pixels = device.createTexture({ size: [width, height], format: "rgba8unorm", usage: GPUTextureUsage.STORAGE_BINDING | GPUTextureUsage.TEXTURE_BINDING });
  const pixelView = pixels.createView();
  const compute = await device.createComputePipelineAsync({ layout: 'auto', compute: { module: device.createShaderModule({ code: decoderShader }), entryPoint: 'decode' } });
  const renderModule = device.createShaderModule({ code: presentationShader });
  const render = await device.createRenderPipelineAsync({ layout: 'auto', vertex: { module: renderModule, entryPoint: 'vertex' }, fragment: { module: renderModule, entryPoint: 'fragment', targets: [{ format }] } });
  const computeGroup = device.createBindGroup({layout: compute.getBindGroupLayout(0), entries: [
    {binding: 0, resource: {buffer: instructions}},
    {binding: 1, resource: {buffer: directory}},
    {binding: 2, resource: pixelView},
    {binding: 3, resource: {buffer: params}},
    {binding: 4, resource: {buffer: colors}},
  ]});
  const renderGroup = device.createBindGroup({layout: render.getBindGroupLayout(0), entries: [{binding: 0, resource: pixelView}]});
  const query = timed ? device.createQuerySet({ type: 'timestamp', count: 4 }) : undefined;
  const resolve = timed ? device.createBuffer({ size: 32, usage: GPUBufferUsage.QUERY_RESOLVE | GPUBufferUsage.COPY_SRC }) : undefined;
  const readback = timed ? device.createBuffer({ size: 32, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ }) : undefined;
  let pending = false;
  let warnedInvalidTimestamp = false;
  let timing: { computeMs: number; renderMs: number } | undefined;
  return {
    device, adapterInfo: adapter.info,
    async readRGBA() {
      if (!benchmarkTarget) throw new Error("No benchmark target");
      const stride = Math.ceil(width * 4 / 256) * 256;
      const read = device.createBuffer({size: stride * height, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ});
      try {
        const encoder = device.createCommandEncoder();
        encoder.copyTextureToBuffer({texture: benchmarkTarget}, {buffer: read, bytesPerRow: stride}, [width,height]);
        device.queue.submit([encoder.finish()]);
        await read.mapAsync(GPUMapMode.READ);
        const raw = new Uint8Array(read.getMappedRange());
        const rgba = new Uint8Array(width*height*4);
        for (let y=0;y<height;y++) rgba.set(raw.subarray(y*stride,y*stride+width*4),y*width*4);
        if (format === "bgra8unorm") for(let i=0;i<rgba.length;i+=4) {const r=rgba[i];rgba[i]=rgba[i+2];rgba[i+2]=r;}
        read.unmap();
        return rgba;
      } finally {read.destroy();}
    },
    updatePrograms(rows: readonly Uint32Array[]) {
      if (!dynamicRows || rows.length !== height) throw new Error("Invalid dynamic scanlines");
      let used = 0;
      for (let y = 0; y < height; y++) {
        offsets[y] = used;
        words.set(rows[y], used);
        used += rows[y].length;
      }
      offsets[height] = used;
      device.queue.writeBuffer(instructions, 0, words, 0, used);
      device.queue.writeBuffer(directory, 0, offsets);
    },
    takeTiming() { const result = timing; timing = undefined; return result; },
    async benchmarkPass(kind: 'compute' | 'render', count: number) {
      await device.queue.onSubmittedWorkDone();
      const target = kind === 'render' ? device.createTexture({ size: [width, height], format, usage: GPUTextureUsage.RENDER_ATTACHMENT }) : undefined;
      const queries = timed ? device.createQuerySet({type: 'timestamp', count: 2}) : undefined;
      const resolved = timed ? device.createBuffer({size: 16, usage: GPUBufferUsage.QUERY_RESOLVE | GPUBufferUsage.COPY_SRC}) : undefined;
      const mapped = timed ? device.createBuffer({size: 16, usage: GPUBufferUsage.COPY_DST | GPUBufferUsage.MAP_READ}) : undefined;
      try {
        const encoder = device.createCommandEncoder();
        const timestampWrites = queries ? {querySet: queries, beginningOfPassWriteIndex: 0, endOfPassWriteIndex: 1} : undefined;
        if (kind === 'compute') {
          const pass = encoder.beginComputePass({timestampWrites});
          pass.setPipeline(compute); pass.setBindGroup(0, computeGroup);
          for (let i = 0; i < count; i++) pass.dispatchWorkgroups(Math.ceil(height * 8 / 32));
          pass.end();
        } else {
          const view = target!.createView();
          for (let i = 0; i < count; i++) {
            const pass = encoder.beginRenderPass({colorAttachments: [{view, loadOp: 'clear', storeOp: 'store', clearValue: {r:0,g:0,b:0,a:1}}], timestampWrites: queries && (i === 0 || i === count-1) ? {querySet: queries, ...(i === 0 ? {beginningOfPassWriteIndex: 0} : {}), ...(i === count-1 ? {endOfPassWriteIndex: 1} : {})} : undefined});
            pass.setPipeline(render); pass.setBindGroup(0, renderGroup); pass.draw(3); pass.end();
          }
        }
        if (queries) {encoder.resolveQuerySet(queries,0,2,resolved!,0);encoder.copyBufferToBuffer(resolved!,0,mapped!,0,16);}
        const commands = encoder.finish();
        const start = performance.now();
        device.queue.submit([commands]);
        await device.queue.onSubmittedWorkDone();
        const completedMs = (performance.now()-start)/count;
        let timestampMs: number | null = null;
        if (mapped) {
          await mapped.mapAsync(GPUMapMode.READ);
          const t = new BigUint64Array(mapped.getMappedRange());
          const duration = Number(t[1]-t[0])/1e6;
          if (t[0] !== 0n && duration > 0 && duration <= completedMs*count+10) timestampMs = duration/count;
          mapped.unmap();
        }
        return {completedMs, timestampMs};
      } finally {target?.destroy();queries?.destroy();resolved?.destroy();mapped?.destroy();}
    },
    draw(frame: number, measureTiming = true) {
      paramsData[2] = Math.floor(frame * 2 + 1e-6) % programs.length;
      device.queue.writeBuffer(params, 0, paramsData);
      const encoder = device.createCommandEncoder();
      const measure = measureTiming && !!query && !pending;
      const pass = encoder.beginComputePass(measure ? { timestampWrites: { querySet: query!, beginningOfPassWriteIndex: 0, endOfPassWriteIndex: 1 } } : {});
      pass.setPipeline(compute); pass.setBindGroup(0, computeGroup); pass.dispatchWorkgroups(Math.ceil(height * 8 / 32)); pass.end();
      const computeCommands = encoder.finish();
      const presentation = device.createCommandEncoder();
      const draw = presentation.beginRenderPass({ colorAttachments: [{ view: (benchmarkTarget ?? context.getCurrentTexture()).createView(), loadOp: 'clear', storeOp: 'store', clearValue: { r: 0, g: 0, b: 0, a: 1 } }], ...(measure ? { timestampWrites: { querySet: query!, beginningOfPassWriteIndex: 2, endOfPassWriteIndex: 3 } } : {}) });
      draw.setPipeline(render); draw.setBindGroup(0, renderGroup); draw.draw(3); draw.end();
      if (measure) { presentation.resolveQuerySet(query!, 0, 4, resolve!, 0); presentation.copyBufferToBuffer(resolve!, 0, readback!, 0, 32); pending = true; }
      // Separate submissions avoid observed storage-texture visibility corruption
      // on Adreno 740 without a CPU-side completion barrier.
      device.queue.submit([computeCommands]);
      device.queue.submit([presentation.finish()]);
      if (measure) void readback!.mapAsync(GPUMapMode.READ).then(() => {
        const t = new BigUint64Array(readback!.getMappedRange());
        if (t[1] >= t[0] && t[3] >= t[2] && t[0] !== 0n && t[2] !== 0n) {
          timing = { computeMs: Number(t[1] - t[0]) / 1e6, renderMs: Number(t[3] - t[2]) / 1e6 };
        } else if (!warnedInvalidTimestamp) {
          console.warn('Invalid WebGPU timestamps:', Array.from(t, value => value.toString()));
          warnedInvalidTimestamp = true;
        }
        readback!.unmap(); pending = false;
      }, () => { pending = false; });
    },
  };
}
