"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const safe = value => String(value).replace(/[\u0000-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]/g,
    c => "\\u" + c.charCodeAt(0).toString(16).padStart(4,"0"));
  function put(node,value){node.textContent = safe(value);}
  function add(parent,tag,text="",cls=""){
    const item = document.createElement(tag);
    item.className = cls;
    put(item,text);
    parent.append(item);
    return item;
  }
  const {score,plan}=JSON.parse(atob($("payload").content.textContent));
  const runs=score.runs.slice().sort((a,b)=>a.mode.localeCompare(b.mode));
  const first=runs[0];
  const labels={choice:"Agent choice",manual:"Manual"};
  const routes={install:"Installation",direct:"Direct",automatic:"Automatic",failed:"Failed"};
  const status=r=>r.correct?"Correct":r.delivered?"Wrong":"Failed";
  const state=r=>r.correct?"match":r.delivered?"miss":"fault";
  const count=n=>n.toLocaleString("en-US");
  const vector=a=>"["+a.join(", ")+"]";
  const rowKey=r=>r.block+"."+r.position;
  function field(root,label,value){
    const dl=add(root,"dl");
    add(dl,"dt",label);
    add(dl,"dd",value);
  }
  const names={claude:"Claude Code",codex:"Codex",pi:"Pi",opencode:"OpenCode"};
  const client=first.identity.profile.name;
  put($("title"),plan.name[0].toUpperCase()+plan.name.slice(1).replaceAll("_"," "));
  put($("source"),first.requests.length+" requests · "+plan.blocks.length+(plan.blocks.length===1?" block":" blocks")+" · Offline score"+(first.bare?" · Bare reference":""));
  put($("identity"),[Object.hasOwn(names,client)?names[client]:client,first.model,"Seed "+first.seed].join("  ·  "));
  for(const run of runs){
    const box=add($("totals"),"div","","run");
    const t=run.totals;
    add(box,"h3",labels[run.mode],run.mode);
    field(box,"Correct",t.correct+" / "+t.requests);
    field(box,"Decisions",count(t.calls));
    field(box,"VM only, correct",t.automatic?t.automatic_correct+" / "+t.automatic:"—");
    field(box,"Tokens",count(t.tokens));
    field(box,"VM fuel",count(t.fuel));
    field($("evidence"),labels[run.mode]+" journal",run.digest);
    if(run.repairs){
      field($("evidence"),labels[run.mode]+" repairs",t.repair_calls+" repair decisions · "+count(t.repair_tokens)+" repair tokens · "+t.repaired+" delivered · "+t.repaired_correct+" correct after retry · "+t.retried+" retried · Limit "+run.repairs+" extra per request");
    }
    if(run.order){
      field($("evidence"),labels[run.mode]+" strategy",(run.mode==="manual"?"Planner disabled · Matched to ":"Planner option order ")+run.order+" · "+t.planning_calls+" planning decisions · "+count(t.planning_tokens)+" planning tokens · "+t.code_calls+" code decisions");
    }
    field($("evidence"),labels[run.mode]+" costs",t.transactions+" transactions · "+t.prior_calls+" prior calls · "+t.elapsed.toFixed(2)+"s guest time");
  }
  if(score.comparison){
    const p=score.comparison.paired;
    const d=score.comparison.manual_minus_choice;
    add($("pairs"),"span","Both correct "+p.both+" · Choice only "+p.choice_only+" · Manual only "+p.manual_only+" · Neither "+p.neither);
    add($("pairs"),"span","Manual minus choice  ·  "+count(d.calls)+" decisions  ·  "+count(d.tokens)+" tokens  ·  "+count(d.transactions)+" transactions  ·  "+count(d.fuel)+" fuel");
  } else {
    put($("pairs"),first.totals.wrong+" wrong · "+first.totals.failed+" failed · "+first.totals.recoveries+" recoveries after "+first.totals.interruptions+" interruptions");
  }
  for(const [key,value] of [["Image",first.identity.image],["Model digest",first.model_digest],["Driver",first.driver],
      ["Prompt version",first.prompt_version],["Plan",score.plan_digest],["Answers",score.sheet_digest]]) field($("evidence"),key,value);
  $("about").onclick=()=>$("proof").showModal();
  $("close").onclick=()=>$("proof").close();
  plan.blocks.forEach((_,i)=> {add($("block"),"option","Block "+(i+1)).value=String(i+1);});
  const line=$("timeline");
  let selected=0,visible=[];
  function card(run,index){
    const r=run.requests[index];
    const panel=add($("results"),"article","","answer");
    const head=add(panel,"div","","apart");
    add(head,"h3",labels[run.mode],run.mode);
    add(head,"span",status(r),"badge "+state(r));
    add(panel,"div",routes[r.route]+(r.handler===null?"":" · Cell "+r.handler)+(r.calls>1?" · "+r.calls+" model decisions":r.inference?" · Model decision":" · No model call"),"small");
    const out=add(panel,"pre",r.delivered?vector(r.actual):"No delivery","out");
    out.tabIndex=0;
    if(r.strategy && r.strategy!=="manual"){
      add(panel,"p",r.strategy==="invalid"?"No valid recommendation for this block":"Strategy "+r.strategy+(r.planning?" · Planning seed "+r.planning.seed+" · "+count(r.planning.tokens)+" planning tokens":" · Chosen for this block"),"small");
      if(r.planning) add(panel,"p",r.planning.cue?"Selected instruction · "+r.planning.cue:"Invalid recommendation · No instruction added","small");
    }
    if(r.repair_calls){
      const box=add(panel,"details","","drafts");
      add(box,"summary",r.repair_calls+" repair decision"+(r.repair_calls===1?"":"s")+" · "+count(r.repair_tokens)+" repair tokens");
      for(const [i,d] of r.drafts.entries()){
        add(box,"p","Discarded draft "+(i+1)+" · seed "+d.seed+" · "+count(d.tokens)+" tokens · "+d.error,"small");
        const pre=add(box,"pre",d.program?d.program+(d.size>d.program.length?" … [excerpt]":""):"No displayable program","code");
        pre.tabIndex=0;
      }
      add(box,"p","Final program seed "+r.seed,"small");
    }
    if(r.interrupted) add(panel,"p",(r.recovered?"Recovered":"Recovery failed")+" after handler "+r.prior+" stopped · "+r.trace.interruption_error,"error");
    for(const error of r.trace.errors) add(panel,"p","Final attempt · "+error,"error");
    let caption=r.inference?"Submitted program":"Stored program · first byte from request "+r.trace.writer;
    if(r.trace.length>r.trace.program.length) caption+=" · first "+r.trace.program.length+" of "+r.trace.length+" bytes";
    else if(r.trace.length) caption+=" · "+r.trace.length+(r.trace.length===1?" byte":" bytes");
    add(panel,"div",caption,"kicker");
    const code=add(panel,"pre",r.trace.program||"No displayable program","code");
    code.tabIndex=0;
    add(panel,"p",count(r.tokens)+" tokens · "+count(r.fuel)+" fuel · "+r.transactions+(r.transactions===1?" VM transaction":" VM transactions"),"small");
  }
  function select(position,focus=false){
    if(position<0 || position>=visible.length) return;
    selected=position;
    const index=visible[position];
    const request=first.requests[index];
    const block=plan.blocks[request.block-1];
    const active=line.children[position];
    Array.from(line.children).forEach((button,j)=>{
      button.setAttribute("aria-pressed",String(j===position));
      button.tabIndex=j===position?0:-1;
    });
    if(focus) active.focus({preventScroll:true});
    const x=active.getBoundingClientRect().left-line.getBoundingClientRect().left;
    if(x<3 || x+active.offsetWidth+3>line.clientWidth) line.scrollLeft+=x-(line.clientWidth-active.offsetWidth)/2;
    $("prev").disabled=position===0;
    $("next").disabled=position===visible.length-1;
    put($("current"),"Block "+request.block+" · Request "+request.position);
    put($("goal"),block.goal);
    put($("input"),vector(block.inputs[request.position-1]));
    put($("target"),vector(request.expected));
    $("input").scrollTop=$("target").scrollTop=0;
    $("results").replaceChildren();
    runs.forEach(run=>card(run,index));
  }
  function populate(){
    const old=visible[selected];
    const block=Number($("block").value);
    const filter=$("filter").value;
    const matches={any:()=>true,miss:r=>!r.correct,auto:r=>!r.inference,repair:r=>r.interrupted,drafts:r=>r.repair_calls>0};
    line.replaceChildren();
    $("keys").replaceChildren();
    visible=[];
    first.requests.forEach((req,i)=>{
      if(block && block!==req.block) return;
      if(!runs.some(run=>matches[filter](run.requests[i]))) return;
      const position=visible.length;
      visible.push(i);
      const button=add(line,"button","","request");
      add(button,"small",rowKey(req));
      const text=["Block "+req.block+", request "+req.position];
      for(const run of runs){
        const r=run.requests[i];
        add(button,"span",r.route==="failed"?"×":routes[r.route][0],state(r));
        text.push(labels[run.mode]+", "+routes[r.route]+", "+status(r));
      }
      button.setAttribute("aria-label",text.join(". "));
      button.title=text.join(". ");
      button.onclick=()=>select(position);
    });
    if(visible.length) runs.forEach(run=>add($("keys"),"div",labels[run.mode],run.mode));
    $("empty").hidden=visible.length>0;
    $("detail").hidden=!visible.length;
    const caption=[visible.length+" shown"];
    if(block) runs.forEach(run=>{
      const t=run.blocks[block-1];
      caption.push(labels[run.mode]+" in block "+block+" · "+t.correct+"/"+t.requests+" correct");
    });
    put($("range"),caption.join("   /   "));
    select(Math.max(visible.indexOf(old),0));
  }
  line.onkeydown=event=>{
    const keys={ArrowLeft:selected-1,ArrowRight:selected+1,Home:0,End:visible.length-1};
    if(Object.hasOwn(keys,event.key)){
      event.preventDefault();
      select(keys[event.key],true);
    }
  };
  $("block").onchange=$("filter").onchange=populate;
  $("prev").onclick=()=>select(selected-1);
  $("next").onclick=()=>select(selected+1);
  populate();
  new ResizeObserver(()=>{if(visible.length)select(selected);}).observe(line);
})();
