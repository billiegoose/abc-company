import type {Document} from './contract';
export type {Document} from './contract';
import {boundaries,normalizeText} from './text-values';
export {boundaries} from './text-values';
const encoder = new TextEncoder();
const decoder = new TextDecoder("utf-8",{ignoreBOM:true});
export function document(text:string):Document {return Object.freeze({text:normalizeText(text)});}
export function newDocument():Document {return document('');}
export function replace(doc:Document,start:number,end:number,text:string):Document {
  const stops=boundaries(doc);
  if(start>end||!stops.includes(start)||!stops.includes(end))throw new RangeError('Invalid document range');
  const bytes=encoder.encode(doc.text);
  return document(decoder.decode(bytes.slice(0,start))+document(text).text+decoder.decode(bytes.slice(end)));
}
export function insert(doc:Document,offset:number,text:string):Document {return replace(doc,offset,offset,text);}
export function remove(doc:Document,start:number,end:number):Document {return replace(doc,start,end,'');}

// Canonical UTF-8 is distinct from the editor's working string.
export function encode(doc:Document):Uint8Array {return encoder.encode(doc.text);}
export function decode(bytes:Uint8Array):Document {return Object.freeze({text:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes)});}
