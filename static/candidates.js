'use strict';
/* Candidate directory UI. Uses the platform's existing api(), user and toast helpers. */
async function loadCandidateDirectory(){
 const root=document.querySelector('#candidateDirectory');
 if(!root)return;
 if(!user||user.role!=='employer'){root.innerHTML='<div class="warn">Bu katalog faqat ish beruvchilar uchun. Ish beruvchi sifatida tizimga kiring.</div>';return}
 root.innerHTML='<div class="panel">Nomzodlar yuklanmoqda…</div>';
 try{
  const [result,cab]=await Promise.all([api('/api/candidates'),api('/api/cabinet')]);
  const vacancies=(cab.vacancies||[]).filter(v=>v.status==='approved'&&!v.demo);
  const draw=items=>items.map(x=>'<article class="item"><h2>'+esc(x.name)+'</h2><p>'+esc(x.field)+' · '+esc(x.fmt)+'</p><p>'+esc(x.skills||'')+'</p>'+(x.category?'<p>Nomzod ixtiyoriy ulashgan moslashtirish ehtiyoji: '+esc(x.category)+' · '+esc((x.access||[]).join(', '))+'</p>':'')+'<details><summary>CVni ko‘rish</summary><pre>'+esc(x.cv)+'</pre></details><form class="candidate-invite" data-seeker="'+x.id+'"><label>Vakansiya<select name="vacancy_id" required>'+vacancies.map(v=>'<option value="'+v.id+'">'+esc(v.title)+'</option>').join('')+'</select></label><label>Taklif xati<textarea name="message" maxlength="1000" placeholder="Suhbat vaqti va qulay formatini taklif qiling"></textarea></label><button class="pri" '+(vacancies.length?'':'disabled')+'>Suhbatga taklif qilish</button></form></article>').join('')||'<p>Hozircha rozilik bergan nomzodlar yo‘q.</p>';
  root.innerHTML='<div class="panel"><p>Faqat CVsini ulashishga rozilik bergan nomzodlar ko‘rinadi. Telefon va email yashiriladi; email taklif qabul qilingach ochiladi.</p><form id="candidateSearch" class="search"><label style="flex:1">Qidiruv<input name="q" maxlength="100" placeholder="Ism, yo‘nalish yoki ko‘nikma"></label><button class="pri">Qidirish</button></form></div><div id="candidateResults">'+draw(result.items)+'</div>';
  const results=root.querySelector('#candidateResults');
  root.querySelector('#candidateSearch').onsubmit=async e=>{e.preventDefault();const q=new FormData(e.target).get('q');try{const d=await api('/api/candidates?q='+encodeURIComponent(q));results.innerHTML=draw(d.items)}catch(err){toast(err.message)}};
  results.addEventListener('submit',async e=>{const form=e.target.closest('.candidate-invite');if(!form)return;e.preventDefault();const btn=form.querySelector('button');btn.disabled=true;try{const fd=new FormData(form);await api('/api/candidate-invitations','POST',{seeker_id:Number(form.dataset.seeker),vacancy_id:Number(fd.get('vacancy_id')),message:fd.get('message')});btn.textContent='Taklif yuborildi';toast('Suhbat taklifi yuborildi')}catch(err){btn.disabled=false;toast(err.message)}});
 }catch(err){root.innerHTML='<div class="warn">'+esc(err.message)+'</div>'}
}
window.addEventListener('hashchange',()=>{if(location.hash==='#candidates')setTimeout(loadCandidateDirectory,250)});
if(location.hash==='#candidates')setTimeout(loadCandidateDirectory,500);

/* Add role-specific controls after the existing cabinet renderer updates #cab. */
async function enhanceCandidateCabinet(){
 const cab=document.querySelector('#cab');
 if(!cab||!user||!cab.querySelector('h1'))return;
 if(user.role==='seeker'&&!cab.querySelector('#candidateConsentPanel')){
  const panel=document.createElement('section');panel.className='panel';panel.id='candidateConsentPanel';
  panel.innerHTML='<h2>CV maxfiyligi va ish beruvchilarga ko‘rinishi</h2><p>Rozilik bermaguningizcha CVingiz ish beruvchilar katalogida ko‘rinmaydi. Katalogda telefon va email yashiriladi. Ish beruvchi emailni faqat suhbat taklifini qabul qilganingizdan keyin ko‘radi.</p><form id="candidateConsent"><label class="check"><input type="checkbox" name="cv_visible"> CVimni tasdiqlangan ish beruvchilar katalogida ko‘rsatishga roziman</label><label class="check"><input type="checkbox" name="share_needs"> Moslashtirish ehtiyojlarimni ham ko‘rsatishga roziman (ixtiyoriy)</label><button class="pri">Rozilik sozlamalarini saqlash</button></form><h2>Kelgan suhbat takliflari</h2><div id="candidateInvitations">Yuklanmoqda…</div>';
  const firstForm=cab.querySelector('#cvForm');if(firstForm)cab.insertBefore(panel,firstForm);else cab.append(panel);
  panel.querySelector('[name=cv_visible]').checked=!!user.cv_visible;panel.querySelector('[name=share_needs]').checked=!!user.share_needs;
  panel.querySelector('#candidateConsent').onsubmit=async e=>{e.preventDefault();const fd=new FormData(e.target);const b=e.target.querySelector('button');b.disabled=true;try{await api('/api/candidate-visibility','PUT',{cv_visible:fd.has('cv_visible'),share_needs:fd.has('share_needs')});const st=await api('/api/status');user=st.user;panel.querySelector('[name=cv_visible]').checked=!!user.cv_visible;panel.querySelector('[name=share_needs]').checked=!!user.share_needs;toast('Rozilik sozlamalari saqlandi')}catch(err){toast(err.message)}finally{b.disabled=false}};
  try{const d=await api('/api/cabinet');const box=panel.querySelector('#candidateInvitations');box.innerHTML=(d.invitations||[]).map(i=>'<article class="item"><h3>'+esc(i.employer_org||i.employer_name)+' — '+esc(i.vacancy_title)+'</h3><p>'+esc(i.message||'Suhbat taklifi')+'</p><span class="tag">'+esc(i.status==='pending'?'Javob kutilmoqda':i.status==='accepted'?'Qabul qilindi':'Rad etildi')+'</span>'+(i.status==='pending'?'<div class="row"><button class="pri" data-answer="accepted" data-id="'+i.id+'">Qabul qilish</button><button data-answer="declined" data-id="'+i.id+'">Rad etish</button></div>':'')+'</article>').join('')||'<p>Hozircha taklif yo‘q.</p>';
   box.addEventListener('click',async e=>{const b=e.target.closest('[data-answer]');if(!b)return;b.disabled=true;try{await api('/api/candidate-invitations/'+b.dataset.id,'PUT',{status:b.dataset.answer});await cabinet();toast('Taklifga javob saqlandi')}catch(err){b.disabled=false;toast(err.message)}});
  }catch(err){box.textContent=err.message}
 }
 if(user.role==='employer'&&!cab.querySelector('#employerCandidatePanel')){
  const panel=document.createElement('section');panel.className='panel';panel.id='employerCandidatePanel';
  panel.innerHTML='<h2>Smart Employer — nomzodlar katalogi</h2><p>'+(user.verified?'Tashkilotingiz tasdiqlangan.':'Tashkilot akkauntingiz moderator tasdig‘ini kutmoqda. Tasdiqdan keyin CV katalogi va suhbat takliflari ochiladi.')+'</p><a class="btn pri" href="#candidates">Nomzodlarni ko‘rish</a><h3>Yuborilgan suhbat takliflari</h3><div id="employerInviteList">Yuklanmoqda…</div>';
  cab.insertBefore(panel,cab.firstChild.nextSibling||null);
  try{const d=await api('/api/cabinet');const box=panel.querySelector('#employerInviteList');box.innerHTML=(d.invitations||[]).map(i=>'<article class="item"><h3>'+esc(i.seeker_name)+' — '+esc(i.vacancy_title)+'</h3><p>'+esc(i.message||'Taklif yuborilgan')+'</p><span class="tag">'+esc(i.status==='pending'?'Javob kutilmoqda':i.status==='accepted'?'Qabul qilindi':'Rad etildi')+'</span>'+(i.status==='accepted'?'<p>Nomzod emaili: '+esc(i.email)+'</p>':'')+'</article>').join('')||'<p>Hozircha taklif yuborilmagan.</p>'}catch(err){panel.querySelector('#employerInviteList').textContent=err.message}
 }
 if(user.role==='admin'&&!cab.querySelector('#employerApprovalPanel')){
  const panel=document.createElement('section');panel.className='panel';panel.id='employerApprovalPanel';panel.innerHTML='<h2>Ish beruvchilarni tasdiqlash</h2><div>Yuklanmoqda…</div>';cab.insertBefore(panel,cab.firstChild.nextSibling||null);
  try{const d=await api('/api/cabinet');const box=panel.querySelector('div');box.innerHTML=(d.employers_pending||[]).map(x=>'<article class="item"><h3>'+esc(x.org||x.name)+'</h3><p>'+esc(x.name)+' · '+esc(x.email)+'</p><button class="pri" data-approve-employer="'+x.id+'">Tashkilotni tasdiqlash</button></article>').join('')||'<p>Tasdiqlash uchun yangi tashkilot yo‘q.</p>';
   box.addEventListener('click',async e=>{const b=e.target.closest('[data-approve-employer]');if(!b)return;b.disabled=true;try{await api('/api/employers/'+b.dataset.approveEmployer+'/verify','POST',{verified:true});await enhanceCandidateCabinet();toast('Tashkilot tasdiqlandi')}catch(err){b.disabled=false;toast(err.message)}});
  }catch(err){panel.querySelector('div').textContent=err.message}
 }
}
const cabinetObserver=new MutationObserver(()=>{if(location.hash==='#cabinet')enhanceCandidateCabinet()});
const cabinetNode=document.querySelector('#cab');if(cabinetNode)cabinetObserver.observe(cabinetNode,{childList:true,subtree:true});
