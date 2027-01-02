import {expect,test} from 'bun:test';
import {MemoryPersistence,contentHash,Conflict} from '../src/system/object-store/persistence';
test('BLAKE2s-128 canonical identity',()=>{expect(contentHash(new Uint8Array())).toBe('64550d6ffe2c0a01a14aba1eade0200c');});
test('immutable canonical bytes and conditional publication',async()=>{
  const db=new MemoryPersistence(),bytes=new Uint8Array([1,2,3]);
  const request={name:'notes',representation:'bytes@1',expected:null,bytes};
  const first=await db.publish(request);bytes[0]=9;
  const read=await db.bytes(first.hash);expect([...read]).toEqual([1,2,3]);read[0]=8;
  expect([...(await db.bytes(first.hash))]).toEqual([1,2,3]);
  await expect(db.publish(request)).rejects.toBeInstanceOf(Conflict);
  const second=await db.publish({...request,bytes:new Uint8Array([1,2,3]),expected:first.id});
  expect(second.hash).toBe(first.hash);expect(second.id).not.toBe(first.id);expect(second.previous).toBe(first.id);
  expect(await db.head('notes')).toEqual(second);
});
