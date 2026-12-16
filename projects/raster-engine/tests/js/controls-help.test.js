import {test,expect} from 'bun:test';
import {JSDOM} from 'jsdom';
import {blankScene} from '../../shared/scene.js';
import {createFpgaControls} from '../../browser/controls.js';

test('FPGA upload exposes only RDC2 and explains admission requirements',()=>{
  const dom=new JSDOM('<button id="fpga-program"></button><span id="fpga-status"></span><a id="fpga-download" hidden></a>');
  const previous=globalThis.document;
  globalThis.document=dom.window.document;
  try{
    const scene={...blankScene(),width:1920,height:1080};
    const controls=createFpgaControls({getScene:()=>scene});
    const button=document.getElementById('fpga-program');
    expect(document.querySelector('select')).toBeNull();
    expect(button.title).toContain('RDC2');
    expect(button.disabled).toBe(false);
    scene.paletteEvents=[{y:10,layer:1,color:'#ff0000'}];
    controls.markDirty();
    expect(button.title).toContain('constant palette');
    expect(button.disabled).toBe(true);
  }finally{
    globalThis.document=previous;
    dom.window.close();
  }
});
