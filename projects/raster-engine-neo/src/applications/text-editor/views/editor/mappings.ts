import type {KeyBinding} from 'anana:input';
import type {Direction} from './functions';
export type Action = Readonly<
  | {name:'move';direction:Direction;extend:boolean}
  | {name:'selectAll'}
  | {name:'erase';backward:boolean}
  | {name:'replace';text:string}
>;
const directions = [['ArrowLeft','left'],['ArrowRight','right'],['ArrowUp','up'],['ArrowDown','down'],['Home','line-start'],['End','line-end']] as const;
export const mappings:readonly KeyBinding<Action>[] = Object.freeze([
  ...directions.flatMap(([key,direction])=>[false,true].map(shift=>({key,shift,action:{name:'move' as const,direction,extend:shift}}))),
  {key:'a',primary:true,action:{name:'selectAll'}},
  {key:'Backspace',action:{name:'erase',backward:true}},
  {key:'Delete',action:{name:'erase',backward:false}},
  {key:'Enter',action:{name:'replace',text:'\n'}},
  {key:'Tab',action:{name:'replace',text:'  '}}
]);
