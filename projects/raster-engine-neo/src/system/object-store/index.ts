import {Conflict,type Persistence,type Publication} from './persistence';
export type TypedValue=Readonly<{representation:string;value:unknown}>;
export type Revision=Readonly<{kind:'published';id:string}|{kind:'working';generation:bigint}>;
export type Snapshot=Readonly<{name:string;revision:Revision;working:TypedValue;published:Publication|null;dirty:boolean;sequence:bigint}>;
export type Convert=(value:TypedValue,to:string)=>Promise<TypedValue>;
type Node={value:TypedValue;parent:bigint|null;children:bigint[];preferred?:bigint};
type Resource={name:string;canonical:string;workingType:string;published:Publication|null;base:TypedValue;nodes:Map<bigint,Node>;current:bigint|null;saved:bigint|null;sequence:bigint;publishing:boolean};
let nextGeneration=0n;
const clone=<T>(value:T):T=>structuredClone(value);
// Reject shared memory: structuredClone alone does not isolate SharedArrayBuffer.
function own(value:TypedValue):TypedValue{
  const seen=new Set<object>();
  function visit(v:unknown){
    if(typeof v==='function'||typeof v==='symbol')throw Error('Unsupported working value');
    if(typeof v!=='object'||v===null||seen.has(v))return;
    seen.add(v);
    if(typeof SharedArrayBuffer!=='undefined'&&(v instanceof SharedArrayBuffer||(ArrayBuffer.isView(v)&&v.buffer instanceof SharedArrayBuffer)))throw Error('Shared memory is not a working value');
    if(v instanceof ArrayBuffer||ArrayBuffer.isView(v))return;
    if(v instanceof Map){for(const [k,x] of v){visit(k);visit(x);}return;}
    if(v instanceof Set){for(const x of v)visit(x);return;}
    const proto=Object.getPrototypeOf(v);
    if(!Array.isArray(v)&&proto!==Object.prototype&&proto!==null)throw Error('Unsupported working value object');
    for(const descriptor of Object.values(Object.getOwnPropertyDescriptors(v))){
      if(!('value' in descriptor))throw Error('Accessors are not working values');
      visit(descriptor.value);
    }
  }
  visit(value);return clone(value);
}
export class ObjectStore {
  private resources=new Map<string,Resource>();
  private opening=new Map<string,Promise<Snapshot>>();
  private listeners=new Map<string,Set<(snapshot:Snapshot)=>void>>();
  constructor(private persistence:Persistence,private convert:Convert){}
  private resource(name:string){const r=this.resources.get(name);if(!r)throw Error('Resource not open');return r;}
  private revision(r:Resource):Revision{return r.current===null?{kind:'published',id:r.published!.id}:{kind:'working',generation:r.current};}
  private check(r:Resource,expected:Revision){const actual=this.revision(r);if(actual.kind==='published'?expected.kind!=='published'||actual.id!==expected.id:expected.kind!=='working'||actual.generation!==expected.generation)throw new Conflict();}
  private snapshot(r:Resource):Snapshot{return {name:r.name,revision:this.revision(r),working:own(r.current===null?r.base:r.nodes.get(r.current)!.value),published:clone(r.published),dirty:r.current!==null&&r.current!==r.saved,sequence:r.sequence};}
  private changed(r:Resource){r.sequence++;for(const listener of this.listeners.get(r.name)??[]){try{listener(this.snapshot(r));}catch(error){console.error('Object store subscriber',error);}}return this.snapshot(r);}
  private node(r:Resource,value:TypedValue,parent:bigint|null){const generation=++nextGeneration;r.nodes.set(generation,{value,parent,children:[]});if(parent!==null){const p=r.nodes.get(parent)!;p.children.push(generation);p.preferred=generation;}return generation;}
  async open(name:string,canonical:string,workingType:string,initial:TypedValue):Promise<Snapshot>{
    if(this.resources.has(name))return this.read(name);
    const pending=this.opening.get(name);if(pending)return pending;
    const initialOwned=own(initial);
    const task=(async()=>{
      const published=await this.persistence.head(name);
      if(published&&published.representation!==canonical)throw Error('Canonical representation mismatch');
      const base=published?own(await this.convert({representation:canonical,value:await this.persistence.bytes(published.hash)},workingType)):initialOwned;
      if(base.representation!==workingType)throw Error('Working representation mismatch');
      const r:Resource={name,canonical,workingType,published,base,nodes:new Map(),current:null,saved:null,sequence:0n,publishing:false};
      if(!published)r.current=this.node(r,base,null);
      this.resources.set(name,r);return this.snapshot(r);
    })();
    this.opening.set(name,task);try{return await task;}finally{this.opening.delete(name);}
  }
  read(name:string){return this.snapshot(this.resource(name));}
  commit(name:string,expected:Revision,value:TypedValue){
    const r=this.resource(name);this.check(r,expected);
    if(value.representation!==r.workingType)throw Error('Working representation mismatch');
    const next=own(value);
    if(r.current===null){r.current=this.node(r,r.base,null);r.saved=r.current;}
    r.current=this.node(r,next,r.current);return this.changed(r);
  }
  undo(name:string,expected:Revision,steps=1){
    const r=this.resource(name);this.check(r,expected);
    if(!Number.isSafeInteger(steps)||steps<1)throw Error('Invalid traversal length');
    let current=r.current;const edges:[bigint,bigint][]=[];
    for(let i=0;i<steps;i++){
      if(current===null||r.nodes.get(current)!.parent===null)break;
      const parent=r.nodes.get(current)!.parent!;edges.push([parent,current]);current=parent;
    }
    if(!edges.length)return this.snapshot(r);
    for(const [parent,child] of edges)r.nodes.get(parent)!.preferred=child;
    r.current=current;return this.changed(r);
  }
  redo(name:string,expected:Revision,target?:bigint){
    const r=this.resource(name);this.check(r,expected);
    if(r.current===null)return this.snapshot(r);
    const next=target??r.nodes.get(r.current)!.preferred;
    return next===undefined?this.snapshot(r):this.redoPath(name,expected,[next]);
  }
  redoPath(name:string,expected:Revision,path:readonly bigint[]){
    const r=this.resource(name);this.check(r,expected);let current=r.current;
    const edges:[bigint,bigint][]=[];
    for(const next of path){
      if(current===null||!r.nodes.get(current)!.children.includes(next))throw Error('Not a redo branch');
      edges.push([current,next]);current=next;
    }
    if(!edges.length)return this.snapshot(r);
    for(const [parent,child] of edges)r.nodes.get(parent)!.preferred=child;
    r.current=current;return this.changed(r);
  }
  preferredRedo(name:string,expected:Revision){
    const r=this.resource(name);this.check(r,expected);
    return r.current===null?undefined:r.nodes.get(r.current)!.preferred;
  }
  history(name:string){const r=this.resource(name);return [...r.nodes].map(([generation,n])=>({generation,parent:n.parent,children:[...n.children]}));}
  async publish(name:string,expected:Revision){
    const r=this.resource(name);this.check(r,expected);
    if(r.publishing)throw Error('Publication already in progress');
    if(r.current===null)return this.snapshot(r);
    const generation=r.current,value=own(r.nodes.get(generation)!.value);
    r.publishing=true;
    try{
      const canonical=await this.convert(value,r.canonical);
      if(canonical.representation!==r.canonical||!(canonical.value instanceof Uint8Array))throw Error('Invalid canonical representation');
      const bytes=own(canonical).value as Uint8Array;
      const published=await this.persistence.publish({name,representation:r.canonical,expected:r.published?.id??null,bytes});
      r.published=published;r.saved=generation;r.base=value;return this.changed(r);
    }finally{r.publishing=false;}
  }
  discard(name:string,expected:Revision){const r=this.resource(name);this.check(r,expected);if(r.publishing)throw Error('Publication in progress');if(!r.published)throw Error('Cannot discard unpublished resource');r.nodes.clear();r.current=null;r.saved=null;return this.changed(r);}
  subscribe(name:string,listener:(snapshot:Snapshot)=>void){let set=this.listeners.get(name);if(!set)this.listeners.set(name,set=new Set());set.add(listener);return ()=>{set!.delete(listener);};}
}
