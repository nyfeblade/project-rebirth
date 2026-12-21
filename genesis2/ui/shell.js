(()=>{
 const $=id=>document.getElementById('rb-'+id), modal=$('search'),q=$('query'),out=$('results');
 let choices=[],at=0;
 function select(i){
  if(!choices.length)return;
  at=(i+choices.length)%choices.length;
  choices.forEach((a,n)=>a.classList.toggle('rb-current',n===at));
  choices[at].scrollIntoView({block:'nearest'})
 }
 function match(){
  choices=Array.from($('rail').querySelectorAll('.rb-link')).filter(a=>a.textContent.toLowerCase().includes(q.value.toLowerCase().trim())).map(a=>a.cloneNode(true));
  out.replaceChildren(...choices);select(0);
  if(!choices.length){const m=document.createElement('span');m.textContent='No matching pages';out.append(m)}
 }
 function open(){q.value='';modal.showModal();q.focus();match()}
 $('find').onclick=open;$('mobile').onclick=open;q.oninput=match;
 modal.querySelector('form').onsubmit=e=>{e.preventDefault();choices[at]?.click()};
 $('close').onclick=()=>modal.close();
 modal.onclick=e=>{if(e.target===modal)modal.close()};
 document.addEventListener('keydown',e=>{
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();if(modal.open)modal.close();else open()}
  else if(modal.open&&['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();select(at+(e.key==='ArrowUp'?-1:1))}
 });
})()
