/** A realm is an evaluator, not an application or a state owner. */
export async function createSandbox(source:string){
  const frame=document.createElement('iframe');
  frame.setAttribute('sandbox','allow-scripts');frame.hidden=true;
  const channel=new MessageChannel();
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
  const pending=new Map<number,{resolve:(value:unknown)=>void;reject:(error:Error)=>void}>();
  let serial=0,closed=false;
  function close(){if(closed)return;closed=true;channel.port1.close();frame.remove();for(const p of pending.values())p.reject(new Error('Evaluator closed'));pending.clear();}
  const ready=new Promise<void>((resolve,reject)=>{
    const timeout=setTimeout(()=>{close();reject(new Error('Evaluator startup timed out'));},5000);
    channel.port1.onmessage=({data})=>{
      if(data?.ready===true){clearTimeout(timeout);resolve();return;}
      const p=pending.get(data?.id);if(!p)return;pending.delete(data.id);
      if(data.ok===true)p.resolve(data.value);else p.reject(new Error(String(data.error)));
    };
    frame.addEventListener('load',()=>frame.contentWindow?.postMessage({nonce},'*',[channel.port2]),{once:true});
  });
  // The source is a host-selected, bundled module. No ambient network or storage authority.
  frame.srcdoc=`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'; connect-src 'none'; form-action 'none'; base-uri 'none'"><script nonce="${nonce}">${source.replace(/<\/script/gi,'<\\/script')}<\/script>`;
  document.body.append(frame);
  await ready;
  return {close,async invoke<T>(name:string,...args:unknown[]):Promise<T>{
    if(closed)throw new Error('Evaluator closed');
    const id=++serial;
    return new Promise<T>((resolve,reject)=>{
      const timeout=setTimeout(()=>{pending.delete(id);close();reject(new Error('Invocation timed out'));},5000);
      pending.set(id,{resolve:value=>{clearTimeout(timeout);resolve(value as T);},reject:error=>{clearTimeout(timeout);reject(error);}});
      try{channel.port1.postMessage({id,name,args});}catch(error){clearTimeout(timeout);pending.delete(id);reject(error);}
    });
  }};
}
