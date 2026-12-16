import {test, expect} from 'bun:test';
import {createServer} from '../../http/server.ts';

test('alternate font assets are served without changing the default', async () => {
  const server = createServer(0);
  try {
    for (const [path, mime] of [
      ['anana-regular-small.css', 'text/css'],
      ['Anana-Regular-Small.woff2', 'font/woff2'],
      ['Anana-Regular-Small.ttf', 'font/ttf'],
      ['anana-regular-small-supported-characters.txt', 'application/octet-stream'],
      ['chikarego2-rfv2.css', 'text/css'],
      ['ChiKareGo2-RFV2.woff2', 'font/woff2'],
      ['ChiKareGo2-RFV2.ttf', 'font/ttf'],
      ['chikarego2-supported-characters.txt', 'application/octet-stream'],
      ['Anana-Regular.woff2', 'font/woff2'],
    ]) {
      const response = await fetch(new URL('/fonts/' + path, server.url));
      expect(response.status).toBe(200);
      expect(response.headers.get('Content-Type')).toBe(mime);
      expect(new Uint8Array(await response.arrayBuffer())).toEqual(new Uint8Array(await Bun.file(new URL('../../fonts/' + path, import.meta.url)).arrayBuffer()));
    }
  } finally {
    server.stop(true);
  }
});
