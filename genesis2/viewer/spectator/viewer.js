"use strict";
const $ = id => document.getElementById(id);
const write = (id,text) => { $(id).textContent = text; };
const offline = !!$("data").textContent;
const names = {A:"Files + Git",B:"Persistent bytes",C:"Reset bytes"};
const colors = {A:"#f9b36b",B:"#65ead6",C:"#b59afa"};
const number = n => Number.isFinite(n) && n >= 0 ? n : 0;
const count = n => number(n).toLocaleString("en-US");
const text = x => typeof x === "string" ? x.replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/g,"�") : "";
const list = x => Array.isArray(x) ? "[" + x.filter(Number.isFinite).join(", ") + "]" : "—";
let actions=[], info={}, end=null, cursor=-1, follow=!offline, timer=0, connected=offline;
const cards={};
for(const arm of Object.keys(names)){
  const card=document.createElement("article");
  function add(parent,tag,cls,value){
    const el=document.createElement(tag);
    el.className=cls; el.textContent=value; parent.append(el); return el;
  }
  const head=add(card,"div","row","");
  add(head,"h2","",arm+" · "+names[arm]);
  const score=add(head,"span","number","—");
  const bar=add(card,"progress","","");
  bar.setAttribute("aria-label",names[arm]+" accuracy");
  const foot=add(card,"div","row","");
  cards[arm]={card,score,bar,rate:add(foot,"small","",""),tokens:add(foot,"small","","")};
  $("cards").append(card);
}
function drawTrack(){
  const c=$("track"), w=c.width=Math.max(1,Math.ceil(c.clientWidth*2)),h=c.height=72;
  const g=c.getContext("2d"), cell=w/Math.max(1,actions.length);
  actions.forEach((a,i)=>{
    g.fillStyle=colors[a.arm]; g.globalAlpha=i>cursor ? 0.3 : 1;
    const size=a.final===true?58:34;
    g.fillRect(i*cell,h-size,Math.max(1,cell-3),size);
    if(a.final===true && a.passed!==true){
      g.fillStyle="#ff9287";g.fillRect(i*cell,1,Math.max(1,cell-3),7);
    }
  });
  if(cursor>=0){
    g.globalAlpha=1;g.strokeStyle="#fff";g.lineWidth=3;
    g.strokeRect(cursor*cell+1,2,Math.max(2,cell-5),h-4);
  }
}
function bytes(a,i){return Math.min(256,number(a?.blocks?.[i]));}
function drawMemory(a){
  const c=$("memory"),g=c.getContext("2d");
  for(let i=0;i<256;i++){
    const n=bytes(a,i),v=Math.sqrt(n/256);
    g.fillStyle=n?"rgb("+[40+63*v,107+130*v,113+99*v].map(Math.round).join(",")+")":"#263342";
    g.fillRect((i%16)*40,Math.floor(i/16)*40,36,36);
  }
  const available=Array.isArray(a?.blocks) && a.blocks.length===256;
  write("occupied",available?count(a.occupied)+" nonzero bytes · 65,536 capacity":"No byte snapshot");
  write("percent",available?(100*number(a.occupied)/65536).toFixed(2)+"%":"—");
  c.setAttribute("aria-label",$("occupied").textContent);
  write("hover","256 blocks · 256 bytes each");
}
$("memory").onpointermove=e=>{
  const rect=$("memory").getBoundingClientRect(),a=actions[cursor];
  if(!Array.isArray(a?.blocks))return;
  const coordinate=v=>Math.min(15,Math.max(0,Math.floor(v*16)));
  const i=coordinate((e.clientX-rect.left)/rect.width)+16*coordinate((e.clientY-rect.top)/rect.height);
  write("hover","Block "+i+" · "+bytes(a,i)+" / 256 bytes");
};
$("memory").onpointerleave=()=>write("hover","256 blocks · 256 bytes each");
function render(){
  const a=actions[cursor], n=actions.length;
  const state=end?(end.complete===true?"Complete":"Stopped"):offline?"Partial":connected?"Live":"Reconnecting";
  write("status",(offline?"Replay · ":end?"Live feed · ":"")+state);
  $("status").className=end?.complete===false||(!connected&&!offline)?"warn":"";
  const mode=text(info.mode);
  write("mode",mode==="fixture"?"Fixture · scripted":mode||"");
  write("identity",[text(info.model),text(info.client),info.workers?count(info.workers)+(info.workers===1?" worker":" workers"):""].filter(Boolean).join(" · ")||"Waiting for a session");
  write("seed",info.jobs?"Seed "+count(info.seed)+" · "+count(info.jobs)+" jobs":"");
  write("notice",end?.complete===true?"":text(end?.reason)||(!connected&&!offline?"Waiting for the event feed. Showing the last available snapshot.":""));
  $("notice").hidden=!$("notice").textContent;
  let usd=0,seconds=0;
  for(const [arm,c] of Object.entries(cards)){
    c.card.hidden=Array.isArray(info.arms)&&!info.arms.includes(arm);
    const jobs=new Map();
    let tokens=0,spent=0;
    for(let i=0;i<=cursor;i++){
      const item=actions[i]; if(item.arm!==arm)continue;
      if(item.final===true)jobs.set(item.job,item.passed===true);
      tokens+=number(item.input_tokens)+number(item.output_tokens);
      usd+=number(item.usd);seconds+=number(item.seconds);spent++;
    }
    const passed=[...jobs.values()].filter(Boolean).length;
    c.card.className="card "+arm+(arm===a?.arm?" selected":"");
    c.score.textContent=jobs.size?passed+"/"+jobs.size:"—";
    c.bar.max=jobs.size||1;c.bar.value=passed;
    c.rate.textContent=jobs.size?Math.round(100*passed/jobs.size)+"% correct":"No final results";
    c.tokens.textContent=count(tokens)+" tokens · "+spent+(spent===1?" action":" actions");
  }
  write("total","Through selected action · "+seconds.toFixed(1)+" s · $"+usd.toFixed(4)+" estimated · Scores count final jobs only");
  write("position",n?"Action "+(cursor+1)+" / "+n:"No actions");
  $("timeline").max=Math.max(n,1);$("timeline").value=cursor+1;
  $("timeline").disabled=n<2;
  $("play").disabled=n<2;
  $("prev").disabled=cursor<1;
  $("next").disabled=cursor>=n-1;
  $("latest").disabled=follow||(!n&&offline);
  write("latest",offline||end?"Last ↗":follow?"Following":"Follow live");
  drawTrack();drawMemory(a);
  $("inspector").className="panel "+(a?.arm||"");
  write("title",a?a.arm+" · "+names[a.arm]+" / Job "+count(a.job):"Action detail");
  write("meta",a?"Worker "+count(a.worker)+" · Attempt "+count(a.attempt)+" · "+(a.ok===true?"Executed":"Execution failed"):"");
  write("result",a?a.final===true?a.passed===true?"Passed":"Missed":"Attempt":"");
  $("result").hidden=!a;
  $("result").className=a && (a.ok!==true || (a.final===true&&a.passed!==true))?"warn":"";
  const op=info.history?["Approve","Revise","Recall","Merge","Recall pair"][a?.inputs?.[0]]:null;
  write("request",op?op+"  ·  Customer "+count(a.job):"");
  write("goal",a?text(a.goal):end||offline?"No actions recorded.":"Waiting for the first action.");
  for(const key of ["inputs","output"])write(key,list(a?.[key]));
  const src=a?.trace?.inherited;
  $("saved").hidden=!src;
  write("origin",src?"Stored source at "+count(src.address)+" · Last change in job "+count(src.job):"");
  write("source",text(src?.source));
  const writes=a?.trace?.writes;
  write("writes",writes?.length?("Changed bytes"+(a.changed>writes.length?" · first "+writes.length:"")+"\n"+writes.map(([i,x,y])=>"["+i+"]   "+x+" → "+y).join("\n")):"");
  const checks=a?.checks;
  write("checks",a?(a.public?"Public match · "+checks.filter(Boolean).length+" / "+checks.length+" extra checks passed"+(a.blank_public===false?" · Lost on blank memory":""):"No public match"):"");
  write("program",text(a?.program)||"—");
  $("program").scrollTop=0;
  write("error",text(a?.error));$("error").hidden=!$("error").textContent;
  write("usage",a?[count(a.input_tokens)+" in / "+count(a.output_tokens)+" out",number(a.seconds).toFixed(2)+" s","$"+number(a.usd).toFixed(4),count(a.fuel)+" fuel",count(a.changed)+" changed","Calls "+list(a.calls)].join(" · "):"");
}
function pause(){
  clearInterval(timer);timer=0;write("play","▶ Play");
}
function select(i,tail=false){
  follow=tail&&!offline&&!end;
  cursor=Math.min(actions.length-1,Math.max(0,i));
  if(cursor===actions.length-1)pause();
  render();
}
function load(events){
  if(!Array.isArray(events))throw new Error();
  info=events.find(e=>e?.kind==="start")||{};
  end=events.find(e=>e?.kind==="end")||null;
  actions=events.filter(e=>e?.kind==="action"&&typeof e.arm==="string"&&Object.hasOwn(names,e.arm));
  connected=true;
  select(follow||cursor<0?actions.length-1:cursor,follow);
}
$("track").onclick=e=>{
  if(!actions.length)return;
  const rect=$("track").getBoundingClientRect();
  pause();
  select(Math.floor((e.clientX-rect.left)*actions.length/rect.width));
};
$("timeline").oninput=e=>{pause();select(Number(e.target.value)-1);};
$("prev").onclick=()=>{pause();select(cursor-1);};
$("next").onclick=()=>{pause();select(cursor+1);};
$("latest").onclick=()=>select(actions.length-1,true);
function play(){
  pause();
  if(cursor>=actions.length-1)select(0);
  follow=false;
  write("play","Ⅱ Pause");
  timer=setInterval(()=>select(cursor+1),Number($("speed").value));
}
$("play").onclick=()=>timer?pause():play();
$("speed").onchange=()=>{if(timer)play();};
window.addEventListener("resize",drawTrack);
if(offline){
  try{load(JSON.parse(atob($("data").textContent)));}
  catch{write("status","Invalid recording");}
}else render();
