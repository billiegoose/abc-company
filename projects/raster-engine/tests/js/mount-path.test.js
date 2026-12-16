import {test,expect} from 'bun:test';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';
import {appPath} from '../../shared/scene-url.js';
const html=readFileSync(new URL('../../browser/index.html',import.meta.url),'utf8');

test('root and subpath resolve scripts, styles, API and downloads',()=>{
  for(const [base,prefix] of [
    ['http://localhost:31873/',''],
    ['https://goosemac.platypus-skink.ts.net/scene-editor/','/scene-editor'],
    ['https://goosemac.platypus-skink.ts.net/scene-editor/index.html','/scene-editor']
  ]){
    const dom=new JSDOM(html,{url:base});
    try{
      const doc=dom.window.document;
      const script=doc.querySelector('script[src]');
      const css=[...doc.querySelectorAll('link[rel="stylesheet"]')];
      expect(new URL(script.getAttribute('src'),doc.baseURI).pathname).toBe(prefix+'/app.bundle.js');
      expect(css.map(el=>new URL(el.getAttribute('href'),doc.baseURI).pathname)).toEqual([
        prefix+'/fonts/anana-regular.css',prefix+'/fonts/anana-regular-small.css',prefix+'/fonts/chikarego2-rfv2.css',prefix+'/style.css'
      ]);
      for(const route of ['/api/scenes','/api/scenes/My%20Scene','/api/run',
                          '/api/fpga/program','/api/fpga/files/d-programs-test.bin']){
        expect(appPath(route,doc.baseURI)).toBe(prefix+route);
      }
    }finally{dom.window.close();}
  }
});

test('about:blank test documents resolve to root instead of throwing',()=>{
  expect(appPath('/api/run','about:blank')).toBe('/api/run');
  expect(appPath('/api/fpga/program',undefined)).toBe('/api/fpga/program');
});

test('slashless mounts redirect before loading relative assets',()=>{
  expect(html).toContain("location.pathname + '/' + location.search + location.hash");
});
