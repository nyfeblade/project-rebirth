let lastFeed=null;
async function poll(){
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),8000);
  try{
    const response=await fetch("./events",{cache:"no-store",credentials:"omit",redirect:"error",signal:controller.signal});
    if(!response.ok)throw new Error();
    const raw=await response.text();
    if(!connected||lastFeed!==raw){
      load(JSON.parse(raw));
      lastFeed=raw;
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
