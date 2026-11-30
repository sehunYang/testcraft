'use strict';
// 배치 순서 제안(2026-11-27, 2026-11-30 균등 정렬 기준): 출력할 때 한글로 잰 문항 높이로 문항 사이 빈칸이 가장 작은 순서를 제안하고, 교사가 승인하면 바꾼 뒤 자리에 맞게 다시 배점한다.
(() => {
 if(typeof exportsView!=='function')return;
 const base=exportsView;
 let proposal=null,busy=false;
 // 균등 정렬로 만든 최신 출력본만: 출력할 때 한글로 잰 문항 높이로 제안한다(2026-11-30).
 const fresh=e=>{const b=e?.exports?.at(-1);return b&&b.content_digest===e.content_digest&&b.layout?.status==='balanced'&&b.files?.includes('시험지_교사용.hwpx')&&(!b.conversion?.status||b.conversion.status==='ready')?b:null};
 function panel(e){
  const b=fresh(e);if(!b)return '';
  return `<section class="layout-order" aria-labelledby="layoutOrderTitle"><h3 id="layoutOrderTitle">배치 순서 제안</h3><p>단마다 고르게 놓았을 때 문항 사이 빈칸이 가장 작아지는 순서를 찾습니다. 쪽·단 수는 늘리지 않고, 문항은 앞뒤 3칸·같은 난이도 안에서만 움직입니다. 바꾸기 전에 결과를 먼저 보여 드립니다.</p><div class="buttons-wrap"><button class="small-btn" data-layout-propose data-layout-export="${esc(b.id)}">배치 순서 제안</button></div></section>`;
 }
 exportsView=function(){
  const html=base(),e=state.exam,extra=panel(e);
  return extra?html.replace('<p class="print-note">',extra+'<p class="print-note">'):html;
 };
 const numberOf=id=>state.exam.cards.find(c=>c.id===id)?.no??'?';
 const gapText=c=>c.gap_lines?(c.single?`남는 ${c.gap_lines}줄`:`사이 ${c.gap_lines}줄`):'';
 const columnsHtml=(d,mark)=>d.columns.map(c=>`<li><b>${c.page}쪽 ${c.side}</b><span>${c.cards.map(id=>{const n=numberOf(id);return mark&&proposal.moved.has(id)?`<mark>${n}</mark>`:n}).join(', ')}</span><em>${gapText(c)}</em></li>`).join('');
 function dialog(){
  let d=document.querySelector('#layoutOrderDialog');if(d)return d;
  d=document.createElement('dialog');d.id='layoutOrderDialog';d.className='layout-order-dialog';d.setAttribute('aria-labelledby','layoutOrderDialogTitle');
  document.body.append(d);return d;
 }
 function show(){
  const p=proposal,d=dialog(),runs=p.answer_runs||[];
  const after=p.after.order.map(id=>numberOf(id));
  const summary=p.changed?`단 ${p.before.column_count}개 → ${p.after.column_count}개 · 가장 큰 문항 사이 빈칸 ${p.before.max_gap}줄 → ${p.after.max_gap}줄`:'지금 순서보다 빈칸을 줄이는 배열을 찾지 못했습니다.';
  d.innerHTML=`<h2 id="layoutOrderDialogTitle">배치 순서 제안</h2><p class="layout-order-summary">${esc(summary)}</p>${p.changed?`<div class="layout-order-compare"><section><h3>지금</h3><ol>${columnsHtml(p.before,false)}</ol></section><section><h3>바꾼 뒤 <small>(지금 번호, 움직인 문항 표시)</small></h3><ol>${columnsHtml(p.after,true)}</ol></section></div><p class="hint">새 순서(지금 번호): ${after.join(', ')}</p>${runs.length?`<p class="notice warn">바꾼 순서에서 같은 정답이 이어집니다: ${runs.map(r=>`${r.from}~${r.to}번 정답 ${esc(r.answer)}`).join(', ')}</p>`:''}<p class="notice">배점은 문항이 아니라 자리를 따라 자동 배점으로 다시 나눕니다. 바꾼 뒤 배점과 문항카드를 다시 승인하고 시험지를 다시 만들어 주세요.</p>`:''}<div class="buttons-wrap">${p.changed?'<button class="primary" data-layout-apply>이 순서로 바꾸기</button>':''}<button data-layout-close>닫기</button></div>`;
  if(!d.open)d.showModal();
 }
 async function ask(button){
  if(busy)return;busy=true;const label=button.textContent;button.disabled=true;button.textContent='배치를 찾는 중…';
  try{
   await save();
   proposal=await api('/api/layout-order',{exam_id:state.exam.id,export_id:button.dataset.layoutExport});
   const before=proposal.before.order;proposal.moved=new Set(proposal.after.order.filter((id,i)=>before[i]!==id));
   show();
  }finally{busy=false;button.disabled=false;button.textContent=label}
 }
 async function apply(){
  const order=proposal?.after?.order||[],cards=state.exam.cards,byId=new Map(cards.map(c=>[c.id,c]));
  if(order.length!==cards.length||order.some(id=>!byId.has(id)))throw Error('문항 구성이 바뀌어 이 제안을 적용할 수 없습니다. 다시 제안받아 주세요.');
  const active=current()?.id;
  state.exam.cards=order.map((id,i)=>({...byId.get(id),no:i+1}));state.exam.card_approval=null;
  if(typeof markDirty==='function')markDirty(false);else state.dirty=true;
  await save();
  // 배점은 자리를 따라 앱 자동 배점으로 다시 나눈다(2026-11-30 교사 지정). 바뀐 문항은 다시 검토해야 한다.
  await api('/api/allocate',{exam_id:state.exam.id});state.exam=await api('/api/exams/'+state.exam.id);state.dirty=false;
  if(typeof uxBaseExam!=='undefined'&&typeof uxClone==='function')uxBaseExam.value=uxClone(state.exam);
  if(typeof uxRemoveDraft==='function')uxRemoveDraft(state.exam.id);
  state.card=Math.max(0,state.exam.cards.findIndex(c=>c.id===active));
  proposal=null;dialog().close();render();
  toast('문항 순서를 바꾸고 자리에 맞게 다시 배점했습니다. 배점과 문항카드를 다시 승인한 뒤 시험지를 다시 만들어 주세요.');
 }
 window.addEventListener('click',event=>{
  const button=event.target.closest('[data-layout-propose],[data-layout-apply],[data-layout-close]');if(!button)return;
  event.preventDefault();event.stopImmediatePropagation();
  action(async()=>{
   if(button.hasAttribute('data-layout-close')){dialog().close();return}
   if(button.hasAttribute('data-layout-apply')){await apply();return}
   await ask(button);
  });
 },true);
})();
