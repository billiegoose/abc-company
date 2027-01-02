export type ResourceAction='undo'|'redo'|'publish';
export function resolveSystemKey(event:Pick<KeyboardEvent,'key'|'metaKey'|'ctrlKey'|'shiftKey'|'altKey'|'isComposing'>):ResourceAction|undefined {
  if(!(event.metaKey||event.ctrlKey)||event.altKey||event.isComposing)return;
  switch(event.key.toLowerCase()){
    case 's':return event.shiftKey?undefined:'publish';
    case 'z':return event.shiftKey?'redo':'undo';
    case 'y':return event.ctrlKey&&!event.metaKey&&!event.shiftKey?'redo':undefined;
  }
}
