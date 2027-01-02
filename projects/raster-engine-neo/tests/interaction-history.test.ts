import {expect,test} from 'bun:test';
import {InteractionHistory} from '../src/system/interaction-history';
import {ObjectStore} from '../src/system/object-store';
import {MemoryPersistence} from '../src/system/object-store/persistence';
import {captureCheckpoint,restoreCheckpoint,initialState} from '../src/applications/text-editor/views/editor/functions';
import {document} from '../src/applications/text-editor/functions';
test('checkpoints follow transitions across branches and are scoped to the originating view',async()=>{
 const store=new ObjectStore(new MemoryPersistence(),async v=>v),history=new InteractionHistory<{caret:number}>();
 const text=(value:string)=>({representation:'string',value});
 const a=await store.open('doc','bytes','string',text('abc'));
 const b=store.commit('doc',a.revision,text('abcd'));history.record(b.revision,'editor',{caret:3},{caret:4});
 let s=store.undo('doc',b.revision);expect(history.restore('undo',b.revision,s.revision,'editor')).toEqual({caret:3});
 expect(history.restore('undo',b.revision,s.revision,'other')).toBeUndefined();
 const c=store.commit('doc',s.revision,text('Xabc'));history.record(c.revision,'editor',{caret:0},{caret:1});
 s=store.undo('doc',c.revision);expect(history.restore('undo',c.revision,s.revision,'editor')).toEqual({caret:0});
 if(b.revision.kind!=='working')throw Error('Expected generation');
 s=store.redo('doc',s.revision,b.revision.generation);expect(history.restore('redo',a.revision,s.revision,'editor')).toEqual({caret:4});
 expect(history.restore('redo',s.revision,s.revision,'editor')).toBeUndefined();
});
test('editor checkpoint restores directional selection without restoring focus or scroll',()=>{
 const doc=document('aé🙂z'),base=initialState();
 const checkpoint=captureCheckpoint({...base,anchor:7,caret:1});
 const state=restoreCheckpoint(doc,{...base,focused:true,scroll:50,preferredX:20},checkpoint);
 expect(state.anchor).toBe(7);expect(state.caret).toBe(1);expect(state.focused).toBe(true);expect(state.scroll).toBe(50);expect(state.preferredX).toBeUndefined();
});

test('rolling one-second grouping traverses atomically and respects action boundaries',async()=>{
 const store=new ObjectStore(new MemoryPersistence(),async v=>v),journal=new InteractionHistory<number>();
 const text=(value:string)=>({representation:'string',value});
 let s=await store.open('doc','bytes','string',text(''));
 const edit=(value:string,action:string,time:number)=>{const before=s;s=store.commit('doc',s.revision,text(value));journal.record(s.revision,'view',(before.working.value as string).length,value.length,action,time,before.revision);};
 edit('a','typing',0);edit('ab','typing',900);edit('abc','typing',1800);edit('abcd','typing',2801);edit('abc','backspace',2900);
 const notifications:bigint[]=[];store.subscribe('doc',v=>notifications.push(v.sequence));
 s=store.undo('doc',s.revision,journal.undoSteps(s.revision));expect(s.working.value).toBe('abcd');
 s=store.undo('doc',s.revision,journal.undoSteps(s.revision));expect(s.working.value).toBe('abc');
 const from=s.revision;s=store.undo('doc',from,journal.undoSteps(from));expect(s.working.value).toBe('');expect(journal.restore('undo',from,s.revision,'view')).toBe(0);
 const first=store.preferredRedo('doc',s.revision)!;const base=s.revision;s=store.redoPath('doc',base,journal.redoPath(first));expect(s.working.value).toBe('abc');expect(journal.restore('redo',base,s.revision,'view')).toBe(3);expect(notifications.length).toBe(4);
 journal.breakGroup();edit('abcX','typing',3000);expect(journal.undoSteps(s.revision)).toBe(1);
});
