import {expect,test} from 'bun:test';
import {ObjectStore,type Convert} from '../src/system/object-store';
import {MemoryPersistence,Conflict} from '../src/system/object-store/persistence';
const text=(value:string)=>({representation:'string',value});
const convert:Convert=async(v,to)=>({representation:to,value:to==='bytes'?new TextEncoder().encode(v.value as string):new TextDecoder().decode(v.value as Uint8Array)});
test('working history, publication, lazy reopening and branching',async()=>{
  const db=new MemoryPersistence(),store=new ObjectStore(db,convert);
  let s=await store.open('doc','bytes','string',text('a'));expect(s.dirty).toBe(true);
  s=await store.publish('doc',s.revision);expect(s.dirty).toBe(false);
  const reopened=new ObjectStore(db,convert);s=await reopened.open('doc','bytes','string',text('ignored'));
  expect(s.revision.kind).toBe('published');expect(reopened.history('doc')).toEqual([]);
  const original=s.revision;s=reopened.commit('doc',s.revision,text('ab'));
  expect(()=>reopened.commit('doc',original,text('stale'))).toThrow(Conflict);
  const branch=s.revision;s=reopened.undo('doc',s.revision);expect(s.dirty).toBe(false);
  s=reopened.commit('doc',s.revision,text('ac'));s=reopened.undo('doc',s.revision);
  if(branch.kind!=='working')throw Error('Expected generation');
  s=reopened.redo('doc',s.revision,branch.generation);expect(s.working.value).toBe('ab');
  s=await reopened.publish('doc',s.revision);expect(s.dirty).toBe(false);
  s=reopened.undo('doc',s.revision);expect(s.dirty).toBe(true);
  s=reopened.discard('doc',s.revision);expect(s.working.value).toBe('ab');expect(s.dirty).toBe(false);
});
test('editing during publication preserves the newer generation',async()=>{
  let release!:()=>void;const gate=new Promise<void>(r=>release=r);
  const db=new MemoryPersistence(),store=new ObjectStore(db,async(v,to)=>{await gate;return convert(v,to);});
  let s=await store.open('doc','bytes','string',text('a'));
  const publication=store.publish('doc',s.revision);s=store.commit('doc',s.revision,text('b'));release();await publication;
  expect(store.read('doc').working.value).toBe('b');expect(store.read('doc').dirty).toBe(true);
  expect(new TextDecoder().decode(await db.bytes((await db.head('doc'))!.hash))).toBe('a');
});
test('mutable aliases do not escape and shared memory is rejected',async()=>{
  const store=new ObjectStore(new MemoryPersistence(),convert),value={representation:'array',value:[1]};
  const s=await store.open('doc','bytes','array',value);value.value[0]=2;(s.working.value as number[])[0]=3;
  expect(store.read('doc').working.value).toEqual([1]);
  expect(()=>store.commit('doc',s.revision,{representation:'array',value:new Uint8Array(new SharedArrayBuffer(1))})).toThrow();
});
test('failed conversion and competing publication preserve working values',async()=>{
  const db=new MemoryPersistence();let fail=false;
  const a=new ObjectStore(db,async(v,to)=>{if(fail)throw Error('Codec failed');return convert(v,to);});
  let s=await a.open('doc','bytes','string',text('first'));s=await a.publish('doc',s.revision);
  const b=new ObjectStore(db,convert);let t=await b.open('doc','bytes','string',text('ignored'));
  s=a.commit('doc',s.revision,text('second'));fail=true;
  await expect(a.publish('doc',s.revision)).rejects.toThrow('Codec failed');
  expect(a.read('doc').dirty).toBe(true);expect(a.read('doc').working.value).toBe('second');
  fail=false;s=await a.publish('doc',s.revision);
  t=b.commit('doc',t.revision,text('competing'));
  await expect(b.publish('doc',t.revision)).rejects.toBeInstanceOf(Conflict);
  expect(b.read('doc').working.value).toBe('competing');expect(b.read('doc').dirty).toBe(true);
  expect((await db.head('doc'))?.id).toBe(s.published?.id);
});
test('subscribers receive independent snapshots and increasing sequence across undo',async()=>{
  const store=new ObjectStore(new MemoryPersistence(),convert);let s=await store.open('doc','bytes','string',text('a'));
  const observed:bigint[]=[];const unsubscribe=store.subscribe('doc',v=>observed.push(v.sequence));
  s=store.commit('doc',s.revision,text('b'));s=store.undo('doc',s.revision);s=store.redo('doc',s.revision);
  unsubscribe();store.undo('doc',s.revision);expect(observed).toEqual([1n,2n,3n]);
});
