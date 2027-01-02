import {blake2s} from '@noble/hashes/blake2.js';
export type Publication = Readonly<{id:string;name:string;representation:string;hash:string;previous:string|null;timestamp:number}>;
export type PublicationRequest = Readonly<{name:string;representation:string;expected:string|null;bytes:Uint8Array}>;
export interface Persistence {
  head(name:string):Promise<Publication|null>;
  bytes(hash:string):Promise<Uint8Array>;
  publish(request:PublicationRequest):Promise<Publication>;
}
export function contentHash(bytes:Uint8Array):string {
  return Array.from(blake2s(bytes,{dkLen:16}),b=>b.toString(16).padStart(2,'0')).join('');
}
export class Conflict extends Error {constructor(){super('Resource revision conflict');this.name='Conflict';}}
function prepare(request:PublicationRequest){
  const bytes=request.bytes.slice();
  const publication:Publication=Object.freeze({id:crypto.randomUUID(),name:request.name,representation:request.representation,hash:contentHash(bytes),previous:request.expected,timestamp:Date.now()});
  return {bytes,publication};
}
function checkBytes(existing:Uint8Array|undefined,bytes:Uint8Array){
  if(existing&&(existing.length!==bytes.length||existing.some((b,i)=>b!==bytes[i])))throw Error('Content hash collision');
}
export class MemoryPersistence implements Persistence {
  private values=new Map<string,Uint8Array>();
  private heads=new Map<string,Publication>();
  private publications=new Map<string,Publication>();
  async head(name:string){return this.heads.get(name)??null;}
  async bytes(hash:string){const bytes=this.values.get(hash);if(!bytes)throw Error('Missing canonical value');return bytes.slice();}
  async publish(request:PublicationRequest){
    const {bytes,publication:p}=prepare(request);
    if((this.heads.get(p.name)?.id??null)!==p.previous)throw new Conflict();
    checkBytes(this.values.get(p.hash),bytes);
    if(!this.values.has(p.hash))this.values.set(p.hash,bytes);
    this.publications.set(p.id,p);this.heads.set(p.name,p);return p;
  }
}
function result<T>(request:IDBRequest<T>):Promise<T>{return new Promise((resolve,reject)=>{request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);});}
function completion(tx:IDBTransaction):Promise<void>{return new Promise((resolve,reject)=>{tx.oncomplete=()=>resolve();tx.onabort=()=>reject(tx.error??Error('Transaction aborted'));});}
export class IndexedPersistence implements Persistence {
  private constructor(private db:IDBDatabase){}
  static async open(name='anana-neo-objects-v1'){
    const request=indexedDB.open(name,1);
    request.onupgradeneeded=()=>{for(const store of ['values','heads','publications'])request.result.createObjectStore(store);};
    const db=await result(request);db.onversionchange=()=>db.close();return new IndexedPersistence(db);
  }
  close(){this.db.close();}
  async head(name:string):Promise<Publication|null>{return (await result(this.db.transaction('heads').objectStore('heads').get(name)))??null;}
  async bytes(hash:string):Promise<Uint8Array>{const value=await result(this.db.transaction('values').objectStore('values').get(hash));if(!(value instanceof Uint8Array))throw Error('Missing canonical value');return value;}
  async publish(request:PublicationRequest):Promise<Publication>{
    const {bytes,publication:p}=prepare(request);
    const tx=this.db.transaction(['values','heads','publications'],'readwrite');
    const done=completion(tx);void done.catch(()=>{});
    const heads=tx.objectStore('heads'),values=tx.objectStore('values');
    try{
      const current:Publication|undefined=await result(heads.get(p.name));
      if((current?.id??null)!==p.previous)throw new Conflict();
      const existing:Uint8Array|undefined=await result(values.get(p.hash));
      checkBytes(existing,bytes);
      if(!existing)values.add(bytes,p.hash);
      tx.objectStore('publications').add(p,p.id);heads.put(p,p.name);
      await done;return p;
    }catch(error){try{tx.abort();}catch{}await done.catch(()=>{});throw error;}
  }
}
