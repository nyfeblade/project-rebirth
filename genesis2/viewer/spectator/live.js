let feed=[];
async function poll(){
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),8000);
  try{
    const response=await fetch("./events"+(feed.length?"/"+feed.length:""),{cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
    if(!response.ok)throw new Error();
    const delta=await response.json();
    if(!Array.isArray(delta))throw new Error();
    if(!connected||delta.length){
      const next=feed.concat(delta);
      load(next);
      feed=next;
    }
  }catch{
    connected=false;
    render();
  }finally{
    clearTimeout(timeout);
    if(!end)setTimeout(poll,1000);
  }
}
poll();
