import {test,expect} from 'bun:test';
import {JSDOM} from 'jsdom';
import {blankScene} from '../scene.js';
import {createFpgaControls} from './controls.js';

test('FPGA engine descriptions match current RD03 text behavior',()=>{
  const dom=new JSDOM('<button id="fpga-program"></button><span id="fpga-status"></span><a id="fpga-download" hidden></a>');
  const previous=globalThis.document;
  globalThis.document=dom.window.document;
  try{
    const scene={...blankScene(),width:1920,height:1080};
    createFpgaControls({getScene:()=>scene});
    const selector=document.getElementById('fpga-engine');
    expect(selector.value).toBe('demand');
    expect(selector.title).toContain('wraps');
    expect(selector.title).toContain('newlines');
    expect(selector.title).toContain('height');
    expect(selector.title).not.toContain('single-line');
    expect(selector.title).not.toContain('ignored');
    selector.value='baked';
    selector.dispatchEvent(new dom.window.Event('change'));
    expect(selector.title).toContain('constant palette');
    selector.value='scene';
    selector.dispatchEvent(new dom.window.Event('change'));
    expect(selector.title).toContain('Legacy');
  }finally{
    globalThis.document=previous;
    dom.window.close();
  }
});
