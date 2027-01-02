import type {Revision} from './object-store';

type Group<T>={view:string;action:string;before:T;after:T;children:bigint[];last:number};
// The store owns the graph; the journal groups consecutive incoming edges.
export class InteractionHistory<T> {
  private edges=new Map<bigint,Group<T>>();
  private active:Group<T>|undefined;
  breakGroup(){this.active=undefined;}
  record(child:Revision,view:string,before:T,after:T,action?:string,time=performance.now(),parent?:Revision){
    if(child.kind!=='working')throw Error('Expected working generation');
    const g=this.active;
    if(action!==undefined&&g&&g.view===view&&g.action===action&&time>=g.last&&time-g.last<=1000&&parent?.kind==='working'&&parent.generation===g.children.at(-1)){
      g.children.push(child.generation);g.after=structuredClone(after);g.last=time;this.edges.set(child.generation,g);
    }else{
      const group={view,action:action??'',before:structuredClone(before),after:structuredClone(after),children:[child.generation],last:time};
      this.edges.set(child.generation,group);this.active=action===undefined?undefined:group;
    }
  }
  undoSteps(from:Revision){
    this.breakGroup();if(from.kind!=='working')return 1;
    const group=this.edges.get(from.generation);return group?group.children.indexOf(from.generation)+1:1;
  }
  redoPath(first:bigint){
    this.breakGroup();const group=this.edges.get(first);return group?group.children.slice(group.children.indexOf(first)):[first];
  }
  restore(direction:'undo'|'redo',from:Revision,to:Revision,view:string):T|undefined{
    if(from.kind==='working'&&to.kind==='working'&&from.generation===to.generation)return undefined;
    const child=direction==='undo'?from:to;
    if(child.kind!=='working')return undefined;
    const edge=this.edges.get(child.generation);
    if(!edge||edge.view!==view)return undefined;
    return structuredClone(direction==='undo'?edge.before:edge.after);
  }
  clear(){this.edges.clear();this.breakGroup();}
}
