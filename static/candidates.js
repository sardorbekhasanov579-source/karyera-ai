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
