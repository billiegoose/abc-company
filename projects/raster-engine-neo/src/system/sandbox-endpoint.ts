export function serveFunctions(functions:Readonly<Record<string,(...args:any[])=>unknown>>){
  function bind(event:MessageEvent){
    if(event.source!==parent||event.ports.length!==1)return;
    removeEventListener('message',bind);
    const port=event.ports[0];
    port.onmessage=async({data})=>{
      const {id,name,args}=data;
      try{
        if(!Object.hasOwn(functions,name)||!Array.isArray(args))throw new Error('Unknown function');
        port.postMessage({id,ok:true,value:await functions[name](...args)});
      }catch(error){port.postMessage({id,ok:false,error:String(error)});}
    };
    port.postMessage({ready:true});
  }
  addEventListener('message',bind);
}
