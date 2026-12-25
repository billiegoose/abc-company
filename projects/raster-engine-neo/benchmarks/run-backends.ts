import { chromium, firefox } from 'playwright';
const build=await Bun.build({entrypoints:[`${import.meta.dir}/backends.ts`],target:'browser',format:'esm'});
if(!build.success)throw new Error(build.logs.map(String).join('\n'));
const source=await build.outputs[0].text();
let passed=0;
const headedFirefox=process.argv.includes("--firefox-headed");
for(const engine of headedFirefox ? [firefox] : [chromium,firefox]){
  const browser=await engine.launch(headedFirefox ? {headless:false,firefoxUserPrefs:{"dom.webgpu.enabled":true,"gfx.webgpu.force-enabled":true}} : {headless:true});
  try{
    const page=await browser.newPage();
    await page.route("http://localhost:8765/", route => route.fulfill({contentType:"text/html",body:"<!doctype html><title>Backend benchmark</title>"}));
    await page.goto("http://localhost:8765/");
    console.log(engine.name(), await page.evaluate(() => ({secure:isSecureContext,webgpu:!!navigator.gpu})));
    const result=await page.evaluate(async ({source})=>{
      const url=URL.createObjectURL(new Blob([source],{type:'text/javascript'}));
      try{return await (await import(url)).compareBackends();}finally{URL.revokeObjectURL(url);}
    },{source});
    console.log(engine.name(),browser.version(),JSON.stringify(result,null,2));passed++;
  }catch(error){console.error(engine.name(),String(error));}finally{await browser.close();}
}
if(!passed)process.exitCode=1;
