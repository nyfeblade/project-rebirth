"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const data = JSON.parse(atob(byId("payload").content.textContent));
  const run = data.summary;
  // All guest data stays in text nodes. Display control characters literally.
  const safe = value => String(value).replace(/[\u0000-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g,
    ch => "\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0"));
  const set = (id, value) => { byId(id).textContent = safe(value); };
  function add(parent,tag,text="") {
    const item=document.createElement(tag);
    item.textContent=safe(text);
    parent.append(item);
    return item;
  }
  const num = n => n.toLocaleString("en-US");
  const name = s => s[0].toUpperCase()+s.slice(1).replaceAll("_"," ");
  const vector = v => "["+v.join(", ")+"]";
  const clients = {claude:"Claude Code",codex:"Codex",opencode:"OpenCode"};
  const client=Object.hasOwn(clients,run.client)?clients[run.client]:run.client;
  function metrics(id,items){
    const dl=byId(id);
    dl.replaceChildren();
    for(const [label,val] of items){
      const group=add(dl,"div");
      add(group,"dt",label);
      add(group,"dd",val);
    }
  }
  const total = field => Object.values(run.arms).reduce((n,r)=>n+r[field],0);
  set("context","World "+data.world+" of "+run.worlds.length+"   /   "+run.format);
  const stream=run.stream;
  const toolRun=run.format.startsWith("genesis-tools-");
  set("heading",toolRun?"Tool session":name(run.mission));
  set("source",client+"  ·  "+run.model+"  ·  "+run.dispatch+"  ·  "+(run.ancestry==="root"?"Original world":"Parent "+run.ancestry));
  if(run.session){
    const s=run.session;
    if(s.order){
      set("heading","Agent's choice");
      add(byId("source"),"div","Task order · "+s.order.join(" → "));
      if(s.pending.length) add(byId("source"),"div","Still open · "+s.pending.join(", "));
    }
    const reason=s.reason==="limit"?"Budget exhausted":"All goals declared done";
    add(byId("source"),"div",s.actions+"/"+run.config.steps+" actions · "+(run.config.steps-s.actions)+" unused");
    add(byId("source"),"div",reason+" · "+s.declared+"/"+s.goals+" declared · "+s.unstarted+" unstarted · Ungraded");
  }
  if(stream){
    const policy=run.config.manual?"Manual":"Agent choice";
    set("items","Requests");
    add(byId("source"),"div",policy+" · "+stream.requests+" requests · "+stream.automatic+" without inference · Ungraded");
    const costs=byId("costs");
    add(costs,"h3","Request handling");
    if(run.config.repairs){
      add(costs,"p","Up to "+run.config.repairs+" extra decisions per failure · "+stream.repair_calls+" repair decisions · "+num(stream.repair_tokens)+" repair tokens");
      add(costs,"p",stream.repaired+"/"+stream.retried+" retried requests delivered · Delivery does not imply correctness.");
    }
    if(run.config.order){
      add(costs,"p",stream.planning_calls+" planning decisions · "+num(stream.planning_tokens)+" planning tokens · "+stream.code_calls+" code decisions");
      add(costs,"p",run.config.manual?"Manual control · Planner disabled · Matched to "+run.config.order:"Option order "+run.config.order+" · The planner recommends an approach. The machine executes the submitted program.");
    }
    add(costs,"p",stream.direct+" direct · "+stream.install+" installations · "+stream.automatic+" automatic · "+stream.failed+" failed");
    add(costs,"p",stream.recoveries+" recoveries in "+stream.interruptions+" interruptions · "+stream.activations+" activations");
    add(costs,"p",stream.transactions+" VM transactions · "+stream.discarded_transactions+" discarded · "+stream.component_errors+" component errors");
    add(costs,"p","Successful delivery means output was produced. Use score-stream to check accuracy. Guest time sums supervised decisions only.");
  }
  metrics("totals",[[stream?"Decisions":"Run calls",num(run.calls)],["Tokens",num(total("tokens"))],["Fuel",num(total("fuel"))],[stream?"Guest time":"Elapsed",num(Math.round(run.elapsed))+"s"]]);
  const modal=byId("details");
  byId("more").onclick=()=>modal.showModal();
  byId("close").onclick=()=>modal.close();
  for(const [arm,r] of Object.entries(run.arms)){
    const tr=add(byId("conditions"),"tr");
    for(const val of [name(arm),r.passed===null?"Ungraded":r.passed+"/"+r.tasks,r.attempts,num(r.tokens),num(r.fuel),r.probes?r.probes_passed+"/"+r.probes:"—"]) add(tr,"td",val);
  }
  if(run.workflow_cost){
    const costs=run.workflow_cost;
    const block=byId("costs");
    add(block,"h3","Production with setup");
    add(block,"p","Inheritance includes all preparation. Equipped includes a single operator setup of "+num(costs.kit.source_bytes)+" source bytes and "+num(costs.kit.public_fuel)+" fuel. Human labor is unpriced."+(costs.prior_investment_unknown?" Parent costs are unknown and excluded.":""));
    const table=add(add(block,"div"),"table");
    table.parentElement.className="scroll";
    const header=add(add(table,"thead"),"tr");
    for(const key of ["Condition","Source bytes","Over limit","Unmeasured","Tokens","Public fuel","Writes"]) add(header,"th",key);
    const body=add(table,"tbody");
    for(const arm of ["inherit","empty","equipped"]){
      const r=costs[arm],tr=add(body,"tr");
      for(const value of [name(arm),num(r.source_bytes),num(run.arms[arm].over_limit+(arm==="inherit"?(run.arms.prepare?.over_limit||0):0)),num(r.unmeasured),num(r.tokens),num(r.public_fuel),num(r.writes)]) add(tr,"td",value);
    }
  }
  metrics("meta",[
    ["Journal",run.digest],["Parent",run.parent ? run.ancestry+" · "+run.parent.digest+" · world "+run.parent.world+" · "+(run.parent.at||"final"):"None"],
    ["Client",client],["Image",run.image],["Driver",run.driver],["Model",run.model],["Manifest",run.model_digest],
    ["Policy",run.policy],["Dispatch",run.dispatch],["Reference",run.prompt_version],["Settings",JSON.stringify(run.config)]
  ]);
  const filter=byId("filter"),list=byId("list"),map=byId("map"),cell=byId("cell");
  const context=map.getContext("2d");
  const keyFor=e=>stream?e.route:run.session?"Goal "+e.step:e.arm;
  const category=e=>name(keyFor(e));
  if(run.session){
    filter.options[0].textContent="All goals";
    filter.setAttribute("aria-label","Filter by goal");
  }
  if(stream){
    filter.options[0].textContent="All routes";
    filter.setAttribute("aria-label","Filter by delivery route");
  }
  for(const key of new Set(data.events.map(keyFor))) add(filter,"option",name(key)).value=key;
  let rows=[],index=0,address=0,phase="after",touched,called;
  const current=()=>rows[index];
  const state=()=>data.states[current()[phase]];
  const outcome=e=>stream&&e.committed?"Output":e.passed===null?(e.committed?"Saved":"Fault"):e.passed?"Pass":"Fail";
  const kind=e=>e.passed===null?(e.committed?"":"fail"):e.passed?"pass":"fail";
  function populate(){
    rows=data.events.filter(e=>!filter.value || filter.value===keyFor(e));
    list.replaceChildren();
    rows.forEach((e,i)=>{
      const button=add(list,"button");
      button.className="row";
      button.onclick=()=>select(i);
      add(button,"span","#"+e.serial);
      const label=add(button,"span");
      add(label,"strong",category(e));
      add(label,"small",e.route==="automatic"?"VM only":num(e.tokens)+" tokens");
      add(button,"span",outcome(e)).className="flag "+kind(e);
    });
    set("coverage",rows.length+" of "+data.events.length+" on this page"+(data.next?" · Next --start "+data.next:" · End of world"));
    select(0);
  }
  function selectedCell(n){
    address=Math.max(0,Math.min(4095,Math.trunc(n)));
    cell.value=String(address);
    const mem=state(),value=mem.cells[address],writer=data.authors[mem.writers[address]];
    set("value","Value "+value+(value>=32&&value<=126?"   ‘"+String.fromCharCode(value)+"’":""));
    const author=writer===null?"No writer":writer==="kit"?"Human kit":writer.includes(":")?"Earlier journal "+writer:"Action #"+writer;
    set("writer",author+(touched.has(address)?" · Touched during this action":""));
    const change=current().changed;
    set("transient",Object.hasOwn(change,address)&&!current().committed?
      "Unsaved change to "+change[address]+" during public execution.":"");
    const end=Math.min(address+128,4096);
    set("range",address+" – "+(end-1));
    set("ascii",mem.cells.slice(address,end).map(v=>v>=32&&v<=126?String.fromCharCode(v):"·").join(""));
    draw();
  }
  function draw(){
    const box=map.getBoundingClientRect();
    if(!box.width) return;
    const scale=Math.min(4,window.devicePixelRatio||1);
    map.width=Math.round(box.width*scale);
    map.height=Math.round(box.height*scale);
    const w=map.width/128,h=map.height/32, gap=Math.max(1,Math.round(w*.16));
    const cells=state().cells;
    for(let i=0;i<4096;i++){
      const x=Math.round((i%128)*w),y=Math.round((i>>7)*h);
      context.fillStyle=called.has(i)?"#d8782b":touched.has(i)?"#00836e":cells[i]?"#61898a":"#dbe5e1";
      context.fillRect(x,y,Math.max(1,Math.round((i%128+1)*w)-x-gap),Math.max(1,Math.round(((i>>7)+1)*h)-y-gap));
    }
    context.lineWidth=Math.max(1,scale*1.5);
    context.strokeStyle="#0d2524";
    context.strokeRect((address%128)*w-.5,(address>>7)*h-.5,w+1,h+1);
  }
  function memory(mode,n){
    phase=mode;
    for(const id of ["before","after"]) byId(id).setAttribute("aria-pressed",String(id===phase));
    const e=current();
    const note=e.retained?"Retained in this world.":e.committed?"Temporary control. Changes stay in this condition.":e.arm==="empty"||e.arm==="equipped"||e.arm==="inherit"?"Disposable or failed transaction. No changes saved.":"Rolled back. No changes saved.";
    set("scope",note+" "+state().cells.filter(Boolean).length+" of 4,096 cells occupied.");
    selectedCell(n);
  }
  function trace(e){
    const container=byId("trace");
    container.replaceChildren();
    if(stream) add(container,"p",e.touched.length+" retained cells touched · "+Object.keys(e.changed).length+" net changes");
    else add(container,"p",e.touched.length+" distinct cells touched · "+Object.keys(e.changed).length+" value changes during execution");
    const edits=Object.entries(e.changed);
    if(edits.length){
      const excerpt=edits.slice(0,48).map(([k,v])=>k+" → "+v).join(", ");
      add(container,"p",(e.committed?"Writes · ":"Unsaved changes · ")+excerpt+(edits.length>48?" … Select a cell to inspect more.":""));
    }
    function calls(items){
      for(const c of items) add(container,"p","Call "+c.address+" · "+c.origin+" · "+(c.ok?c.bytes+" bytes":c.error));
    }
    if(stream){
      add(container,"p","Call origins are relative to each VM transaction. Prior program credit uses the start of the request.");
      for(const [i,d] of (e.drafts||[]).entries()){
        add(container,"p","Draft "+(i+1)+" discarded · seed "+d.seed+" · "+d.input+" in · "+d.output+" out · "+d.seconds.toFixed(2)+"s inference · "+d.error);
        add(container,"p",d.program?d.program+(d.size>d.program.length?" … [excerpt]":""):"No displayable program");
      }
      for(const part of e.parts){
        const label={automatic:"Handler",model:"Model program",activate:"First invocation"}[part.kind];
        add(container,"p",label+" · "+(part.retained?"kept":"discarded")+" · "+num(part.fuel)+" fuel · "+part.writes+(part.writes===1?" cell touched":" cells touched")+(part.error?" · "+part.error:""));
        calls(part.calls);
      }
    } else calls(e.calls);
    for(const [field,label] of [["reused","Prior program"],["entry_reused","Prior private entry"],["private_reused","Prior private call"]]){
      for(const u of e[field]||[]) add(container,"p",label+" at "+u.address+" × "+u.count+" · "+u.author_count+" source writer(s) · first sorted writer ID "+u.authors.join(", "));
    }
    if(e.example) add(container,"p","Public requests "+e.example.requests+" · "+(e.example.passed?"passed":"failed"));
    if(e.failure) add(container,"p","Public request "+e.failure.index+" emitted "+vector(e.failure.output));
    e.checks.forEach((c,i)=>add(container,"p","Probe "+(i+1)+" · "+(c.passed?"passed":"failed")+" · "+num(c.fuel)+" fuel"+(c.requests?" · "+c.requests+" requests":"")));
    if(e.route==="automatic") add(container,"p","No inference. Reserved seed "+e.seed+" unused.");
    else {
      let input=e.input_tokens,output=e.output_tokens,seconds=e.seconds;
      if(e.planning){
        const p=e.planning;
        add(container,"p","Planning seed "+p.seed+" · "+p.input+" in · "+p.output+" out · "+p.seconds.toFixed(2)+"s inference");
        add(container,"p",p.cue?"Instruction selected for this job · "+p.cue:"Invalid recommendation · No instruction added");
        input-=p.input;output-=p.output;seconds-=p.seconds;
      }
      for(const d of e.drafts||[]){input-=d.input;output-=d.output;seconds-=d.seconds;}
      add(container,"p","Sample seed "+e.seed+" · "+input+" in · "+output+" out · "+Math.max(0,seconds).toFixed(2)+"s inference");
    }
  }
  function centerRow(){
    const active=list.children[index];
    if(list.scrollHeight>list.clientHeight) list.scrollTop=active.offsetTop-list.children[0].offsetTop-(list.clientHeight-active.clientHeight)/2;
    if(list.scrollWidth>list.clientWidth) list.scrollLeft=active.offsetLeft-list.children[0].offsetLeft;
  }
  function select(i){
    index=i;
    const e=current();
    Array.from(list.children).forEach((b,j)=>b.setAttribute("aria-current",String(j===i)));
    centerRow();
    byId("prev").disabled=i===0;
    byId("next").disabled=i===rows.length-1;
    set("number",(stream?"Request ":"Action ")+e.serial+" · "+category(e));
    set("status",e.passed===null?(e.committed?"Ungraded":"Fault"):e.passed?"Passed":"Failed");
    byId("status").className=kind(e);
    const position=["Generation "+e.generation, "Step "+e.step];
    if(e.worker!==null) position.push("Worker "+e.worker);
    position.push("Attempt "+e.turn);
    const progress=e.advanced?"Declared done":e.finish?"Finish ignored after fault":e.final?"Action limit reached":"Continue";
    set("position",run.session?"Goal "+e.step+" · Action "+e.turn+" · "+progress:toolRun?"":position.join(" · "));
    if(stream){
      const interruption=e.prior!==null && e.route!=="automatic";
      set("position","Block "+e.block+" · Request "+e.position+(interruption?(e.committed?" · Recovery after handler ":" · Recovery attempt failed after handler ")+e.prior+" stopped":""));
      set("submission",e.route==="automatic"?"Machine call":"Model program");
    }
    set("objective",e.task.objective);
    byId("inputs").textContent=e.task.public?e.task.public.map(t=>vector(t.input)+" → "+vector(t.expected)).join("\n"):
      "Input "+vector(e.task.input)+(e.task.expected?" → "+vector(e.task.expected):"");
    set("tokens",e.route==="automatic"?"No model call":num(e.tokens)+" tokens");
    set("code",stream?(e.program||"No displayable program"):(e.program===null?e.raw:e.program));
    byId("code").scrollTop=0;
    const outcomePanel=byId("outcome");
    outcomePanel.replaceChildren();
    if(stream){
      if(e.repair_calls) add(outcomePanel,"div",e.repair_calls+" repair decision"+(e.repair_calls===1?"":"s")+" · "+num(e.repair_tokens)+" repair tokens");
      if(e.strategy && e.strategy!=="manual") add(outcomePanel,"div",e.strategy==="invalid"?"No valid recommendation for this block":"Strategy "+e.strategy+(e.planning?" · Planning and coding":" · Chosen for this block"));
      if(e.route==="install") add(outcomePanel,"div","Installed and called code at "+e.handler);
      if(e.route==="automatic") add(outcomePanel,"div","Ran stored code at "+e.handler);
      if(e.prior!==null && e.route!=="automatic") add(outcomePanel,"strong","Handler rolled back · "+e.parts[0].error);
    }
    if(e.error) add(outcomePanel,"strong",e.error);
    if(e.limit!==undefined) add(outcomePanel,"div",(e.source_bytes===null?"Unknown":num(e.source_bytes))+" / "+num(e.limit)+" source bytes · "+num(e.wire_bytes)+" reply bytes");
    if(e.task.public){
      const label=e.entry==null?"Unpublished":"Entry "+e.entry;
      add(outcomePanel,"div",label+" · Construction output "+vector(e.output));
      if(e.failure) add(outcomePanel,"div","Caller request "+e.failure.index+" emitted "+vector(e.failure.output));
      else if(e.example) add(outcomePanel,"div","Public requests passed "+e.example.requests+"/"+e.task.public.length);
    } else add(outcomePanel,"div","Output "+vector(e.output));
    outcomePanel.scrollTop=0;
    metrics("metrics",[["Fuel",num(e.fuel)],["Touched",e.touched.length],["VM calls",e.calls.length],stream?["Stages",e.parts.length]:["Probes",e.probes]]);
    trace(e);
    touched=new Set(e.touched);
    called=new Set();
    for(const call of e.calls){
      for(let j=0;j<call.bytes;j++) called.add(call.address+j);
    }
    memory("after",e.handler??e.entry??e.calls.find(c=>c.ok)?.address??e.touched[0]??data.states[e.after].cells.findIndex(Boolean));
  }
  byId("before").onclick=()=>memory("before",address);
  byId("after").onclick=()=>memory("after",address);
  byId("prev").onclick=()=>select(index-1);
  byId("next").onclick=()=>select(index+1);
  filter.onchange=populate;
  cell.onchange=()=>selectedCell(Number.isFinite(cell.valueAsNumber)?cell.valueAsNumber:address);
  map.onclick=ev=>{
    const box=map.getBoundingClientRect();
    selectedCell(Math.min(31,Math.floor((ev.clientY-box.top)*32/box.height))*128+Math.min(127,Math.floor((ev.clientX-box.left)*128/box.width)));
  };
  map.onkeydown=ev=>{
    const deltas={ArrowLeft:-1,ArrowRight:1,ArrowUp:-128,ArrowDown:128};
    if(Object.hasOwn(deltas,ev.key)){ ev.preventDefault(); selectedCell(address+deltas[ev.key]); }
  };
  populate();
  new ResizeObserver(draw).observe(map);
  new ResizeObserver(centerRow).observe(list);
})();
