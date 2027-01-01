export type KeyBinding<Action> = Readonly<{key:string;primary?:boolean;shift?:boolean;action:Action}>;
export type KeyInput = Readonly<{key:string;primary:boolean;shift:boolean;alt:boolean}>;
export function resolveKey<Action>(bindings:readonly KeyBinding<Action>[],input:KeyInput):Action|undefined {
  if(input.alt)return undefined;
  return bindings.find(b=>b.key.toLowerCase()===input.key.toLowerCase()&&(b.primary??false)===input.primary&&(b.shift??false)===input.shift)?.action;
}
