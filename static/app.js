'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LABELS={
 cats:{v:'Ko‘zi ojiz / zaif ko‘ruvchi',h:'Kar / zaif eshituvchi',m:'Tayanch-harakat tizimi cheklangan'},
 fields:{it:'Kompyuter va IT',law:'Huquq',phil:'Filologiya / Matn terish',craft:'Hunarmandchilik',econ:'Iqtisodiyot / Buxgalteriya',other:'Boshqa'},
 fmts:{r:'Masofaviy',o:'Ofisda',f:'Moslashuvchan grafik'},
 access:{ramp:'Zinasiz kirish yoki pandus',lift:'Lift',wc:'Moslashtirilgan hojatxona',reader:'Ekran o‘quvchiga mos dasturlar',sign:'Surdo-tarjimon',text:'Yozma muloqot',transport:'Transport yordami'}};
const accessBoxes=(legend,sel=[])=>`<fieldset class="boxes"><legend>${legend}</legend>${Object.entries(LABELS.access).map(([k,v])=>`<label class="check"><input type="checkbox" name="access" value="${k}"${sel.includes(k)?' checked':''}>${v}</label>`).join('')}</fieldset>`;
const accessTags=v=>(v.access||'').split(',').filter(k=>LABELS.access[k]).map(k=>`<span class="tag ok">${LABELS.access[k]}</span>`).join('');
$('#filterAccess').innerHTML=accessBoxes('Ish joyi qulayliklari');
const STATUS={new:'Yuborildi',review:'Ko‘rib chiqilmoqda',interview:'Suhbatga taklif',accepted:'Qabul qilindi',rejected:'Rad etildi'};
const VSTATUS={pending:'Moderatsiyada',approved:'E’lon qilingan',rejected:'Rad etilgan'};
const options=(o,sel)=>Object.entries(o).map(([k,v])=>`<option value="${k}"${k===sel?' selected':''}>${esc(v)}</option>`).join('');
$$('select[data-opts]').forEach(s=>s.innerHTML=(s.dataset.all?`<option value="">${s.dataset.all}</option>`:'')+options(LABELS[s.dataset.opts]));

let user=null, services={gemini:false,tts:false}, mode='std';

async function api(path,method='GET',body){
  let r;
  try{r=await fetch(path,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined})}
  catch(e){throw new Error('Server bilan aloqa yo‘q')}
  const j=await r.json().catch(()=>({}));
  if(!r.ok){if(r.status===401&&user){user=null;header()}throw new Error(j.error||'Xatolik '+r.status)}
  return j;
}
function toast(msg){
  const d=document.createElement('div');d.className='toast';d.textContent=msg;$('#toasts').append(d);
  while($('#toasts').children.length>3)$('#toasts').firstChild.remove();
  if(mode==='deaf'&&navigator.vibrate)navigator.vibrate(150);
  setTimeout(()=>d.remove(),mode==='deaf'?9000:4500);
}
const say=msg=>{toast(msg);if(mode==='blind')speak(msg)};
async function guard(btn,job){
  if(btn)btn.disabled=true;
  try{await job()}catch(e){say(e.message)}finally{if(btn)btn.disabled=false}
}

/* ---------- Ovoz: Navoiy TTS, ishlamasa brauzer ovozi ---------- */
let run=0, player=null, endPlay=null, warned=false;
function stopVoice(){run++;if(player){player.pause();player=null}if(endPlay){endPlay();endPlay=null}window.speechSynthesis?.cancel()}
function chunks(t){
  t=String(t).replace(/[•\[\]]/g,' ').replace(/[ \t]+/g,' ');
  const out=[];let cur='';
  for(const piece of t.match(/[^.!?\n]+[.!?]?|\n/g)||[]){
    for(const part of piece.match(/.{1,250}(\s|$)|.{1,250}/g)||[]){
      if((cur+part).length>250){out.push(cur);cur=''}cur+=part+' ';
    }
    if(cur.length>60){out.push(cur);cur=''}
  }
  out.push(cur);return out.map(s=>s.trim()).filter(Boolean);
}
async function fetchAudio(text){
  const r=await fetch('/api/tts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
  if(!r.ok)throw new Error('tts');return r.blob();
}
async function speak(text){
  stopVoice();const id=run, parts=chunks(text);let i=0;
  try{
    let next=parts.length?fetchAudio(parts[0]):null;
    for(;i<parts.length;i++){
      const blob=await next;if(id!==run)return;
      next=i+1<parts.length?fetchAudio(parts[i+1]):null;next?.catch(()=>{});
      const url=URL.createObjectURL(blob);player=new Audio(url);
      try{await new Promise((ok,no)=>{endPlay=ok;player.onended=ok;player.onerror=no;player.play().catch(no)})}finally{URL.revokeObjectURL(url)}
      if(id!==run)return;
    }
  }catch(e){
    if(id!==run)return;
    if(!warned){warned=true;toast('Navoiy ovozi ishlamayapti, brauzer ovozi ishlatiladi')}
    if(!window.speechSynthesis)return;
    const v=speechSynthesis.getVoices();const voice=v.find(x=>/^uz/i.test(x.lang))||v.find(x=>/^tr/i.test(x.lang));
    await new Promise(done=>{const rest=parts.slice(i);endPlay=done;const guardTimer=setTimeout(done,2000+rest.join('').length*120);
      rest.forEach((p,n)=>{const u=new SpeechSynthesisUtterance(p);if(voice){u.voice=voice;u.lang=voice.lang}else u.lang='uz-UZ';
        if(n===rest.length-1)u.onend=u.onerror=()=>{clearTimeout(guardTimer);done()};speechSynthesis.speak(u)});if(!rest.length)done()});
  }
}
$('#stop').onclick=stopVoice;
addEventListener('keydown',e=>{if(e.key==='Escape')stopVoice()});
$('#readPage').onclick=()=>speak($('section[data-page]:not([hidden])').innerText);

document.addEventListener('click',e=>{
  const el=e.target.closest('button,.nav a,.svc,summary');
  if(mode==='blind'&&el&&!el.hasAttribute('data-silent')&&!el.dataset.mic&&!el.dataset.modeBtn)speak(el.getAttribute('aria-label')||el.textContent);
},true);
document.addEventListener('change',e=>{if(mode!=='blind')return;
  if(e.target.tagName==='SELECT')speak(e.target.selectedOptions[0].text+' tanlandi');
  else if(e.target.type==='checkbox')speak(e.target.parentElement.textContent+(e.target.checked?' belgilandi':' bekor qilindi'))});
$$('[data-mode-btn]').forEach(b=>b.onclick=()=>{
  mode=b.dataset.modeBtn;document.documentElement.dataset.mode=mode;stopVoice();
  $$('[data-mode-btn]').forEach(x=>x.setAttribute('aria-pressed',x===b));
  try{localStorage.setItem('mode',mode)}catch(e){}
  say('Rejim tanlandi: '+b.textContent);
});
let shift=0;
$$('[data-size]').forEach(b=>b.onclick=()=>{shift=Math.max(-2,Math.min(10,shift+ +b.dataset.size));document.documentElement.style.fontSize=`calc(var(--fs) + ${shift}px)`});

/* ---------- Mikrofon ---------- */
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;let rec=null;
$$('[data-mic]').forEach(btn=>{const label=btn.textContent;btn.onclick=()=>{
  if(!SR)return say('Ovozli kiritish uchun Chrome yoki Edge kerak');
  if(rec)return rec.stop();
  stopVoice();const target=$('#'+btn.dataset.mic),live=btn.hasAttribute('data-live'),base=target.value.trim();
  const r=rec=new SR();r.lang='uz-UZ';r.interimResults=true;r.continuous=live;
  r.onresult=e=>{const t=[...e.results].map(x=>x[0].transcript).join(' ');if(live)$('#stage').textContent=t;else target.value=(base?base+', ':'')+t};
  r.onerror=e=>toast(e.error==='not-allowed'?'Mikrofonga ruxsat berilmadi':'Ovoz aniqlanmadi');
  r.onend=()=>{rec=null;btn.textContent=label;toast('Tinglash tugadi')};
  try{r.start();btn.textContent='Tinglanmoqda… to‘xtatish';toast('Gapiring, tinglayapman')}catch(e){rec=null;toast('Mikrofon ishga tushmadi')}
}});

/* ---------- Sahifalar ---------- */
function header(){
  $('#userbox').innerHTML=user?`<span><strong>${esc(user.name)}</strong></span><a class="btn" href="#cabinet">Kabinet</a><button id="logout">Chiqish</button>`
    :'<a class="btn pri" href="#cabinet">Kirish / Ro‘yxatdan o‘tish</a>';
  if(user)$('#logout').onclick=e=>guard(e.target,async()=>{await api('/api/logout','POST',{});location.hash='home';location.reload()});
}
async function status(){
  const s=await api('/api/status');user=s.user;services=s;header();
  $('#stats').innerHTML=[[s.stats.vacancies,'e’lon qilingan vakansiya'],[s.stats.employers,'ro‘yxatdan o‘tgan ish beruvchi'],[s.stats.seekers,'ro‘yxatdan o‘tgan ish izlovchi']].map(([n,t])=>`<div><b>${Number(n)}</b>${t}</div>`).join('');
  $('#health').textContent=`Gemini AI: ${s.gemini?'kalit sozlangan':'ulanmagan'}. Navoiy ovozi: ${s.tts?'ishlayapti':'ulanmagan'}.`;
}
function route(){
  let page=location.hash.slice(1)||'home';if(!$(`section[data-page="${page}"]`))page='home';
  if(mode!=='blind')stopVoice();$('#notice').hidden=true;
  $$('section[data-page]').forEach(s=>s.hidden=s.dataset.page!==page);
  $$('.nav a').forEach(a=>a.hash==='#'+page?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
  const title=$(`section[data-page="${page}"] h1`);document.title=(title&&page!=='cabinet'?title.textContent+' — ':'')+'TengImkonAI';
  if(page==='vacancies')guard(null,vacancies);
  if(page==='candidates')guard(null,loadCandidateDirectory);
  if(page==='employers')guard(null,loadWorkplaceIndex);
  if(page==='cabinet')guard(null,cabinet);
  if(page==='news')guard(null,news);
  if(page==='help')guard(null,docs);
  if(page==='home')guard(null,status);
  scrollTo(0,0);
}
addEventListener('hashchange',()=>{route();$('#main').focus({preventScroll:true});
  if(mode==='blind'&&!voiceBusy)speak(($('section[data-page]:not([hidden]) h1')?.textContent||'Sahifa')+'. Sahifani eshitish uchun Alt va O, buyruq uchun Alt va V.')});
$('#skip').onclick=e=>{e.preventDefault();$('#main').focus()};
$('#heroSearch').onsubmit=e=>{e.preventDefault();$('#filters').reset();$('#filters').q.value=$('#hq').value;location.hash='vacancies'};

/* ---------- Vakansiyalar ---------- */
const tags=v=>`<span class="tag">${esc(v.salary)}</span><span class="tag">${esc(v.city)}</span>`+[...v.fmts].map(f=>`<span class="tag">${LABELS.fmts[f]}</span>`).join('');
let searchRun=0;
function query(){const fd=new FormData($('#filters')),q=new URLSearchParams(fd);q.set('access',fd.getAll('access').join(','));return q}
async function vacancies(){
  const id=++searchRun, d=await api('/api/vacancies?'+query());if(id!==searchRun)return;
  $('#vcount').textContent=d.total?`${d.total} ta vakansiya topildi${d.total>d.items.length?`, ${d.items.length} tasi ko‘rsatildi`:''}`:'Hozircha mos vakansiya yo‘q.';
  $('#vlist').innerHTML=d.items.map(v=>`<article class="item" tabindex="-1" data-id="${v.id}"><h3>${esc(v.title)}</h3>${v.score===undefined?'':`<p class="match"><strong>Moslik: ${Number(v.score)}%</strong><progress max="100" value="${Number(v.score)}" aria-hidden="true"></progress><span class="muted">${esc(v.why.join('; '))}</span></p>`}<p class="muted">${esc(v.org)} · ${LABELS.fields[v.field]}${v.demo?' · NAMUNA (ariza qabul qilinmaydi)':''}</p>
    ${v.accessibility_score===null||v.accessibility_score===undefined?'':'<p><span class="tag ok">Inklyuziv ish joyi indeksi: '+Number(v.accessibility_score)+'/100 · moderator tekshirgan</span></p>'}
   <div>${tags(v)}</div><p>${esc(v.descr)}</p>${v.access?`<p class="muted">Ish beruvchi belgilagan qulayliklar:</p><div>${accessTags(v)}</div>`:''}<p class="muted">Mos toifalar: ${[...v.cats].map(c=>LABELS.cats[c]).join('; ')}</p>
   ${v.demo?'':v.applied?'<p><strong>Ariza yuborilgan</strong></p>':user&&user.role!=='seeker'?'':`<details><summary>Ariza yuborish</summary><label>Qo‘shimcha xat (ixtiyoriy)<textarea maxlength="1000" id="note${v.id}"></textarea></label><button class="pri" data-apply="${v.id}">Rezyume bilan yuborish</button></details>`}
   ${user?.role==='seeker'?`<p><button data-save="${v.id}" aria-pressed="${v.saved}">${v.saved?'Saqlangan':'Saqlash'}</button></p>`:''}</article>`).join('');
}
let timer;$('#filters').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>guard(null,vacancies),300)};
$('#filters').onsubmit=e=>{e.preventDefault();guard(null,vacancies)};
$('#vlist').onclick=e=>{const b=e.target.closest('[data-apply],[data-save]');if(!b)return;
  if(!user){location.hash='cabinet';return say('Avval tizimga kiring')}
  guard(b,async()=>{const {apply,save}=b.dataset;
    if(apply){await api(`/api/vacancies/${apply}/apply`,'POST',{note:$('#note'+apply).value});say('Arizangiz yuborildi')}
    else{const r=await api(`/api/vacancies/${save}/save`,'POST',{});say(r.saved?'Saqlandi':'Saqlanganlardan olib tashlandi')}
    await vacancies()})};

/* ---------- Inklyuziv ish joyi indeksi ---------- */
async function loadWorkplaceIndex(){
 const box=$('#workplaceIndexList');if(!box)return;
 try{const d=await api('/api/workplace-indexes');box.innerHTML=(d.items||[]).map(x=>'<article class="item"><h3>'+esc(x.org)+'</h3><p><strong>'+Number(x.score)+'/100</strong> · '+Number(x.answered)+'/20 mezon bo‘yicha ijobiy javob</p><progress max="100" value="'+Number(x.score)+'"></progress><span class="tag ok">Moderator tekshirgan</span></article>').join('')||'<p>Hozircha moderator tasdiqlagan indeks mavjud emas.</p>'}
 catch(e){box.textContent='Indeks ma’lumotini yuklab bo‘lmadi: '+e.message}
}

/* ---------- AI-karyera ---------- */
async function photoData(file){
 if(!file)return '';
 if(file.size>5*1024*1024)throw Error('Surat 5 MB dan kichik bo‘lsin');
 const ext=(file.name.match(/\.[^.]+$/)||[''])[0].toLowerCase();
 const supported=/^image\/(jpeg|png|webp)$/i.test(file.type)||['.jpg','.jpeg','.png','.webp'].includes(ext);
 if(!supported)throw Error('Surat JPG, PNG yoki WEBP formatida bo‘lsin. HEIC/HEIF faylini JPG formatiga aylantirib yuklang.');
 let source=null,release=()=>{};
 if(typeof createImageBitmap==='function'){
  try{source=await createImageBitmap(file);release=()=>source.close?.()}catch{}
 }
 if(!source){
  const url=URL.createObjectURL(file);
  try{
   source=await new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error('decode'));im.src=url});
   release=()=>URL.revokeObjectURL(url);
  }catch{URL.revokeObjectURL(url);throw Error('Brauzer bu suratni o‘qiy olmadi. Uni JPG yoki PNG formatida qayta saqlab yuklang.')}
 }
 try{
  const w=source.width||source.naturalWidth,h=source.height||source.naturalHeight;
  if(!w||!h)throw Error('Surat o‘lchamini aniqlab bo‘lmadi');
  let scale=Math.min(1,640/Math.max(w,h));
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
  if(!ctx)throw Error('Suratni qayta ishlash imkoni bo‘lmadi');
  for(let attempt=0;attempt<7;attempt++){
   canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));
   ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(source,0,0,canvas.width,canvas.height);
   for(const quality of [.82,.74,.66,.58,.5]){
    const data=canvas.toDataURL('image/jpeg',quality);
    if(data.length<=440000)return data;
   }
   scale*=.82;
  }
  throw Error('Suratni kerakli hajmgacha kichraytirib bo‘lmadi. Boshqa yoki kichikroq surat tanlang.');
 }finally{release()}
}
let cvPhoto='',currentCvData={},currentCvSummary='';
const photoInput=$('#cvPhoto');if(photoInput)photoInput.onchange=async()=>{try{cvPhoto=await photoData(photoInput.files[0]);$('#cvPhotoPreview').src=cvPhoto;$('#cvPhotoPreview').hidden=!cvPhoto}catch(e){say(e.message);photoInput.value=''}};
function makeCv(d,summary){const sec=(t,b)=>b?'<section><h2>'+t+'</h2>'+b+'</section>':'',line=(t,v)=>v?'<p><b>'+t+':</b> '+esc(v)+'</p>':'',bul=(v)=>v?'<ul>'+v.split(/[,;\n]+/).map(x=>x.trim()).filter(Boolean).map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>':'';const labels={yes:'Diplom bor',no:'Diplom yo‘q',in_progress:'Hozir o‘qiyapman',none:'Tajriba yo‘q',lt1:'1 yildan kam','1_3':'1–3 yil','3_5':'3–5 yil','5_10':'5–10 yil','10plus':'10 yildan ortiq'},edu={secondary:'Umumiy o‘rta ta’lim',vocational:'Professional / o‘rta maxsus',bachelor:'Bakalavr',master:'Magistr',phd:'PhD / doktorantura',other:'Boshqa'},fields={it:'Kompyuter va IT',law:'Huquq',phil:'Filologiya / Matn terish',craft:'Hunarmandchilik',econ:'Iqtisodiyot / Buxgalteriya',other:'Boshqa'};return '<article class="cv-document"><header><div><small>PROFESSIONAL REZYUME</small><h1>'+esc(d.full_name||user?.name||'Ism Familiya')+'</h1><h3>'+esc(d.position||'Nomzod')+'</h3></div>'+(cvPhoto?'<img class="cv-doc-photo" src="'+cvPhoto+'" alt="Nomzod surati">':'')+'</header><p class="cv-contact">'+[d.email,d.phone,d.city].filter(Boolean).map(esc).join(' · ')+'</p>'+sec('KASBIY PROFIL','<p>'+esc(summary||'Kasbiy profil')+'</p>')+sec('TA’LIM',line('Ta’lim darajasi',edu[d.education_level]||'')+line('Diplom holati',labels[d.diploma_status])+line('Ta’lim muassasasi',d.edu)+line('Mutaxassislik',d.specialty)+line('Bitirgan yil',d.graduation_year))+sec('ISH TAJRIBASI',line('Tajriba',labels[d.experience_years])+line('Lavozim',d.experience_role)+line('Tashkilot',d.experience_company)+line('Vazifalar',d.experience_details))+sec('KO‘NIKMALAR',bul(d.skills))+sec('TILLAR',bul(d.languages))+sec('SERTIFIKATLAR',bul(d.certificates))+sec('PORTFOLIO',line('Havola',d.portfolio))+'<footer>Rezyume nomzod taqdim etgan ma’lumotlar asosida shakllantirildi.</footer></article>'}
let cvPreviewWasOpen=false; function printCv(){if(!$('#cvPreview')?.innerHTML)return say('Avval CV yarating');const details=$('#cvPreviewDetails');cvPreviewWasOpen=!!details?.open;if(details)details.open=true;document.body.classList.add('printcv');window.print()}
$('#career').onsubmit=e=>{e.preventDefault();const f=new FormData(e.target),d=Object.fromEntries(f);d.showCat=f.has('showCat');
 guard(e.target.querySelector('.pri'),async()=>{
  toast('Tahlil qilinmoqda…');const r=await api('/api/ai/career','POST',d);
  currentCvData={...d,full_name:user?.name||d.full_name||'',email:user?.email||d.email||''};currentCvSummary=r.cv;
   const moreCareers=r.careers.slice(1).map((c,i)=>'<div class="item"><h3>'+esc(c.title)+'</h3><p>'+esc(c.why)+'</p></div>').join('');
   const vacancyCards=r.matches.length?r.matches.map(m=>'<div class="item"><h3>'+esc(m.title)+'</h3><p><b>Moslik: '+Number(m.score)+'%</b> · '+esc(m.org)+'</p><p>'+esc(m.why)+'</p></div>').join(''):'<p>Hozircha mos e’lon yo‘q.</p>';
   $('#careerOut').innerHTML='<div class="panel"><span class="tag">'+esc(r.source)+'</span><h2>Sizga mos kasb</h2><div class="item"><h3>'+esc(r.careers[0].title)+'</h3><p>'+esc(r.careers[0].why)+'</p></div>'+(moreCareers?'<details class="compact-details"><summary>Yana mos kasblar ('+r.careers.length-1+')</summary>'+moreCareers+'</details>':'')+'<details class="compact-details"><summary>Mos vakansiyalar ('+r.matches.length+')</summary>'+vacancyCards+'<a class="btn" href="#vacancies">Barcha vakansiyalar</a></details></div><div class="panel"><h2>Professional CV</h2><div class="row"><button class="pri" id="cvSave">CVni saqlash</button><button id="cvPrint">PDF yuklab olish</button><button id="cvRead" data-silent>Ovozli o‘qish</button></div><label class="check"><input id="cvPublish" type="checkbox"> CVimni tasdiqlangan ish beruvchilarning nomzodlar katalogida ko‘rsatishga roziman</label><p class="muted">Rozilik ixtiyoriy. Telefon va email ish beruvchilar katalogida yashiriladi. Surat va moslashtirish ehtiyojlarini ulashish alohida sozlanadi.</p><p id="cvSaveStatus" class="muted" role="status" aria-live="polite"></p><details id="cvPreviewDetails" class="compact-details"><summary>CV ko‘rinishini ko‘rish</summary><div id="cvPreview"></div></details><details class="compact-details"><summary>Kasbiy profilni tahrirlash</summary><label>Kasbiy profil<textarea id="cvSummary" rows="3" maxlength="2000"></textarea></label></details></div><details class="panel compact-details"><summary>Yordamchi texnologiyalar</summary><ul>'+r.tools.map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></details>';
  $('#cvSummary').value=r.cv;$('#cvPreview').innerHTML=makeCv(currentCvData,r.cv);
  $('#cvSummary').oninput=()=>{$('#cvPreview').innerHTML=makeCv(currentCvData,$('#cvSummary').value)};
  $('#cvPublish').checked=!!user?.cv_visible;
  $('#cvSave').onclick=ev=>guard(ev.target,async()=>{
    if(user?.role!=='seeker')throw Error('CVni saqlash uchun ish izlovchi sifatida tizimga kiring');
    const data={...currentCvData,full_name:user.name,email:user.email};
    await api('/api/cv','PUT',{cv:$('#cvSummary').value,cv_data:data,cv_photo:cvPhoto});
    user.cv=$('#cvSummary').value;user.cv_data=data;user.cv_photo=cvPhoto;
    const visibility=await api('/api/candidate-visibility','PUT',{
      cv_visible:$('#cvPublish').checked,
      share_needs:!!user.share_needs,share_photo:!!user.share_photo
    });
    user.cv_visible=!!visibility.cv_visible;
    user.share_needs=!!visibility.share_needs;
    user.share_photo=!!visibility.share_photo;
    $('#cvSaveStatus').textContent=user.cv_visible
      ?'CV saqlandi va roziligingiz bilan tasdiqlangan ish beruvchilar nomzodlar katalogiga joylashtirildi.'
      :'CV shaxsiy kabinetda saqlandi. Nomzodlar katalogida ko‘rinmaydi.';
    say(user.cv_visible?'CV saqlandi va nomzodlar katalogiga joylashtirildi':'CV shaxsiy kabinetga saqlandi');
  });
  $('#cvPrint').onclick=printCv;$('#cvRead').onclick=()=>speak($('#cvPreview').innerText);
  say('Natija tayyor. '+r.careers.map(c=>c.title).join(', '));
 })};
 addEventListener('afterprint',()=>{document.body.classList.remove('printcv');const details=$('#cvPreviewDetails');if(details&&!cvPreviewWasOpen)details.open=false});
/* ---------- Suhbat ---------- */
const QS=['O‘zingiz haqingizda qisqacha gapirib bering.','Nega aynan shu ishda ishlamoqchisiz?','Eng kuchli ko‘nikmangizga misol keltiring.','Qiyin vazifaga duch kelganda nima qilasiz?','Samarali ishlashingiz uchun qanday sharoit kerak?'];
let qi=0;
const showQ=()=>{$('#qnum').textContent=`Savol ${qi+1} / ${QS.length}`;$('#qtext').textContent=QS[qi];$('#answer').value='';$('#qfeed').innerHTML=''};
$('#qnext').onclick=()=>{qi=(qi+1)%QS.length;showQ();if(mode==='blind')speak(QS[qi])};
$('#qread').onclick=()=>speak(QS[qi]);
$('#qcheck').onclick=e=>guard(e.target,async()=>{const n=qi,r=await api('/api/ai/interview','POST',{question:QS[n],answer:$('#answer').value});if(n!==qi)return;
  $('#qfeed').innerHTML=`<div class="warn"><span class="tag">${esc(r.source)}</span><ul>${r.tips.map(t=>`<li>${esc(t)}</li>`).join('')}</ul></div>`;say(r.tips.join(' '))});
showQ();

/* ---------- Imtiyoz hisobi ---------- */
const money=n=>Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g,' ')+' so‘m';
const warn=t=>`<div class="warn">${t}</div>`, good=(a,b)=>`<div class="warn"><span class="big">${a}</span>${b}</div>`;
function benefits({count:n,salary:s,org,group,bhm,mhekm}){
  if(group!=='12')return warn('Tekshirilgan manbalarda bu imtiyozlar I va II guruh uchun belgilangan. III guruhga hisoblanmadi.');
  if(org==='state')return warn('1% imtiyozi va ish o‘rni subsidiyasi davlat tashkilotiga hisoblanmadi. Bandlik markazidan aniqlang.');
  const tax=s<mhekm?warn(`Maosh eng kam miqdordan (${money(mhekm)}) past, soliq imtiyozi sharti bajarilmaydi.`)
    :org==='ip'?good('Ijtimoiy soliq to‘lanmaydi','Yakka tartibdagi tadbirkor I–II guruh xodimlari uchun.')
    :good(`Yiliga ${money(n*s*.11*12)} tejash`,`Ijtimoiy soliq 12% o‘rniga 1%. Oyiga: ${money(n*s*.12)} o‘rniga ${money(n*s*.01)}.`);
  const sub=s>=2*mhekm?good(`${money(Math.min(n*3*mhekm,5e8))} gacha`,'Ish sharoiti yaratilganda har xodimga 3 × eng kam ish haqi. Rasmiy bandlik kamida 3 oy. Chegara 500 mln so‘m.')
    :warn(`3 × eng kam ish haqi subsidiyasi uchun maosh kamida ${money(2*mhekm)} bo‘lishi kerak.`);
  return tax+sub+good(`${money(n*40*bhm)} gacha`,'Ish joyini moslashtirish: har o‘ringa 40 BHM gacha. Kafolatlangan summa emas.');
}
$('#calc').onsubmit=e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));for(const k of['count','salary','bhm','mhekm'])d[k]=Number(d[k]);
  if(!d.title.trim())return say('Vakansiya nomini kiriting');
  if(!Number.isInteger(d.count)||d.count<1||d.count>500)return say('Xodimlar soni 1 dan 500 gacha bo‘lsin');
  if(!(d.salary>0&&d.bhm>0&&d.mhekm>0))return say('Maosh va ko‘rsatkichlarni to‘g‘ri kiriting');
  guard(e.target.querySelector('.pri'),async()=>{const r=await api('/api/ai/employer','POST',{title:d.title});
    $('#calcOut').innerHTML=`<div class="panel"><span class="tag">${esc(r.source)}</span><h2>${esc(d.title)} — ${d.count} xodim</h2><h3>Kim samarali bajara oladi?</h3><p>${esc(r.who)}</p><h3>Moslashtirish qadamlari</h3><ol>${r.steps.slice(0,3).map(x=>`<li>${esc(x)}</li>`).join('')}</ol></div>
      <div class="panel" id="ben"><h2>Imtiyozlar</h2>${benefits(d)}<p class="muted">Taxminiy hisob. Subsidiyalarni birga olish tartibi tekshirilmagan. BHM va eng kam ish haqini rasmiy manbada tekshiring.</p><button id="benRead" data-silent>Natijani o‘qish</button></div>`;
    const read=()=>speak($('#calcOut').innerText);$('#benRead').onclick=read;toast('Hisob tayyor');if(mode==='blind')read()})};

/* ---------- Muloqot ---------- */
['Assalomu alaykum!','Iltimos, yozib bering.','Sekinroq gapiring, iltimos.','Savolni takrorlay olasizmi?','Rahmat, javobingizni kutaman.'].forEach(p=>{
  const b=document.createElement('button');b.textContent=p;b.onclick=()=>{$('#say').value=p;$('#stage').textContent=p};$('#phrases').append(b)});
$('#showSay').onclick=()=>{$('#stage').textContent=$('#say').value.trim()||'Avval matn yozing'};
$('#speakSay').onclick=()=>{const t=$('#say').value.trim();t?speak(t):toast('Avval matn yozing')};

/* ---------- Kabinet ---------- */
function authForms(){
  $('#cab').innerHTML=`<h1>Tizimga kirish</h1><div class="split">
  <form class="panel" id="login"><h2>Kirish</h2><label>Email<input name="email" type="email" autocomplete="username" required></label><label>Parol<input name="password" type="password" autocomplete="current-password" required></label><button class="pri">Kirish</button></form>
  <form class="panel" id="register"><h2>Ro‘yxatdan o‘tish</h2><label>Kim sifatida<select name="role" id="role"><option value="seeker">Ish izlovchi</option><option value="employer">Ish beruvchi</option></select></label>
   <label>Ism va familiya<input name="name" maxlength="100" required></label><label id="orgRow" hidden>Tashkilot nomi<input name="org" maxlength="150"></label>
   <label>Email<input name="email" type="email" autocomplete="email" required></label><label>Parol (kamida 8 belgi)<input name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password" required></label><button class="pri">Ro‘yxatdan o‘tish</button></form></div>`;
  $('#role').onchange=e=>$('#orgRow').hidden=e.target.value!=='employer';
  for(const [id,path] of [['login','/api/login'],['register','/api/register']])
    $('#'+id).onsubmit=e=>{e.preventDefault();guard(e.target.querySelector('.pri'),async()=>{await api(path,'POST',Object.fromEntries(new FormData(e.target)));await status();await cabinet();say('Xush kelibsiz, '+user.name)})};
}
const date=t=>new Date(t*1000).toLocaleDateString('ru-RU');
const accountBox=()=>`<details class="panel"><summary>Akkauntni o‘chirish</summary><p>Barcha ma’lumotlaringiz qaytarib bo‘lmaydigan tarzda o‘chadi.</p><label>Parol<input type="password" id="delPw"></label><button class="danger" data-delaccount>Akkauntni o‘chirish</button></details>`;
const vacancyForm=()=>`<form class="panel" id="vform"><h2 id="vtitle">Yangi e’lon</h2><div class="fields">
 <label>Lavozim<input name="title" maxlength="120" required></label><label>Shahar<input name="city" maxlength="80" required></label><label>Maosh<input name="salary" maxlength="60" placeholder="3–4 mln so‘m" required></label><label>Yo‘nalish<select name="field">${options(LABELS.fields)}</select></label></div>
 ${[['fmts','Ish formati'],['cats','Mos toifalar']].map(([k,t])=>`<fieldset><legend>${t}</legend>${Object.entries(LABELS[k]).map(([v,l])=>`<label class="check"><input type="checkbox" name="${k}" value="${v}">${l}</label>`).join('')}</fieldset>`).join('')}
 ${accessBoxes('Ish joyida mavjud qulayliklar')}
 <label>Vazifalar va sharoitlar<textarea name="descr" maxlength="2000" required></textarea></label><div class="row"><button class="pri">Moderatsiyaga yuborish</button><button type="reset">Tozalash</button></div></form>`;
let cabData, editing=null;
async function cabinet(){
  await status();if(!user)return authForms();
  const d=cabData=await api('/api/cabinet');editing=null;let h=`<h1>Shaxsiy kabinet</h1>`;
  const p=user.profile||{};
  if(user.role==='seeker')h+=`<form class="panel" id="profile"><h2>Moslik profili</h2><p class="muted">To‘ldirsangiz, vakansiyalarda moslik foizi chiqadi. Bu ma’lumot ish beruvchiga ko‘rsatilmaydi, istalgan payt o‘chirishingiz mumkin.</p>
    <div class="fields"><label>Moslashtirish ehtiyoji (ixtiyoriy)<select name="cat"><option value="">Ko‘rsatmaslik</option>${options(LABELS.cats,p.cat)}</select></label><label>Yo‘nalish<select name="field">${options(LABELS.fields,p.field)}</select></label><label>Ish formati<select name="fmt">${options(LABELS.fmts,p.fmt)}</select></label></div>
    <label>Ko‘nikmalar<textarea name="skills" maxlength="800">${esc(p.skills||'')}</textarea></label>${accessBoxes('Sizga kerakli qulayliklar',p.access||[])}
    <div class="row"><button class="pri">Profilni saqlash</button>${user.profile?'<button type="button" id="clearProfile" class="danger">Profilni o‘chirish</button>':''}</div></form><div class="panel"><h2>Mening arizalarim</h2>${d.applications.map(a=>`<div class="item"><h3>${esc(a.title)}</h3><p>${esc(a.org)} · ${date(a.created)}</p><span class="tag">${STATUS[a.status]}</span> <button data-withdraw="${a.id}">Bekor qilish</button></div>`).join('')||'<p>Hozircha ariza yo‘q.</p>'}</div>
    <div class="panel"><h2>Saqlangan vakansiyalar</h2>${d.saved.map(v=>`<div class="item"><h3>${esc(v.title)}</h3><p>${esc(v.org)} · ${esc(v.salary)}</p><button data-unsave="${v.id}">Olib tashlash</button></div>`).join('')||'<p>Bo‘sh.</p>'}</div>
    <form class="panel" id="cvForm"><h2>Mening rezyumem</h2><label>Ariza bilan shu matn yuboriladi<textarea name="cv" rows="14" maxlength="8000"></textarea></label><button class="pri">Saqlash</button></form>${accountBox()}`;
  else if(user.role==='employer')h+=`<div class="panel"><h2>Kelgan arizalar</h2>${d.applications.map(a=>`<div class="item"><h3>${esc(a.name)} — ${esc(a.title)}</h3><p>${esc(a.email)} · ${date(a.created)}</p><p>${esc(a.note)}</p><details><summary>Rezyumeni ko‘rish</summary>${a.cv_photo?'<img class="cv-thumb" src="'+esc(a.cv_photo)+'" alt="Nomzod surati">':''}<pre>${esc(a.cv)}</pre><p><b>Diplom:</b> ${esc(({yes:'Bor',no:'Yo‘q',in_progress:'O‘qimoqda'})[a.cv_data?.diploma_status]||'Ko‘rsatilmagan')} · <b>Tajriba:</b> ${esc(({none:'Yo‘q',lt1:'1 yildan kam','1_3':'1–3 yil','3_5':'3–5 yil','5_10':'5–10 yil','10plus':'10 yildan ortiq'})[a.cv_data?.experience_years]||'Ko‘rsatilmagan')}</p></details><label>Ariza holati<select data-status="${a.id}">${options(STATUS,a.status)}</select></label></div>`).join('')||'<p>Hozircha ariza yo‘q.</p>'}</div>
    <div class="panel"><h2>Mening e’lonlarim</h2>${d.vacancies.map(v=>`<div class="item"><h3>${esc(v.title)}</h3><p><span class="tag">${VSTATUS[v.status]}</span>${tags(v)}</p><div class="row"><button data-edit="${v.id}">Tahrirlash</button><button class="danger" data-del="${v.id}">O‘chirish</button></div></div>`).join('')||'<p>E’lon yo‘q.</p>'}</div>${vacancyForm()}${accountBox()}`;
  else h+=`<div class="panel"><h2>Moderatsiya navbati (${d.pending.length})</h2>${d.pending.map(v=>`<div class="item"><h3>${esc(v.title)}</h3><p>${esc(v.org)} · ${esc(v.email)}</p><p>${tags(v)}${accessTags(v)}</p><p>${esc(v.descr)}</p><p>Toifalar: ${[...v.cats].map(c=>LABELS.cats[c]).join('; ')}</p><div class="row"><button class="pri" data-mod="${v.id}" data-to="approved">Tasdiqlash</button><button class="danger" data-mod="${v.id}" data-to="rejected">Rad etish</button></div></div>`).join('')||'<p>Navbat bo‘sh.</p>'}</div>
    <div class="panel"><h2>E’lon qilinganlar</h2>${d.published.map(v=>`<div class="item"><h3>${esc(v.title)}</h3><p>${esc(v.org)}${v.demo?' · namuna':''}</p><button class="danger" data-mod="${v.id}" data-to="rejected">E’londan olish</button></div>`).join('')||'<p>Bo‘sh.</p>'}</div>`;
  $('#cab').innerHTML=h;
  if(window.enhanceCandidateCabinet)window.enhanceCandidateCabinet();
  if($('#cvForm')){
   const d=user.cv_data||{};currentCvData={...d,full_name:user.name,email:user.email};cvPhoto=user.cv_photo||'';
    $('#cvForm').innerHTML='<h2>Mening rezyumem</h2><p class="muted">Asosiy ma’lumotlarni yangilang. Qolgan bo‘limlar ixtiyoriy.</p><div class="cv-grid">'+Object.entries({phone:'Telefon',city:'Shahar / tuman',position:'Maqsadli lavozim'}).map(([k,v])=>'<label>'+v+'<input data-cvfield="'+k+'" value="'+esc(d[k]||'')+'"></label>').join('')+
    '<label>Ta’lim darajasi<select data-cvfield="education_level"><option value="">Tanlang</option>'+options({secondary:'Umumiy o‘rta ta’lim',vocational:'Professional / o‘rta maxsus',bachelor:'Bakalavr',master:'Magistr',phd:'PhD / doktorantura',other:'Boshqa'},d.education_level)+'</select></label>'+
    '<label>Diplom holati<select data-cvfield="diploma_status"><option value="">Tanlang</option>'+options({yes:'Diplom bor',in_progress:'Hozir o‘qiyapman',no:'Diplom yo‘q'},d.diploma_status)+'</select></label>'+
    '<label>Ish tajribasi<select data-cvfield="experience_years"><option value="">Tanlang</option>'+options({none:'Tajriba yo‘q',lt1:'1 yildan kam','1_3':'1–3 yil','3_5':'3–5 yil','5_10':'5–10 yil','10plus':'10 yildan ortiq'},d.experience_years)+'</select></label><label class="full">Ko‘nikmalar<textarea data-cvfield="skills" rows="2">'+esc(d.skills||'')+'</textarea></label></div>'+
    '<details class="compact-details"><summary>Qo‘shimcha ma’lumotlar (ixtiyoriy)</summary><div class="cv-grid">'+Object.entries({edu:'Ta’lim muassasasi',specialty:'Mutaxassislik',graduation_year:'Bitirgan yil',experience_role:'Lavozim',experience_company:'Tashkilot',languages:'Tillar',certificates:'Sertifikatlar',portfolio:'Portfolio / LinkedIn'}).map(([k,v])=>'<label>'+v+'<input data-cvfield="'+k+'" value="'+esc(d[k]||'')+'"></label>').join('')+'<label class="full">Tajriba va vazifalar<textarea data-cvfield="experience_details" rows="2">'+esc(d.experience_details||'')+'</textarea></label></div></details>'+
    '<details class="compact-details"><summary>CV surati (ixtiyoriy)</summary><label>Surat tanlash<input id="cabCvPhoto" type="file" accept="image/jpeg,image/png,image/webp"></label><img id="cabCvPhotoPreview" class="cv-thumb" alt="CV surati" '+(cvPhoto?'src="'+cvPhoto+'"':'hidden')+'></details>'+
    '<label>Kasbiy profil<textarea name="cv" rows="3" maxlength="2000"></textarea></label><div class="row"><button class="pri">CVni saqlash</button><button type="button" id="cabCvPdf">PDF yuklab olish</button></div><details id="cvPreviewDetails" class="compact-details"><summary>CV ko‘rinishini ko‘rish</summary><div id="cvPreview"></div></details>';
   $('#cvForm').cv.value=user.cv||'';
   $('#cabCvPhoto').onchange=async e=>{try{cvPhoto=await photoData(e.target.files[0]);$('#cabCvPhotoPreview').src=cvPhoto;$('#cabCvPhotoPreview').hidden=!cvPhoto}catch(err){e.target.value='';say(err.message)}};
   const getData=()=>{const v={...currentCvData};$('#cvForm').querySelectorAll('[data-cvfield]').forEach(el=>v[el.dataset.cvfield]=el.value);v.full_name=user.name;v.email=user.email;return v};
   const draw=()=>{$('#cvPreview').innerHTML=makeCv(getData(),$('#cvForm').cv.value)};
    draw();$('#cvForm').cv.oninput=draw;$('#cvForm').querySelectorAll('[data-cvfield]').forEach(el=>{el.addEventListener('input',draw);el.addEventListener('change',draw)});
   $('#cvForm').onsubmit=e=>{e.preventDefault();guard(e.target.querySelector('.pri'),async()=>{const data=getData();await api('/api/cv','PUT',{cv:e.target.cv.value,cv_data:data,cv_photo:cvPhoto});user.cv=e.target.cv.value;user.cv_data=data;user.cv_photo=cvPhoto;currentCvData=data;say('Professional CV saqlandi')})};
   $('#cabCvPdf').onclick=()=>{draw();printCv()};
  }
  const pf=$('#profile');if(pf){
    pf.onsubmit=e=>{e.preventDefault();const fd=new FormData(pf),v=Object.fromEntries(fd);v.access=fd.getAll('access');guard(pf.querySelector('.pri'),async()=>{await api('/api/profile','PUT',v);await cabinet();say('Profil saqlandi. Vakansiyalarda moslik foizi ko‘rinadi')})};
    if($('#clearProfile'))$('#clearProfile').onclick=e=>guard(e.target,async()=>{await api('/api/profile','PUT',{clear:true});await cabinet();say('Profil o‘chirildi')})}
  const f=$('#vform');if(f){
    f.onreset=()=>{editing=null;$('#vtitle').textContent='Yangi e’lon'};
    f.onsubmit=e=>{e.preventDefault();const fd=new FormData(f),v=Object.fromEntries(fd);v.fmts=fd.getAll('fmts').join('');v.cats=fd.getAll('cats').join('');v.access=fd.getAll('access');
      guard(f.querySelector('.pri'),async()=>{await api('/api/vacancies'+(editing?'/'+editing:''),editing?'PUT':'POST',v);await cabinet();say('E’lon moderatsiyaga yuborildi')})}}
}
$('#cab').addEventListener('change',e=>{const id=e.target.dataset.status;if(id)guard(e.target,async()=>{await api('/api/applications/'+id,'PUT',{status:e.target.value});say('Holat yangilandi')})});
$('#cab').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const d=b.dataset;
  if(d.edit){const v=cabData.vacancies.find(x=>x.id==d.edit),f=$('#vform');f.reset();editing=v.id;
    for(const k of['title','city','salary','field','descr'])f.elements[k].value=v[k];
    f.querySelectorAll('[type=checkbox]').forEach(c=>c.checked=c.name==='access'?v.access.split(',').includes(c.value):v[c.name].includes(c.value));$('#vtitle').textContent='E’lonni tahrirlash';f.elements.title.focus();return}
  let job;
  if(d.withdraw)job=()=>confirm('Ariza bekor qilinsinmi?')&&api('/api/applications/'+d.withdraw,'DELETE',{});
  else if(d.unsave)job=()=>api(`/api/vacancies/${d.unsave}/save`,'POST',{});
  else if(d.del)job=()=>confirm('E’lon va unga kelgan arizalar o‘chirilsinmi?')&&api('/api/vacancies/'+d.del,'DELETE',{});
  else if(d.mod)job=()=>api('/api/moderate/'+d.mod,'POST',{status:d.to});
  else if('delaccount'in d)job=async()=>{if(!confirm('Akkaunt butunlay o‘chirilsinmi?'))return false;await api('/api/account/delete','POST',{password:$('#delPw').value});location.hash='home';location.reload()};
  if(job)guard(b,async()=>{if(await job()===false)return;await cabinet();say('Bajarildi')})});

/* ---------- Ovozli boshqaruv ---------- */
const plain=s=>s.toLowerCase().replace(/[‘’ʻʼ'`.,!?]/g,'').trim();
const PAGES=[['bosh sahifa','home'],['yangilik','news'],['vakansiya','vacancies'],['ish elon','vacancies'],['nomzod','candidates'],['karyera','career'],['rezyume','career'],['suhbat mashq','interview'],['ish beruvchi','employers'],['muloqot','talk'],['yordam bolimi','help'],['huquq','help'],['kabinet','cabinet'],['kirish','cabinet']];
const ORD=['birinchi','ikkinchi','uchinchi','tortinchi','beshinchi','oltinchi','yettinchi','sakkizinchi','toqqizinchi','oninchi'];
const HELP='Buyruqlar: royxatdan otish, kirish, chiqish, yangiliklar, huquqlar, vakansiyalar, kabinet, rezyume, bosh sahifa, yordam bo‘limi. Qidir va so‘z. Birinchi vakansiya, keyingisi, oldingisi. O‘qib ber. Saqla. Ariza yubor, keyin tasdiqlayman. To‘xtat.';
let pos=-1,pendingApply=null,cmdRec=null;
let voiceBusy=false,waiting=null,secret=false;
const reply=t=>{$('#heard').textContent=t;return speak(t)};
const onPage=()=>$('section[data-page]:not([hidden])').dataset.page;
async function openPage(p){if(onPage()!==p){history.pushState(null,'','#'+p);route()}if(p==='vacancies')await vacancies();if(p==='news')await news();if(p==='help')await docs()}
const LIST={vacancies:['#vlist','vakansiya'],news:['#nlist','yangilik'],help:['#dlist','hujjat']};
async function showItem(i){
  if(!LIST[onPage()])await openPage('vacancies');
  const [box,noun]=LIST[onPage()];await openPage(onPage());const list=$$(box+' .item');if(!list.length)return reply('Ro‘yxat bo‘sh');
  pos=Math.max(0,Math.min(i,list.length-1));list.forEach((x,n)=>x.classList.toggle('current',n===pos));
  const el=list[pos];el.focus({preventScroll:true});el.scrollIntoView({block:'center'});
  const copy=el.cloneNode(true);copy.querySelectorAll('details,button,a,.row').forEach(x=>x.remove());
  return reply(`${pos+1}-${noun}, jami ${list.length}. `+[...copy.children].map(x=>x.children.length?[...x.children].map(y=>y.textContent).join('. '):x.textContent).join('. '));
}
async function command(raw){
  const t=plain(raw);if(!t)return;
  const confirmId=pendingApply;pendingApply=null;
  if(t.includes('toxta')||t.includes('jim')){stopVoice();$('#handsfree').checked=false;$('#heard').textContent='To‘xtatildi';return}
  if(t.includes('royxat'))return wizard(true);
  if(t==='kirish'||t.includes('tizimga kir')){if(user)return reply('Siz tizimga kirgansiz');return wizard(false)}
  if(t.includes('chiqish')){if(!user)return reply('Siz kirmagansiz');await api('/api/logout','POST',{});await status();await openPage('home');return reply('Tizimdan chiqdingiz')}
  if(t.includes('toliq matn')){const b=onPage()==='help'&&$('#dlist .item.current [data-doc-read]');if(!b)return reply('Avval hujjatni tanlang');return readDoc(b.dataset.docRead)}
  if(confirmId){
    if(t.includes('tasdiqla')){await api(`/api/vacancies/${confirmId}/apply`,'POST',{note:''});await openPage('vacancies');return reply('Arizangiz yuborildi')}
    reply('Ariza bekor qilindi');if(t.includes('bekor')||t==='yoq')return;
  }
  if(t.includes('buyruq'))return reply(HELP);
  const current=()=>onPage()==='vacancies'?$('#vlist .item.current'):null;
  if(t.includes('ariza yubor')||t==='saqla'||t.includes('saqlab qoy')){
    const el=current();if(!el)return reply('Avval vakansiyani tanlang. Masalan: birinchi vakansiya');
    if(!user)return reply('Avval tizimga kiring');if(user.role!=='seeker')return reply('Bu amal ish izlovchi uchun');
    const name=el.querySelector('h3').textContent;
    if(t.includes('saqla')){const r=await api(`/api/vacancies/${el.dataset.id}/save`,'POST',{});return reply(r.saved?'Saqlandi':'Saqlanganlardan olib tashlandi')}
    if(!el.querySelector('[data-apply]'))return reply('Bu vakansiyaga ariza yuborib bo‘lmaydi yoki allaqachon yuborilgan');
    pendingApply=el.dataset.id;return reply(`${name} lavozimiga rezyumeingiz bilan ariza yuborilsinmi? Tasdiqlayman yoki bekor deng.`);
  }
  const search=t.match(/^(?:qidir|izla)\s+(.+)|^(.+?)\s+(?:qidir|izla)$/);
  if(search){$('#filters').reset();$('#filters').q.value=search[1]||search[2];await openPage('vacancies');pos=-1;return reply($('#vcount').textContent)}
  const n=ORD.findIndex(w=>t.startsWith(w));const digit=t.match(/^(\d{1,2})/);
  if(n>=0||digit)return showItem(n>=0?n:digit[1]-1);
  if(t.includes('keyingi')){if(onPage()==='interview'){$('#qnext').click();return speak($('#qtext').textContent)}return showItem($('section[data-page]:not([hidden]) .item.current')?pos+1:0)}
  if(t.includes('oldingi'))return showItem(pos-1);
  if(t.includes('oqi')){if($('section[data-page]:not([hidden]) .item.current'))return showItem(pos);return speak($('section[data-page]:not([hidden])').innerText)}
  const page=PAGES.find(([w])=>t.includes(w));
  if(page){pos=-1;await openPage(page[1]);return reply($('section[data-page]:not([hidden]) h1')?.textContent||'Ochildi')}
  if(t.includes('yordam'))return reply(HELP);
  reply(`Tushunmadim: ${raw}. Buyruqlar deb ayting.`);
}
const run1=async t=>{
  try{await command(t)}catch(e){await reply(e.message)}
  if($('#handsfree').checked&&!voiceBusy&&!$('#voicePanel').hidden)listen();
};
function deliver(t){if(waiting){const done=waiting;waiting=null;done(t)}else run1(t)}
function listen(){
  if(cmdRec)return cmdRec.abort();
  $('#voicePanel').hidden=false;stopVoice();
  if(!SR){$('#cmd').focus();$('#heard').textContent+=' Bu brauzerda ovoz tanilmaydi, yozib javob bering.';return}
  if(rec)rec.stop();
  const r=cmdRec=new SR();r.lang='uz-UZ';
  r.onresult=e=>{const t=e.results[0][0].transcript;if(!secret)$('#heard').textContent='Eshitildi: '+t;deliver(t)};
  r.onerror=e=>{if(e.error==='aborted')return;$('#handsfree').checked=false;$('#heard').textContent=e.error==='not-allowed'?'Mikrofonga ruxsat berilmadi':'Ovoz aniqlanmadi. Alt+V bosib qayta ayting yoki yozing.';speak($('#heard').textContent)};
  r.onend=()=>{if(cmdRec===r){cmdRec=null;$('#voiceBtn').textContent='Ovozli boshqaruv (Alt+V)'}};
  try{r.start();$('#voiceBtn').textContent='Tinglanmoqda…';if(!waiting)$('#heard').textContent='Gapiring'}catch(e){cmdRec=null}
}

/* ---------- Ovoz bilan ro‘yxatdan o‘tish va kirish ---------- */
const CANCEL=Symbol('bekor');
async function ask(question,isSecret=false){
  secret=isSecret;$('#voicePanel').hidden=false;$('#cmd').type=isSecret?'password':'text';$('#cmd').value='';$('#cmd').focus();
  $('#heard').textContent=question;
  const answer=new Promise(done=>waiting=done), mine=waiting;
  await speak(question);
  if(waiting===mine&&!cmdRec)listen();
  const t=await answer;cmdRec?.abort();cmdRec=null;$('#voiceBtn').textContent='Ovozli boshqaruv (Alt+V)';
  if(t===null||plain(t)==='bekor')throw CANCEL;
  return t.trim();
}
async function confirmed(question){
  for(;;){const a=plain(await ask(question+' Ha yoki yo‘q.'));if(/^(ha|xa|togri|tasdiqlayman)/.test(a))return true;if(/^(yoq|notogri)/.test(a))return false}
}
const DIGITS={nol:0,bir:1,ikki:2,uch:3,tort:4,besh:5,olti:6,yetti:7,sakkiz:8,toqqiz:9};
const digitsOnly=s=>plain(s).split(/\s+/).map(w=>w in DIGITS?DIGITS[w]:w).join('').replace(/\D/g,'');
function toEmail(s){
  let t=' '+s.toLowerCase().replace(/[‘’ʻʼ'`]/g,'')+' ';
  for(const [re,to] of [[/ (kuchukcha|sobaka|et|at) /g,' @ '],[/ (nuqta|tochka) /g,' . '],[/ pastki chiziq /g,' _ '],[/ (chiziqcha|tire) /g,' - ']])t=t.replace(re,to);
  t=t.split(/\s+/).map(w=>w in DIGITS?DIGITS[w]:w).join('');
  return t.replace(/(jimeyl|djimeyl|gmeyl)/,'gmail').replace(/\.kom$/,'.com').replace(/\.+$/,'');
}
const spell=e=>[...e].map(c=>({'@':'kuchukcha','.':'nuqta','_':'pastki chiziq','-':'chiziqcha'}[c]||c)).join(', ');
async function askField(q,parse,check,error,show=x=>x){
  for(;;){const v=parse(await ask(q));if(!check(v)){await speak(error);continue}if(await confirmed(`${show(v)}. To‘g‘rimi?`))return v}
}
const askEmail=()=>askField('Email manzilingizni ayting. At belgisi o‘rniga kuchukcha, nuqta o‘rniga nuqta deng. Yoki yozib Enter bosing.',toEmail,v=>/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v),'Email tushunarsiz. Qayta urinamiz.',spell);
async function askPassword(isNew){
  for(;;){
    let a=await ask('Parol. Xavfsizroq yo‘l: klaviaturada yozib Enter bosing. Yoki “ovoz bilan” deb ayting. Atrofdagilar eshitishi mumkin.',true);
    if(plain(a).startsWith('ovoz'))a=digitsOnly(await ask(isNew?'Kamida sakkizta raqamni birma-bir ayting.':'Parol raqamlarini birma-bir ayting.',true));
    if(!isNew||a.length>=8)return a;
    await speak('Parol kamida sakkiz belgidan iborat bo‘lsin.');
  }
}
async function wizard(isRegister){
  if(voiceBusy)return;if(user)return reply('Siz tizimga kirgansiz. Avval chiqish deng.');
  voiceBusy=true;
  try{
    await openPage('cabinet');await speak((isRegister?'Ro‘yxatdan o‘tishni boshlaymiz.':'Tizimga kiramiz.')+' Istalgan payt bekor deyishingiz mumkin.');
    const d={};
    if(isRegister){
      while(!d.role){const a=plain(await ask('Siz ish izlovchimisiz yoki ish beruvchi?'));if(a.includes('beruvchi'))d.role='employer';else if(a.includes('izlovchi')||a.includes('qidir'))d.role='seeker'}
      d.name=await askField('Ism va familiyangizni ayting.',x=>x.replace(/\.$/,''),v=>v.length>1,'Ism eshitilmadi.');
      if(d.role==='employer')d.org=await askField('Tashkilot nomini ayting.',x=>x.replace(/\.$/,''),v=>v.length>1,'Nom eshitilmadi.');
    }
    d.email=await askEmail();d.password=await askPassword(isRegister);
    if(isRegister&&!await confirmed('Akkaunt yaratilsinmi?'))throw CANCEL;
    await api(isRegister?'/api/register':'/api/login','POST',d);await status();await cabinet();
    await reply('Xush kelibsiz, '+user.name+'. Shaxsiy kabinet ochildi.');
  }catch(e){await reply(e===CANCEL?'Bekor qilindi':e.message+'. Qayta urinish uchun kirish yoki royxatdan otish deng.')}
  finally{voiceBusy=false;waiting=null;secret=false;$('#cmd').type='text';$('#cmd').value=''}
}
$('#voiceBtn').onclick=listen;
$('#cmdForm').onsubmit=e=>{e.preventDefault();const x=$('#cmd').value;$('#cmd').value='';if(!x)return;if(waiting)stopVoice();cmdRec?.abort();cmdRec=null;deliver(x)};
const closeVoice=()=>{$('#voicePanel').hidden=true;$('#handsfree').checked=false;pendingApply=null;cmdRec?.abort();if(waiting){const w=waiting;waiting=null;w(null)}else stopVoice()};
$('#voiceClose').onclick=closeVoice;

/* ---------- Klaviatura va fokusni o‘qish ---------- */
const setBlind=()=>{const on=mode!=='blind';$(`[data-mode-btn="${on?'blind':'std'}"]`).click();
  if(on)speak('Ko‘zi ojizlar rejimi yoqildi. Ovozli buyruq: Alt va V. Sahifani o‘qish: Alt va O. Ro‘yxatdan o‘tish uchun Alt va V bosib, royxatdan otish deng.')};
$('#blindOn').onclick=setBlind;
addEventListener('keydown',e=>{
  if(e.key==='Escape'&&waiting)closeVoice();
  if(!e.altKey)return;
  const f={KeyV:listen,KeyB:setBlind,KeyO:()=>$('#readPage').click()}[e.code];if(f){e.preventDefault();f()}});
let tabbed=false;
addEventListener('keydown',e=>{if(e.key==='Tab')tabbed=true});addEventListener('pointerdown',()=>tabbed=false);
const labelOf=el=>{
  const base=el.getAttribute('aria-label')||el.labels?.[0]?.firstChild?.textContent?.trim()||el.labels?.[0]?.textContent?.trim()||(el.matches('input,textarea')?el.placeholder:el.textContent)||'';
  if(el.type==='checkbox')return `${el.labels?.[0]?.textContent||base}, belgi ${el.checked?'qo‘yilgan':'qo‘yilmagan'}`;
  if(el.tagName==='SELECT')return `${base}, ro‘yxat, tanlangan: ${el.selectedOptions[0]?.text}`;
  if(el.matches('input,textarea'))return `${base}, matn maydoni${el.type==='password'||!el.value?'':', yozilgan: '+el.value}`;
  return base+(el.tagName==='A'?', havola':el.tagName==='BUTTON'?', tugma':'');
};
document.addEventListener('focusin',e=>{if(mode==='blind'&&tabbed&&!voiceBusy&&e.target.matches('a,button,input,select,textarea,summary'))speak(labelOf(e.target).slice(0,300))});

/* ---------- Yangiliklar va huquqlar ---------- */
let newsAll='',newsRun=0;
const safeLink=u=>String(u).startsWith('https://')?esc(u):'#';
async function news(){
  const id=++newsRun;if(!$('#nlist').children.length)$('#ncount').textContent='Yuklanmoqda…';
  const d=await api('/api/news?all='+newsAll);if(id!==newsRun)return;const admin=user?.role==='admin';
  $('#ncount').textContent=(d.items.length?`${d.items.length} ta yangilik`:newsAll?'Yangilik yo‘q.':'Hozircha bizga tegishli yangilik topilmadi. “Barcha yangiliklar”ni ko‘ring.')+(d.error?' Manbaga ulanib bo‘lmadi, saqlangan ro‘yxat ko‘rsatildi.':'');
  $('#nlist').innerHTML=d.items.map((n,i)=>`<article class="item" tabindex="-1"><h3>${esc(n.title)}</h3><p class="muted">${esc(n.source)} · ${date(n.published)}</p><p>${esc(n.summary)}</p>
    <div class="row"><button data-news-read="${i}" data-silent>Eshitish</button><a class="btn" href="${safeLink(n.link)}" target="_blank" rel="noopener">Manbada o‘qish</a>${admin?`<button class="danger" data-news-del="${n.id}">Yashirish</button>`:''}</div></article>`).join('');
  $$('[data-news-read]').forEach(b=>b.onclick=()=>{const n=d.items[b.dataset.newsRead];speak(n.title+'. '+n.summary)});
  $$('[data-news-del]').forEach(b=>b.onclick=()=>guard(b,async()=>{await api('/api/news/'+b.dataset.newsDel,'DELETE',{});await news()}));
  if(!admin)$('#nadmin').innerHTML='';else if(!$('#addNews')){
    $('#nadmin').innerHTML=`<form class="panel" id="addNews"><h2>Yangilik qo‘shish</h2><label>Sarlavha<input name="title" maxlength="300" required></label><label>Qisqa matn<textarea name="summary" maxlength="2000" required></textarea></label><label>Manba havolasi<input name="url" type="url" required></label><button class="pri">Qo‘shish</button></form>`;
    $('#addNews').onsubmit=e=>{e.preventDefault();const f=e.target;guard(f.querySelector('.pri'),async()=>{await api('/api/news','POST',Object.fromEntries(new FormData(f)));f.reset();await news();say('Yangilik qo‘shildi')})}}
}
$$('[data-news]').forEach(b=>b.onclick=()=>{newsAll=b.dataset.news;$$('[data-news]').forEach(x=>x.setAttribute('aria-pressed',x===b));guard(null,news)});
const docText=d=>`${d.title}\n\n${d.summary}\n\nManba: ${d.url}\n${d.body?'\nTO‘LIQ MATN\n'+d.body:''}`;
async function readDoc(id){const d=await api('/api/docs/'+id);return speak(d.body?d.title+'.\n'+d.body:docText({...d,url:'havola sahifada'})+'\nTo‘liq matn hali yuklanmagan.')}
let docRun=0;
async function docs(){
  const id=++docRun,d=await api('/api/docs');if(id!==docRun)return;const admin=user?.role==='admin';
  $('#dlist').innerHTML=d.items.map(x=>`<article class="item" tabindex="-1"><h3>${esc(x.title)}</h3><p class="lines">${esc(x.summary)}</p>
   <div class="row"><button data-doc-sum="${x.id}" data-silent>Qisqachasini eshitish</button>${x.size?`<button data-doc-read="${x.id}" data-silent>To‘liq matnni eshitish</button><button data-doc-view="${x.id}">Matnni ko‘rish</button>`:''}<button data-doc-dl="${x.id}">Yuklab olish</button><a class="btn" href="${safeLink(x.url)}" target="_blank" rel="noopener">Manba</a>
   ${admin?`${/^https:\/\/(www\.)?lex\.uz\//.test(x.url)?`<button data-doc-fetch="${x.id}">lex.uz dan matnni yuklash</button>`:''}<button class="danger" data-doc-del="${x.id}">O‘chirish</button>`:''}</div><div id="docBody${x.id}"></div></article>`).join('')||'<p>Hujjat yo‘q.</p>';
  $$('[data-doc-sum]').forEach(b=>b.onclick=()=>{const x=d.items.find(y=>y.id==b.dataset.docSum);speak(x.title+'. '+x.summary)});
  $$('[data-doc-read]').forEach(b=>b.onclick=()=>guard(null,()=>readDoc(b.dataset.docRead)));
  $$('[data-doc-view]').forEach(b=>b.onclick=()=>guard(b,async()=>{const x=await api('/api/docs/'+b.dataset.docView);const p=document.createElement('pre');p.textContent=x.body;$('#docBody'+x.id).replaceChildren(p)}));
  $$('[data-doc-dl]').forEach(b=>b.onclick=()=>guard(b,async()=>{const x=await api('/api/docs/'+b.dataset.docDl);const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['\ufeff'+docText(x)],{type:'text/plain'}));a.download=`huquq-${x.id}.txt`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);say('Hujjat yuklab olindi')}));
  $$('[data-doc-fetch]').forEach(b=>b.onclick=()=>guard(b,async()=>{await api(`/api/docs/${b.dataset.docFetch}/fetch`,'POST',{});await docs();say('Matn yuklandi. Tekshirib ko‘ring.')}));
  $$('[data-doc-del]').forEach(b=>b.onclick=()=>confirm('Hujjat o‘chirilsinmi?')&&guard(b,async()=>{await api('/api/docs/'+b.dataset.docDel,'DELETE',{});await docs()}));
  if(!admin)$('#dadmin').innerHTML='';else if(!$('#addDoc')){
    $('#dadmin').innerHTML=`<form class="panel" id="addDoc"><h2>Hujjat qo‘shish yoki yangilash</h2><label>Nomi<input name="title" maxlength="300" required></label><label>Manba havolasi (mavjud havola bo‘lsa, yangilanadi)<input name="url" type="url" required></label><label>Qisqacha mazmun<textarea name="summary" maxlength="3000" required></textarea></label><label>To‘liq matn (ixtiyoriy, nusxalab qo‘ying)<textarea name="body" rows="8"></textarea></label><label>Yoki matnli fayl (.txt)<input type="file" id="docFile" accept=".txt,text/plain"></label><button class="pri">Saqlash</button></form>`;
    $('#docFile').onchange=async e=>{const f=e.target.files[0];if(f)$('#addDoc').elements.body.value=(await f.text()).slice(0,400000)};
    $('#addDoc').onsubmit=e=>{e.preventDefault();const f=e.target;guard(f.querySelector('.pri'),async()=>{await api('/api/docs','POST',Object.fromEntries(new FormData(f)));f.reset();await docs();say('Hujjat saqlandi')})}}
}

try{const m=localStorage.getItem('mode');if(m&&m!=='std'){mode=m;document.documentElement.dataset.mode=m;$$('[data-mode-btn]').forEach(x=>x.setAttribute('aria-pressed',x.dataset.modeBtn===m))}}catch(e){}
guard(null,async()=>{await status();route()});
