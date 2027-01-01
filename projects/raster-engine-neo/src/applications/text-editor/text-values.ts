import type {Document} from './contract';
const encoder=new TextEncoder();
const segmenter=new Intl.Segmenter(undefined,{granularity:'grapheme'});
export function normalizeText(text:string):string {return text.toWellFormed().replace(/\r\n?/g,'\n');}
export function boundaries(doc:Document):number[] {
  let offset=0;const result=[0];
  for(const {segment} of segmenter.segment(doc.text)){offset+=encoder.encode(segment).length;result.push(offset);}
  return result;
}
