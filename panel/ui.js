'use strict';
const $=q=>document.querySelector(q),v=$('#view'),dlg=$('#dialog');
let [incoming,initial]=location.hash.slice(1).split('/');
if(location.hash)history.replaceState(null,'','/');
const accessName='funes.browser.v1';
function access(){try{return localStorage.getItem(accessName)||sessionStorage.getItem(accessName)||''}catch{return ''}}
let key=access(),locked=false;
try{incoming=incoming||sessionStorage.funes;sessionStorage.removeItem('funes')}catch{}
let s={},page='home',lastJob=-1,noticeTimer,query='',mode=false,filter='',tab='all',waiting=false;
const paths={home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',chats:'M20 14a4 4 0 0 1-4 4H9l-6 4V7a4 4 0 0 1 4-4h9a4 4 0 0 1 4 4z M7 9h9 M7 13h6',search:'M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M16 16l6 6',upload:'M12 16V3m-6 6 6-6 6 6 M3 15v5h18v-5',copies:'M6 3h14v14h-3 M3 7h13v14H3z',log:'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',settings:'M3 6h4m4 0h10M3 12h11m4 0h3M3 18h4m4 0h10 M7 4h4v4H7z M14 10h4v4h-4z M7 16h4v4H7z',sync:'M21 5v6h-6 M3 19v-6h6 M4 8a9 9 0 0 1 16 2 M20 16a9 9 0 0 1-16-2',doc:'M5 2h10l4 4v16H5z M14 2v6h5 M9 12h6 M9 16h6',db:'M3 6C3 1 21 1 21 6S3 11 3 6V18C3 23 21 23 21 18V6 M3 12C3 17 21 17 21 12',right:'M9 5l7 7-7 7',close:'M5 5l14 14M5 19 19 5',messages:'M3 4h14v11H8l-5 4zM20 8h1v13l-4-3h-5'};
const icon=n=>'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[n]+'"/></svg>';
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const num=n=>(n||0).toLocaleString('ru-RU'),date=d=>d?new Date(d).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',year:'2-digit',hour:'2-digit',minute:'2-digit'}):'Еще не было';
const btn=(a,t,c='',i='')=>'<button type="button" class="'+c+'" data-a="'+a+'">'+(i?icon(i):'')+t+'</button>';
paths.plans='M12 3a9 9 0 1 1-8 5 M3 3v6h6 M12 7v5l4 2';
paths.link='M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2 M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2';
const pages={home:'Обзор',link:'Подключение',chats:'Переписки',search:'Поиск',upload:'Импорт',plans:'Бекапы',copies:'Копии и перенос',log:'Журнал',settings:'Настройки'};
$('nav').innerHTML=Object.entries(pages).map(([id,t])=>btn(id,t,'',id)).join('');
$('#quick').innerHTML=icon('search')+'Поиск по памяти <kbd>Ctrl K</kbd>';
$('#quick').onclick=()=>{if(s.items)go('search')};
const empty=t=>'<div class="empty">'+t+'</div>';
function toast(t){if(!t||locked)return;clearTimeout(noticeTimer);$('#toast').textContent=t;$('#toast').hidden=false;noticeTimer=setTimeout(()=>$('#toast').hidden=true,5500)}
async function request(a,d,k){
 return fetch('/'+a,{method:'POST',headers:{'X-Panel':k,'Content-Type':'application/json'},body:JSON.stringify(d),cache:'no-store',redirect:'error'})
}
async function pair(){
 if(!incoming)return;
 const token=incoming;incoming='';
 try{
  const r=await request('pair',{previous:key},token);
  if(!r.ok)return;
  key=(await r.json()).key;
  try{localStorage.setItem(accessName,key)}catch{try{sessionStorage.setItem(accessName,key)}catch{}}
 }catch{incoming=token}
}
function lockScreen(){
 if(locked)return;locked=true;
 if(dlg.open)dlg.close();dlg.innerHTML='';s={};lastJob=-1;
 showState('error','Нет доступа');
 $('.local').textContent='Локальная база';
 v.innerHTML=title('Подключение браузера','Дважды нажмите F в трее. Этот браузер запомнит доступ на данном ПК.');
}
async function api(a,d={}){
 if(!key){lockScreen();throw Error('')}
 const r=await request(a,d,key);
 if(r.status===403){lockScreen();throw Error('')}
 let j=await r.json();if(!r.ok)throw Error(j.error||'Запрос не выполнен');return j
}
function title(t,p,b=''){return '<div class="spread intro"><div><h1>'+t+'</h1><p>'+p+'</p></div>'+b+'</div>'}
function detail(k,t){return '<div class="spread"><span class="muted">'+k+'</span><b>'+t+'</b></div>'}
function stat(i,t,n){return '<div class="card stat"><div class="spread"><span class="muted">'+t+'</span><span class="ico">'+icon(i)+'</span></div><strong>'+num(n)+'</strong></div>'}
function rows(items){return items.map(it=>'<button class="row" data-id="'+esc(it.id)+'"><span class="ico">'+icon(it.doc?'doc':'chats')+'</span><span class="text"><span class="cut">'+esc(it.title)+'</span><small>'+(it.doc?'Документ':'Сообщений: '+num(it.n))+'</small></span><time>'+date(it.ts)+'</time>'+icon('right')+'</button>').join('')||empty('Записей пока нет')}
function chart(){let a=Array.from({length:14},(_,i)=>{let d=new Date();d.setDate(d.getDate()-13+i);let iso=[d.getFullYear(),('0'+(d.getMonth()+1)).slice(-2),('0'+d.getDate()).slice(-2)].join('-');return [d.getDate(),s.days?.[iso]||0,d.toLocaleDateString('ru-RU')]});let max=Math.max(1,...a.map(x=>x[1]));return '<div class="spread"><h2>Сообщения за 14 дней</h2><span class="tag">'+num(a.reduce((n,x)=>n+x[1],0))+' всего</span></div><div class="plot">'+a.map(([d,n,t])=>'<div class="bar" title="'+t+' - '+n+'"><b>'+(n||'')+'</b><i style="height:'+Math.round(n/max*120)+'px"></i><label>'+d+'</label></div>').join('')+'</div>'}
function showState(kind,label,action='',hint=''){
 const el=$('#state');
 if(el.textContent!==label)el.textContent=label;
 el.className=kind;
 el.disabled=!action;
 el.dataset.a=action;
 el.title=hint||label;
 el.setAttribute('aria-label',hint?label+'. '+hint:label);
}
function updateState(){
 if(s.error)return showState('error','Ошибка синхронизации','log','Открыть журнал');
 if(s.plan?.error)return showState('error','Ошибка бекапа','plans','Открыть раздел Бекапы');
 if(s.job)return showState('busy',s.job==='Синхронизация'?'Идет синхронизация':s.job);
 if(!s.sync)return showState('warn','Сбор выключен','settings','Открыть настройки');
 if(s.paused)return showState('warn','На паузе');
 showState('ok','Синхронизация активна');
}
function overview(){
v.innerHTML=title('Обзор памяти','История чатов и добавленные документы.','<div class="actions">'+btn('link','Подключение',s.sync?'':'primary','link')+(s.sync&&!s.paused?btn('sync','Обновить сейчас','primary','sync'):'')+'</div>')+
'<div class="stats">'+stat('chats','Чаты',s.chats)+stat('messages','Сообщения',s.messages)+stat('db','Фрагменты',s.chunks)+stat('doc','Документы',s.docs)+'</div><div class="pair"><div class="card">'+chart()+'</div><div class="card"><h2>Синхронизация</h2><div class="details">'+detail('Обновлено',date(s.last))+detail('Интервал',s.interval/60+' мин')+detail('Автозапуск',s.startup?'Включен':'Выключен')+detail('База на диске',((s.size||0)/1048576).toFixed(1)+' МБ')+'</div><div class="actions">'+(s.sync?btn('pause',s.paused?'Продолжить':'Пауза'):'')+btn('log','Журнал','plain')+'</div></div></div><div class="card"><div class="spread"><h2>Последние записи</h2>'+btn('chats','Все записи','plain','right')+'</div><div class="list">'+rows(s.items.slice(0,6))+'</div></div>'}
function list(){let f=s.items.filter(i=>(tab=='all'||i.doc==(tab=='doc'))&&i.title.toLowerCase().includes(filter.toLowerCase()));$('#list').innerHTML=rows(f);$('#cnt').textContent=f.length}
function go(p){
page=p;$('#page').textContent=pages[p];document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.a==p));window.scrollTo(0,0);
if(p=='home')overview();if(p=='link')linkScreen();if(p=='plans')planScreen();
if(p=='chats'){
 v.innerHTML=title('Переписки и документы','Выберите запись, чтобы прочитать ее целиком.')+'<div class="card"><div class="line"><input id="filter" type="search" placeholder="Фильтр по названию" value="'+esc(filter)+'"><select id="type"><option value="all">Все записи</option><option value="chat">Чаты</option><option value="doc">Документы</option></select><span id="cnt" class="tag"></span></div><div class="list" id="list"></div></div>';
 $('#type').value=tab;$('#filter').oninput=e=>{filter=e.target.value;list()};$('#type').onchange=e=>{tab=e.target.value;list()};list()
}
if(p=='search'){
 v.innerHTML=title('Поиск по памяти','Ищите точное совпадение или задайте вопрос своими словами.')+'<form class="card stack" id="form"><div class="line"><input type="search" id="q" required maxlength="300" placeholder="Например, как перенести память?" value="'+esc(query)+'"><button class="primary">'+icon('search')+'Найти</button></div><div class="line"><label><input type="radio" name="mode" value="text" '+(!mode?'checked':'')+'> По тексту</label><label><input type="radio" name="mode" value="meaning" '+(mode?'checked':'')+'> По смыслу</label></div></form><div id="hits"></div>';
 $('#q').focus();$('#form').onsubmit=async e=>{e.preventDefault();query=$('#q').value;mode=e.target.mode.value=='meaning';let box=$('#hits');box.innerHTML=empty('Ищем...');try{let h=await api('search',{q:query,semantic:mode});box.innerHTML='<p>Результатов: '+h.length+(h.length==100?' (показаны первые 100)':'')+'</p>'+h.map(x=>'<button class="card hit" data-id="'+esc(x.id)+'" data-seq="'+x.seq+'" data-sid="'+esc(x.sid)+'"><small>'+date(x.ts)+'</small><h3>'+esc(s.items.find(i=>i.id==x.id)?.title)+'</h3><p>'+esc(x.text)+'</p></button>').join('')}catch(e){box.textContent=e.message}}
}
if(p=='upload')v.innerHTML=title('Импорт документов','Добавьте текст в локальный поиск.')+'<div class="card"><h2>Новый документ</h2><div class="drop">'+icon('upload')+'<h3>Выберите файл с компьютера</h3><p>TXT, MD, DOCX, CSV, JSON или LOG до 5 МБ</p><input type="file" id="file" accept=".txt,.md,.docx,.csv,.log,.json"></div><div class="spread"><p>Только текст. Перед загрузкой удалите пароли и ключи.</p>'+btn('import','Добавить в память','primary')+'</div></div>';
if(p=='copies')v.innerHTML=title('Копии и перенос','Копии для переноса сохраняются в папке Copies.',btn('folder','Открыть папку'))+'<div class="spread notice" style="margin-bottom:16px">Архивы по расписанию и выбор папки'+btn('plans','Бекапы','','plans')+'</div>'+'<div class="pair equal"><div class="card stack"><h2>Резервная копия</h2><p>ZIP с переписками, документами и индексом. Экспорт ATIF добавляется, если включен в разделе Бекапы. Для восстановления закройте Funes и распакуйте папку work рядом с программой, сохранив прежнюю под другим именем.</p>'+btn('backup','Создать ZIP','','copies')+'</div><div class="card stack"><h2>На другой компьютер</h2><p>Готовая папка для Windows x64 с моделями, программой и памятью. Скопируйте ее целиком и запустите Funes.exe. Сбор новых чатов там выключен.</p>'+btn('transfer','Подготовить перенос','primary','copies')+'</div></div><div class="card"><h2>Сохраненные копии</h2><p>Копии не зашифрованы. Храните их в защищенном месте.</p>'+s.copies.map(i=>'<div class="row"><span class="ico">'+icon('copies')+'</span><span class="text path">'+esc(i.name)+'</span><time>'+date(i.time)+'</time></div>').join('')+(s.copies.length?'':empty('Копий пока нет'))+'</div>';
if(p=='log'){v.innerHTML=title('Журнал','События панели и последний запуск индексации.',btn('log','Обновить','','sync'))+'<div class="card"><pre id="logs"></pre></div>';let l=$('#logs');api('logs').then(t=>{l.textContent=t;l.scrollTop=l.scrollHeight}).catch(e=>toast(e.message))}
if(p=='settings'){v.innerHTML=title('Настройки','Параметры этого компьютера.')+'<section class="card stack" id="updates"><div class="spread"><h2>Обновления панели</h2><span class="tag" id="build"></span></div><p>Источник - GitHub, jekeam/funes-desktop-ru, ветка main. Перед перезапуском панель сохранит копию памяти и настроек.</p><div class="actions">'+btn('update-check','Проверить обновления','','sync')+btn('upgrade','Обновить','primary')+'</div><p id="update-result" role="status"></p></section><div class="card stack" style="margin-top:16px"><h2>Локальный профиль</h2><div class="details">'+detail('Запускать панель при входе в Windows','<input type="checkbox" id="auto" '+(s.startup?'checked':'')+'>')+detail('Собирать все местные чаты, включая архив','<input type="checkbox" id="enable" '+(s.sync?'checked':'')+'>')+detail('Интервал проверки','<select id="interval">'+[60,180,300,900].map(n=>'<option value="'+n+'" '+(n==s.interval?'selected':'')+'>'+n/60+' мин</option>').join('')+'</select>')+'</div><p>Отключение сбора не удаляет уже сохраненные записи. Синхронизация сохраняет вопросы и итоговые ответы.</p>'+btn('save','Сохранить','primary')+'</div><div class="card stack" style="margin-top:16px"><h2>Хранилище</h2><div class="path">'+esc(s.folder)+'</div><p>Этот браузер запоминает доступ на данном компьютере. Можно добавить страницу в закладки.</p>'+btn('forget','Отключить этот браузер')+'</div>';updateCard()}
}
async function read(b){let id=b.dataset.id,rows=await api('read',{id});dlg.innerHTML='<div class="spread"><h2 class="cut">'+esc(s.items.find(i=>i.id==id)?.title)+'</h2>'+btn('close','Закрыть','plain','close')+'</div><div class="messages">'+rows.map(r=>'<article class="msg '+(r.role=='user'?'user':'')+(r.id==b.dataset.sid&&r.seq==b.dataset.seq?' match':'')+'"><small>'+(id.startsWith('doc-')?'Текст':r.role=='user'?'Вы':'Ассистент')+' · '+date(r.ts)+'</small><div>'+esc(r.text)+'</div></article>').join('')+'</div><div class="spread"><small>Записей: '+rows.length+'</small>'+btn('remove','Исключить из памяти','danger')+'</div>';dlg.dataset.id=id;dlg.showModal();$('.match')?.scrollIntoView({block:'center'})}
let checking=false,offered=null,updateNote='',installing=false;
function updateCard(){
 if(!$('#updates'))return;
 const check=$('#updates [data-a="update-check"]'),install=$('#updates [data-a="upgrade"]');
 const active=installing||s.job==='Обновление панели';
 $('#build').textContent='Версия '+(s.update?.version||'');
 check.disabled=checking||active;
 install.hidden=!offered?.available;
 install.disabled=active||checking||!!s.job;
 const note=active?'Обновление и перезапуск...':checking?'Проверяем GitHub...':updateNote||s.update?.message||'';
 const out=$('#update-result');
 const suffix=!active&&offered?.available&&s.job?' Дождитесь завершения текущей операции.':'';
 if(out.textContent!==note+suffix)out.textContent=note+suffix;
 out.hidden=!note;
}
async function checkUpdate(){
 checking=true;offered=null;updateCard();
 try{
  offered=await api('update-check');
  updateNote=offered.available?'Доступна версия '+offered.version+' (коммит '+offered.commit.slice(0,7)+').':'Установлена последняя версия.';
 }catch(e){updateNote=e.message==='Failed to fetch'?'Панель недоступна. Повторите проверку.':e.message}
 finally{checking=false;updateCard()}
}
async function installUpdate(){
 if(!offered?.available||installing)return;
 installing=true;updateNote='';updateCard();
 try{await api('upgrade',{commit:offered.commit});offered=null}
 catch(e){installing=false;updateNote=e.message;updateCard();return}
 await poll()
}
async function poll(){
 if(waiting||locked)return;waiting=true;
 try{let old=s,first=!s.items;s=await api('status');
 if((installing||old.update?.version!==s.update?.version)&&old.update&&s.update&&old.update.boot!==s.update.boot){
  if(page==='settings')history.replaceState(null,'','/#/settings');
  location.reload();return
 }
 if(installing&&old.seq!==s.seq&&s.result&&s.result.startsWith('Ошибка:')){installing=false;updateNote=s.result}
 updateState();
 if(page==='settings')updateCard();
 $('.local').innerHTML=icon('db')+' Локальная база<small>'+esc(s.folder)+'</small>';
 if(page=='plans')planStatus();
 if(first)go(['copies','settings'].includes(initial)?initial:'home');
 if(lastJob!=-1&&lastJob!=s.seq&&s.result&&s.result!='Синхронизация завершена')toast(s.result);
 if(!first&&(lastJob!=s.seq||old.paused!=s.paused||old.startup!=s.startup||old.sync!=s.sync)){
 if(page=='home')overview();if(page=='copies')go('copies');if(page=='chats')list()}
 lastJob=s.seq;
 }catch(e){if(!locked)showState('warn','Переподключение...')}finally{waiting=false}
}
document.onclick=async e=>{let b=e.target.closest('button');if(!b||!s.items)return;let a=b.dataset.a;
try{if(b.dataset.id)return await read(b);if(!a)return;if(a in pages)return go(a);if(a=='close')return dlg.close();
let d={};
if(a=='update-check')return checkUpdate();
if(a=='upgrade')return installUpdate();
if(a=='forget'){
 if(!confirm('Отключить этот браузер? Доступ можно вернуть через значок F в трее.'))return;
 await api('forget');key='';try{localStorage.removeItem(accessName);sessionStorage.removeItem(accessName)}catch{}
 lockScreen();return
}
if(a=='connect'){
 if(b.dataset.new=='yes'&&!confirm('Разрешить клиенту искать в этой памяти? В config.toml будет добавлен локальный сервер MCP. Сохранится копия настроек. Сбор чатов останется без изменений.'))return;
 b.disabled=true;b.textContent='Проверка...';
 try{const state=await api(a);if(page=='link')await linkScreen(state,true)}
 finally{b.disabled=false;b.textContent=b.dataset.new=='yes'?'Подключить к приложению':'Проверить MCP'}
 return}
if(a=='pick-folder'){
 b.disabled=true;
 try{const dir=await api(a);if(dir&&page=='plans'){$('#destination').value=dir;$('#destination').dispatchEvent(new Event('input',{bubbles:true}))}}finally{b.disabled=false}
 return}
if(a=='make-archive'){await api(a);toast('Создается отдельная ручная копия');return poll()}
if(a=='save'){let on=$('#enable').checked;if(on&&!s.sync&&!confirm('Добавить все доступные чаты этого ПК в рабочую память?'))return;
await api('settings',{on,seconds:+$('#interval').value});if($('#auto').checked!=s.startup)await api('startup',{on:$('#auto').checked});toast('Настройки сохранены');return poll()}
if(a=='pause')d.on=!s.paused;
if(a=='remove'){if(!confirm('Исключить запись из поиска и будущей синхронизации? Пересборка займет несколько минут. Предыдущая база останется в Copies. Исходная переписка в приложении сохранится.'))return;d.id=dlg.dataset.id;dlg.close()}
if(a=='import'){let f=$('#file').files[0];if(!f||f.size>5242880)return toast('Выберите файл до 5 МБ');d.name=f.name;d.file=await new Promise((ok,no)=>{let r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=no;r.readAsDataURL(f)})}
await api(a,d);if(a=='import')$('#file').value='';await poll()
}catch(e){toast(e.message)}};
window.onkeydown=e=>{if(e.ctrlKey&&e.code=='KeyK'&&s.items&&!dlg.open){e.preventDefault();go('search')}};
window.addEventListener('storage',e=>{
 if(e.key!==accessName&&e.key!==null)return;
 key=access();if(!key){lockScreen();return}
 locked=false;poll()
});
async function startPanel(){await pair();await poll();setInterval(poll,3500)}
startPanel();

const partNames={memory:'Память',chats:'Чаты',settings:'Настройки',atif:'Экспорт ATIF'};
function planStatus(){
 const x=s.plan;if(!x||!$('#planSummary'))return;
 $('[data-a=make-archive]').disabled=!!s.job||$('#planForm').dataset.dirty=='yes';
 const when=t=>t?date(t):'Нет';
 $('#planSummary').innerHTML='<div class="spread"><h2>Состояние</h2><span class="tag '+(x.error?'warn':'')+'">'+(x.error?'Ошибка':x.enabled?'Включено':'Выключено')+'</span></div><div class="details">'+detail('Последняя копия',when(x.last))+detail(x.retry?'Повторная попытка':'Следующая копия',x.enabled?when(x.retry||x.due):'Отключено')+detail('Хранить автокопий',x.keep)+'</div><p>'+(x.error?esc(x.error):x.details?esc(x.details):'После проверки нового ZIP удаляются только старые автокопии этой установки в выбранной папке.')+'</p>';
 $('#history').innerHTML=x.history.map(r=>'<div class="row"><span class="ico">'+icon('copies')+'</span><span class="text"><b class="path">'+esc(r.name)+'</b><br><small>'+date(r.time)+' · '+r.parts.map(k=>partNames[k]).join(', ')+'</small></span><span class="tag">'+(r.auto?'По расписанию':'Вручную')+'</span><span>'+num(Math.max(.1,Math.round(r.size/104857.6)/10))+' МБ</span></div>').join('')||empty('В этой папке пока нет созданных копий');
}
function planScreen(){
 const x=s.plan;
 v.innerHTML=title('Резервные копии','Расписание работает, пока Funes запущен в трее.',btn('show-backups','Открыть папку','','copies'))+
 '<div class="pair planwrap"><form class="card stack" id="planForm"><div class="spread"><h2>Параметры архива</h2><label class="line"><input id="scheduled" type="checkbox" '+(x.enabled?'checked':'')+'> По расписанию</label></div>'+
 '<div><label for="destination">Папка для ZIP</label><div class="line"><input required type="text" class="field" id="destination" value="'+esc(x.folder)+'">'+btn('pick-folder','Выбрать')+'</div></div>'+
 '<div class="partset">'+Object.entries(partNames).map(([k,t],i)=>'<label><input type="checkbox" value="'+k+'" '+(x.parts.includes(k)?'checked':'')+'><span>'+t+'<small>'+['Поисковая база, сохраненные диалоги и документы','Исходные файлы чатов и архивы на этом ПК','Параметры панели, правила и конфигурация клиента','Штатный экспорт Funes в JSON, один файл на сессию'][i]+'</small></span></label>').join('')+'</div>'+
 '<div class="timing"><label>Частота<select id="freq"><option value="day">Ежедневно</option><option value="week">Раз в неделю</option><option value="hour">Каждый час</option></select></label>'+
 '<label id="weekLabel">День недели<select id="weekday">'+['Понедельник','Вторник','Среда','Четверг','Пятница','Суббота','Воскресенье'].map((t,i)=>'<option value="'+i+'">'+t+'</option>').join('')+'</select></label>'+
 '<label id="clockLabel">Местное время<input class="field" type="time" required id="clock" value="'+x.clock+'"></label><label id="minLabel">Минута часа<input type="number" min="0" max="59" id="minute" class="field" value="'+Number(x.clock.slice(3))+'"></label><label>Хранить копий<input required class="field" id="keep" type="number" min="1" max="365" value="'+x.keep+'"></label></div>'+
 '<div class="actions"><button type="submit" class="primary">Сохранить</button>'+btn('make-archive','Создать сейчас','','copies')+'</div><small id="changed">Ручные копии хранятся отдельно от ротации.</small></form>'+
 '<div class="stack"><div class="card" id="planSummary"></div><div class="card stack"><h2>Что важно знать</h2><p>Если компьютер был выключен, пропущенная копия создастся при запуске панели.</p><p>ZIP не зашифрован. Чаты и настройки могут содержать пароли и ключи. Для защиты от потери виртуалки выберите отдельный диск или защищенную общую папку.</p><p>Программа и модели доступны в разделе переноса.</p></div></div></div>'+
 '<div class="card"><h2>История в выбранной папке</h2><p>Последние 100 записей. В каждом архиве есть инструкция по восстановлению.</p><div id="history"></div></div>';
 $('#freq').value=x.freq;$('#weekday').value=x.day;
 const visibility=()=>{let f=$('#freq').value;$('#weekLabel').hidden=f!='week';$('#clockLabel').hidden=f=='hour';$('#minLabel').hidden=f!='hour';$('#minute').disabled=f!='hour';$('#minute').required=f=='hour'};
 $('#freq').onchange=visibility;visibility();planStatus();
 $('#planForm').oninput=()=>{$('#planForm').dataset.dirty='yes';$('#changed').textContent='Есть несохраненные изменения. Сначала сохраните параметры.';$('[data-a=make-archive]').disabled=true};
 $('#planForm').onsubmit=async e=>{e.preventDefault();
 let d={enabled:$('#scheduled').checked,clock:$('#freq').value=='hour'?'00:'+$('#minute').value.padStart(2,'0'):$('#clock').value,day:+$('#weekday').value,freq:$('#freq').value,keep:+$('#keep').value,parts:[...document.querySelectorAll('.partset input:checked')].map(i=>i.value),folder:$('#destination').value.trim()};
 if(d.enabled&&d.keep<x.keep&&!confirm('После следующей успешной автокопии останется до '+d.keep+' автоматических архивов. Сохранить?'))return;
 try{s.plan=await api('save-plan',d);planScreen();toast('Параметры сохранены')}catch(e){toast(e.message)}};
}

async function linkScreen(info,checked=false){
 v.innerHTML=title('Подключение','Локальный сервер MCP для настольного клиента.')+'<div class="card stack" id="linkState">Проверяем настройки...</div>';
 const box=$('#linkState');
 try{
  const c=info||await api('connection');
  if(!box.isConnected)return;
  box.innerHTML='<div class="spread"><h2>Поиск в памяти</h2><span class="tag">'+(c.connected?'Настроено':c.available?'Готово к подключению':'Профиль недоступен')+'</span></div>'+
  '<p>Клиент получит инструменты recall и get. Найденные фрагменты могут попасть в контекст модели. Само подключение не импортирует историю.</p>'+
  '<div class="path">'+esc(s.folder)+'</div>'+
  (c.error?'<div class="notice">'+esc(c.error)+'</div>':'')+
  (checked?'<div class="notice">MCP ответил. После добавления полностью перезапустите клиент и откройте новый чат.</div>':'')+
  '<div class="actions">'+(c.available?'<button class="primary" data-a="connect" data-new="'+(c.connected?'no':'yes')+'">'+icon('link')+(c.connected?'Проверить MCP':'Подключить к приложению')+'</button>':'')+btn('link','Обновить','','sync')+'</div>';
  box.insertAdjacentHTML('afterend','<div class="card stack" style="margin-top:16px"><h2>Сбор чатов</h2><p>'+(s.sync?'Сбор включен.':'Сбор выключен.')+' При включении будут добавлены все местные переписки профиля, включая архивные. Для пустой памяти оставьте сбор выключенным.</p>'+btn('settings','Настроить сбор','','settings')+'</div>')
 }catch(e){box.textContent=e.message}
}
