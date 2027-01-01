export async function bundleSandbox(kind:'document'|'view',minify:boolean,outdir?:string){
  const result=await Bun.build({entrypoints:[`./src/applications/text-editor/${kind}-endpoint.ts`],target:'browser',format:'iife',minify,outdir,naming:{entry:'[name].[ext]'}});
  if(!result.success)throw new AggregateError(result.logs,'Sandbox build failed');
  const output=result.outputs.find(o=>o.kind==='entry-point');if(!output)throw new Error('Missing sandbox bundle');return output;
}
